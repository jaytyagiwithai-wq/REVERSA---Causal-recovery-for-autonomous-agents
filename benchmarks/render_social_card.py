"""Render the repository social-preview image."""

from __future__ import annotations

from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError as exc:  # pragma: no cover - developer utility
    raise SystemExit(
        "Install the development dependencies: python -m pip install -e .[dev]"
    ) from exc


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "assets" / "social-card.png"

BG = "#070b14"
TEXT = "#e8edf7"
MUTED = "#8b9bb4"
CYAN = "#51d7e8"
GREEN = "#62e6a7"
AMBER = "#f7c96b"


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


def font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont:
    primary = "segoeuib.ttf" if bold else "segoeui.ttf"
    fallback = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    try:
        path = font_path(primary)
    except FileNotFoundError:
        path = font_path(fallback)
    return ImageFont.truetype(str(path), size)


TITLE = font(76, bold=True)
SUBTITLE = font(36)
BODY = font(24)
LABEL = font(15, bold=True)


def rounded_box(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    *,
    fill: str,
    outline: str,
    radius: int = 14,
) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline)


def arrow(
    draw: ImageDraw.ImageDraw,
    start: tuple[int, int],
    end: tuple[int, int],
    color: str,
) -> None:
    draw.line([start, end], fill=color, width=4)
    x, y = end
    draw.polygon([(x, y), (x - 10, y - 6), (x - 10, y + 6)], fill=color)


def render() -> None:
    image = Image.new("RGB", (1280, 640), BG)
    draw = ImageDraw.Draw(image)

    for index in range(320):
        ratio = index / 319
        color = (
            round(7 + ratio * 8),
            round(11 + ratio * 20),
            round(20 + ratio * 25),
        )
        draw.line((0, index * 2, 1280, index * 2), fill=color, width=2)

    draw.ellipse((880, -230, 1430, 320), fill="#16294f")
    draw.ellipse((930, 350, 1370, 790), fill="#123c3b")

    draw.text((74, 70), "REVERSA", font=TITLE, fill=TEXT)
    draw.rounded_rectangle((75, 178, 196, 188), radius=5, fill=CYAN)
    draw.text((74, 230), "An undo button for MCP agents.", font=SUBTITLE, fill=TEXT)
    draw.text(
        (76, 297),
        "Stage risky calls  •  Deduplicate retries  •  Recover causal branches",
        font=BODY,
        fill=MUTED,
    )

    centers = [(915, 410), (1055, 410), (1195, 410)]
    colors = [CYAN, AMBER, GREEN]
    labels = ["observe", "effect", "recover"]
    for index, ((x, y), color, label) in enumerate(zip(centers, colors, labels, strict=True)):
        if index:
            arrow(draw, (centers[index - 1][0] + 43, y), (x - 50, y), color)
        draw.ellipse((x - 38, y - 38, x + 38, y + 38), fill="#101a2a", outline=color, width=4)
        draw.ellipse((x - 8, y - 8, x + 8, y + 8), fill=color)
        label_width = draw.textbbox((0, 0), label, font=LABEL)[2]
        draw.text((x - label_width / 2, y + 57), label, font=LABEL, fill=color)

    rounded_box(
        draw,
        (74, 510, 806, 579),
        fill="#0e1828",
        outline="#293850",
    )
    draw.text((100, 529), "REAL MCP PROXY", font=LABEL, fill=CYAN)
    draw.text(
        (270, 526),
        "external effects restored after lost responses",
        font=BODY,
        fill=TEXT,
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(OUTPUT, optimize=True)
    print(f"Rendered {OUTPUT}")


if __name__ == "__main__":
    render()
