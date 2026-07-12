"""Render the launch visuals from the real MCP recovery demo.

Run from the repository root after installing the development dependencies:

    python benchmarks/render_launch_assets.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError as exc:  # pragma: no cover - developer utility
    raise SystemExit(
        "Install the development dependencies: python -m pip install -e .[dev]"
    ) from exc


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "assets"
WIDTH = 1200
HEIGHT = 675

BG = "#070b14"
PANEL = "#0d1422"
PANEL_EDGE = "#253248"
TEXT = "#e8edf7"
MUTED = "#8b9bb4"
CYAN = "#51d7e8"
BLUE = "#6f8cff"
GREEN = "#62e6a7"
AMBER = "#f7c96b"
RED = "#ff718d"


def font_path(name: str) -> Path:
    candidates = [
        Path("C:/Windows/Fonts") / name,
        Path("/usr/share/fonts/truetype/dejavu") / name,
        Path("/System/Library/Fonts") / name,
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"Could not find font {name}")


def font(size: int, *, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont:
    if mono:
        name = "consolab.ttf" if bold else "consola.ttf"
        fallback = "DejaVuSansMono-Bold.ttf" if bold else "DejaVuSansMono.ttf"
    else:
        name = "segoeuib.ttf" if bold else "segoeui.ttf"
        fallback = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    try:
        path = font_path(name)
    except FileNotFoundError:
        path = font_path(fallback)
    return ImageFont.truetype(str(path), size)


TITLE = font(40, bold=True)
SUBTITLE = font(19)
MONO = font(19, mono=True)
MONO_BOLD = font(19, bold=True, mono=True)
SMALL = font(16, mono=True)
LABEL = font(15, bold=True)
CARD_TITLE = font(76, bold=True)
CARD_SUBTITLE = font(36)
CARD_BODY = font(24)


def rounded_box(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    *,
    fill: str,
    outline: str | None = None,
    radius: int = 16,
    width: int = 1,
) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def arrow(
    draw: ImageDraw.ImageDraw,
    start: tuple[int, int],
    end: tuple[int, int],
    color: str,
    width: int = 3,
) -> None:
    draw.line([start, end], fill=color, width=width)
    x, y = end
    draw.polygon([(x, y), (x - 10, y - 6), (x - 10, y + 6)], fill=color)


def demo_output() -> list[str]:
    completed = subprocess.run(
        [sys.executable, "examples/mcp/demo_client.py"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    lines = [
        line.rstrip()
        for line in completed.stdout.splitlines()
        if line.strip() and not line.startswith("ledger")
    ]
    required = {
        "before staged commit   plan=free",
        "after staged commit    plan=enterprise",
        "after causal recovery  plan=free",
        "after timeout          plan=unknown",
        "after timeout recovery plan=free",
    }
    if not required.issubset(lines):
        missing = sorted(required.difference(lines))
        raise RuntimeError(f"Demo output changed; missing lines: {missing}")
    return lines


def base_frame() -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(image)

    draw.ellipse((-170, -230, 430, 370), fill="#111b39")
    draw.ellipse((870, 420, 1350, 900), fill="#102b2d")
    draw.text((58, 38), "REVERSA", font=TITLE, fill=TEXT)
    draw.text((273, 54), "UNDO FOR MCP AGENTS", font=LABEL, fill=CYAN)
    draw.text(
        (58, 92), "External effects recover. Unrelated work survives.", font=SUBTITLE, fill=MUTED
    )

    rounded_box(draw, (52, 137, 803, 615), fill=PANEL, outline=PANEL_EDGE, radius=18)
    draw.rectangle((53, 138, 802, 184), fill="#111a2a")
    draw.ellipse((73, 155, 87, 169), fill=RED)
    draw.ellipse((96, 155, 110, 169), fill=AMBER)
    draw.ellipse((119, 155, 133, 169), fill=GREEN)
    draw.text((158, 150), "reversa / recovery-demo", font=SMALL, fill=MUTED)

    rounded_box(draw, (828, 137, 1148, 615), fill=PANEL, outline=PANEL_EDGE, radius=18)
    draw.text((856, 162), "CAUSAL BRANCH", font=LABEL, fill=MUTED)
    return image


def node(
    draw: ImageDraw.ImageDraw,
    center: tuple[int, int],
    title: str,
    detail: str,
    color: str,
    *,
    dim: bool = False,
) -> None:
    x, y = center
    node_fill = "#111a29" if dim else "#142033"
    edge = "#334055" if dim else color
    rounded_box(
        draw, (x - 120, y - 34, x + 120, y + 34), fill=node_fill, outline=edge, radius=12, width=2
    )
    draw.ellipse((x - 103, y - 7, x - 91, y + 5), fill=edge)
    draw.text((x - 80, y - 23), title, font=LABEL, fill=MUTED if dim else TEXT)
    draw.text((x - 80, y + 1), detail, font=SMALL, fill=MUTED if dim else color)


def render_demo_frame(lines: list[str], scene: int) -> Image.Image:
    image = base_frame()
    draw = ImageDraw.Draw(image)
    x = 76
    y = 208
    line_height = 32

    draw.text((x, y), "$", font=MONO_BOLD, fill=GREEN)
    draw.text((x + 22, y), "python examples/mcp/demo_client.py", font=MONO, fill=TEXT)
    y += 46

    visible = max(0, min(len(lines), scene))
    for line in lines[:visible]:
        color = MUTED
        if "plan=enterprise" in line or "plan=unknown" in line:
            color = RED
        elif "plan=free" in line:
            color = GREEN
        elif line.startswith("REVERSA"):
            color = CYAN
        elif "compensat" in line:
            color = AMBER
        draw.text((x, y), line[:64], font=MONO, fill=color)
        y += line_height

    graph_stage = 0
    if any("before staged" in line for line in lines[:visible]):
        graph_stage = 1
    if any("after staged" in line for line in lines[:visible]):
        graph_stage = 2
    if any("causal recovery" in line for line in lines[:visible]):
        graph_stage = 3
    if any("after timeout" in line for line in lines[:visible]):
        graph_stage = 4
    if any("timeout recovery" in line for line in lines[:visible]):
        graph_stage = 5

    graph_x = 988
    arrow(draw, (graph_x, 248), (graph_x, 294), CYAN if graph_stage >= 1 else PANEL_EDGE)
    arrow(draw, (graph_x, 362), (graph_x, 408), AMBER if graph_stage >= 2 else PANEL_EDGE)

    node(draw, (graph_x, 218), "read_text", "OBSERVATION", CYAN, dim=graph_stage < 1)
    effect_color = GREEN if graph_stage == 2 else AMBER if graph_stage >= 3 else BLUE
    effect_detail = (
        "COMMITTED" if graph_stage == 2 else "COMPENSATED" if graph_stage >= 3 else "STAGED"
    )
    node(draw, (graph_x, 332), "write_text", effect_detail, effect_color, dim=graph_stage < 1)
    timeout_color = RED if graph_stage == 4 else GREEN if graph_stage >= 5 else PANEL_EDGE
    timeout_detail = (
        "LOST RESPONSE" if graph_stage == 4 else "RESTORED" if graph_stage >= 5 else "WAITING"
    )
    node(draw, (graph_x, 446), "write_text", timeout_detail, timeout_color, dim=graph_stage < 4)

    if graph_stage >= 3:
        rounded_box(draw, (853, 515, 1123, 574), fill="#10241f", outline="#276b53", radius=12)
        draw.text((876, 527), "SELECTIVE RECOVERY", font=LABEL, fill=GREEN)
        draw.text((876, 549), "unrelated nodes preserved", font=SMALL, fill=MUTED)
    else:
        draw.text((856, 530), "Only the causal branch rewinds.", font=SMALL, fill=MUTED)

    return image


def render_gif(lines: list[str]) -> None:
    frames: list[Image.Image] = []
    durations: list[int] = []
    scene_durations = [1200, 500, 500, 700, 850, 900, 1000, 850, 900, 1000, 1800]
    for scene in range(0, len(lines) + 1):
        frames.append(render_demo_frame(lines, scene))
        durations.append(scene_durations[min(scene, len(scene_durations) - 1)])

    final = frames[-1].copy()
    final_draw = ImageDraw.Draw(final)
    rounded_box(final_draw, (52, 626, 1148, 660), fill="#101a2a", outline="#27364d", radius=10)
    final_draw.text((72, 634), "SYNTHETIC FAULT TEST", font=LABEL, fill=MUTED)
    final_draw.text((262, 633), "100/100 restored", font=LABEL, fill=GREEN)
    final_draw.text((487, 633), "42.5% effects preserved", font=LABEL, fill=CYAN)
    final_draw.text((786, 633), "0 runtime dependencies", font=LABEL, fill=BLUE)
    frames.append(final)
    durations.append(2600)

    palette_frames = [
        frame.quantize(colors=128, method=Image.Quantize.MEDIANCUT) for frame in frames
    ]
    palette_frames[0].save(
        ASSETS / "demo.gif",
        save_all=True,
        append_images=palette_frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
        disposal=2,
    )


def render_social_card() -> None:
    image = Image.new("RGB", (1280, 640), BG)
    draw = ImageDraw.Draw(image)

    for index in range(320):
        ratio = index / 319
        red = round(7 + ratio * 8)
        green = round(11 + ratio * 20)
        blue = round(20 + ratio * 25)
        draw.line((0, index * 2, 1280, index * 2), fill=(red, green, blue), width=2)

    draw.ellipse((880, -230, 1430, 320), fill="#16294f")
    draw.ellipse((930, 350, 1370, 790), fill="#123c3b")

    draw.text((74, 70), "REVERSA", font=CARD_TITLE, fill=TEXT)
    draw.rounded_rectangle((75, 178, 196, 188), radius=5, fill=CYAN)
    draw.text((74, 230), "An undo button for MCP agents.", font=CARD_SUBTITLE, fill=TEXT)
    draw.text(
        (76, 297),
        "Stage risky calls  •  Deduplicate retries  •  Recover causal branches",
        font=CARD_BODY,
        fill=MUTED,
    )

    centers = [(915, 410), (1055, 410), (1195, 410)]
    colors = [CYAN, AMBER, GREEN]
    labels = ["observe", "effect", "recover"]
    for index, ((x, y), color, label) in enumerate(zip(centers, colors, labels, strict=True)):
        if index:
            arrow(draw, (centers[index - 1][0] + 43, y), (x - 50, y), color, width=4)
        draw.ellipse((x - 38, y - 38, x + 38, y + 38), fill="#101a2a", outline=color, width=4)
        draw.ellipse((x - 8, y - 8, x + 8, y + 8), fill=color)
        label_width = draw.textbbox((0, 0), label, font=LABEL)[2]
        draw.text((x - label_width / 2, y + 57), label, font=LABEL, fill=color)

    rounded_box(draw, (74, 510, 806, 579), fill="#0e1828", outline="#293850", radius=14)
    draw.text((100, 529), "REAL MCP PROXY", font=LABEL, fill=CYAN)
    draw.text(
        (270, 526), "external effects restored after lost responses", font=CARD_BODY, fill=TEXT
    )

    image.save(ASSETS / "social-card.png", optimize=True)


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    lines = demo_output()
    render_gif(lines)
    render_social_card()
    print(f"Rendered {ASSETS / 'demo.gif'}")
    print(f"Rendered {ASSETS / 'social-card.png'}")


if __name__ == "__main__":
    main()
