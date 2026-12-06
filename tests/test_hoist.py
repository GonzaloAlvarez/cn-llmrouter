"""Unit tests for router/hoist.py — run: python3 -m unittest tests/test_hoist.py"""
import asyncio
import copy
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from router.hoist import SystemMessageHoist, hoist_system_messages, needs_hoist  # noqa: E402

# The shape Claude Code 2.1.3xx sends for an unrecognized model id (captured
# on klaus 2026-12-05): block-list `system`, first user turn, then a
# role:"system" entry carrying the "# Environment" text with a cache marker.
CLAUDE_CODE_REQUEST = {
    "model": "qwen-klaus",
    "max_tokens": 32000,
    "system": [
        {"type": "text", "text": "x-anthropic-billing-header: cc_version=2.1.337"},
        {"type": "text", "text": "You are a Claude agent", "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": "Long static prompt", "cache_control": {"type": "ephemeral"}},
    ],
    "messages": [
        {"role": "user", "content": [{"type": "text", "text": "<system-reminder>…</system-reminder>"}, {"type": "text", "text": "Say OK."}]},
        {"role": "system", "content": [{"type": "text", "text": "# Environment\nPlatform: darwin", "cache_control": {"type": "ephemeral"}}]},
    ],
    "stream": True,
}


class FakeRouter:
    def __init__(self, groups):
        self.groups = groups

    def get_model_list(self, model_name=None):
        return self.groups.get(model_name)


def deployment(model):
    return {"model_name": "x", "litellm_params": {"model": model}}


class HoistSystemMessagesTests(unittest.TestCase):
    def test_moves_claude_code_entry_into_system(self):
        data = copy.deepcopy(CLAUDE_CODE_REQUEST)
        moved = hoist_system_messages(data)
        self.assertEqual(moved, 1)
        self.assertEqual([m["role"] for m in data["messages"]], ["user"])
        self.assertEqual(len(data["system"]), 4)
        self.assertEqual(data["system"][:3], CLAUDE_CODE_REQUEST["system"])  # client blocks untouched
        self.assertEqual(data["system"][3], {"type": "text", "text": "# Environment\nPlatform: darwin"})  # marker stripped
        self.assertEqual(data["stream"], True)

    def test_string_system_and_string_entry(self):
        data = {"model": "qwen-local", "system": "You are terse.", "messages": [
            {"role": "user", "content": "Say OK."},
            {"role": "system", "content": "# Environment"},
            {"role": "assistant", "content": "OK"},
            {"role": "developer", "content": "later note"},
        ]}
        self.assertEqual(hoist_system_messages(data), 2)
        self.assertEqual([m["role"] for m in data["messages"]], ["user", "assistant"])
        self.assertEqual([b["text"] for b in data["system"]], ["You are terse.", "# Environment", "later note"])

    def test_empty_entry_is_dropped_without_a_block(self):
        data = {"model": "qwen-klaus", "messages": [
            {"role": "user", "content": "Say OK."},
            {"role": "system", "content": []},
            {"role": "system", "content": "   "},
        ]}
        self.assertEqual(hoist_system_messages(data), 2)
        self.assertEqual([m["role"] for m in data["messages"]], ["user"])
        self.assertNotIn("system", data)

    def test_untouched_without_stray_entries(self):
        data = {"model": "qwen-klaus", "system": "S", "messages": [{"role": "user", "content": "hi"}]}
        before = copy.deepcopy(data)
        self.assertEqual(hoist_system_messages(data), 0)
        self.assertEqual(data, before)

    def test_tolerates_odd_shapes(self):
        self.assertEqual(hoist_system_messages({"model": "x"}), 0)
        self.assertEqual(hoist_system_messages({"model": "x", "messages": "not-a-list"}), 0)
        data = {"model": "x", "messages": ["junk", {"role": "system", "content": [{"type": "image", "source": {}}]}, {"role": "user", "content": "hi"}]}
        self.assertEqual(hoist_system_messages(data), 1)
        self.assertEqual(data["messages"], ["junk", {"role": "user", "content": "hi"}])
        self.assertNotIn("system", data)


class NeedsHoistTests(unittest.TestCase):
    router = FakeRouter({
        "qwen-klaus": [deployment("openai/qwen3.8-27b-code"), deployment("openai/qwen3.8-27b-code")],
        "auto": [deployment("auto_router/complexity_router")],
        "claude-haiku": [deployment("bedrock/us.anthropic.claude-haiku-4-5-20251001-v1:0")],
        "deepseek-flash": [deployment("anthropic/accounts/fireworks/models/deepseek-v4p1-flash")],
    })

    def test_local_rows_and_auto_routers_hoist(self):
        self.assertTrue(needs_hoist("qwen-klaus", self.router))
        self.assertTrue(needs_hoist("auto", self.router))

    def test_cloud_only_rows_are_left_alone(self):
        self.assertFalse(needs_hoist("claude-haiku", self.router))
        self.assertFalse(needs_hoist("deepseek-flash", self.router))

    def test_unknown_group_or_router_hoists(self):
        self.assertTrue(needs_hoist("typo-row", self.router))
        self.assertTrue(needs_hoist("claude-haiku", None))
        self.assertTrue(needs_hoist(None, self.router))

        class Broken:
            def get_model_list(self, model_name=None):
                raise RuntimeError("boom")

        self.assertTrue(needs_hoist("claude-haiku", Broken()))


class HandlerTests(unittest.TestCase):
    def run_hook(self, data, call_type, router):
        hook = SystemMessageHoist(router_getter=lambda: router)
        return asyncio.run(hook.async_pre_call_hook(None, None, data, call_type))

    def test_hoists_on_the_anthropic_route_for_a_local_row(self):
        data = copy.deepcopy(CLAUDE_CODE_REQUEST)
        out = self.run_hook(data, "anthropic_messages", NeedsHoistTests.router)
        self.assertIs(out, data)
        self.assertEqual([m["role"] for m in out["messages"]], ["user"])
        self.assertEqual(len(out["system"]), 4)

    def test_leaves_cloud_rows_and_other_routes_alone(self):
        cloud = copy.deepcopy(CLAUDE_CODE_REQUEST)
        cloud["model"] = "claude-haiku"
        self.assertIsNone(self.run_hook(cloud, "aanthropic_messages", NeedsHoistTests.router))
        self.assertEqual([m["role"] for m in cloud["messages"]], ["user", "system"])
        chat = copy.deepcopy(CLAUDE_CODE_REQUEST)
        self.assertIsNone(self.run_hook(chat, "acompletion", NeedsHoistTests.router))
        self.assertEqual([m["role"] for m in chat["messages"]], ["user", "system"])

    def test_no_change_returns_none(self):
        data = {"model": "qwen-klaus", "messages": [{"role": "user", "content": "hi"}]}
        self.assertIsNone(self.run_hook(data, "anthropic_messages", NeedsHoistTests.router))


if __name__ == "__main__":
    unittest.main()
