from __future__ import annotations

import unittest

from reversa.policy import ProxyPolicy, ToolRule, render_template


class PolicyTests(unittest.TestCase):
    def test_first_matching_rule_wins(self) -> None:
        policy = ProxyPolicy(
            rules=[
                ToolRule("read_*", read_only=True),
                ToolRule("*", mode="stage"),
            ]
        )
        self.assertTrue(policy.rule_for("read_file").read_only)
        self.assertEqual(policy.rule_for("write_file").mode, "stage")

    def test_annotations_are_untrusted_by_default(self) -> None:
        policy = ProxyPolicy()
        rule = policy.rule_for("dangerous", {"readOnlyHint": True})
        self.assertFalse(rule.read_only)

    def test_compensation_template_resolves_nested_fields(self) -> None:
        rendered = render_template(
            {
                "path": "$request.path",
                "previous": "$result.structuredContent.previous",
                "node": "$node.id",
            },
            request={"path": "a.txt"},
            result={"structuredContent": {"previous": "old"}},
            node={"id": "node-1"},
        )
        self.assertEqual(rendered, {"path": "a.txt", "previous": "old", "node": "node-1"})


if __name__ == "__main__":
    unittest.main()
