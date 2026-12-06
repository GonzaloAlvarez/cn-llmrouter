# router/

Custom LiteLLM code, mounted read-only at `/app/router` in the `litellm`
container (next to `/app/config.yaml`, so `router.<module>.<instance>` resolves).

| File | Hook | Purpose |
|---|---|---|
| `hints.py` | Auto Router `classifier_plugin: router.hints.hints` (`auto`, `auto-claude`) | Claude Code hint headers first: `x-claude-code-request-class` compaction/auxiliary and Explore subagents go to the SIMPLE tier (local Qwen pool) unconditionally; everything else falls to the built-in heuristic. |
| `hoist.py` | `litellm_settings.callbacks: [..., "router.hoist.handler"]` — `async_pre_call_hook` on `/v1/messages` | Folds Claude Code's mid-conversation `role: "system"` entries into the top-level `system` for every group that can land on a llama-server (`openai/…` rows, auto routers). Qwen3.8's chat template rejects a system message that is not leading; llama-server answers 500, LiteLLM cools the healthy box, clients see 429 for 120 s. Cloud-only rows are untouched. |

Tests: `python3 -m unittest tests/test_hoist.py` (pure Python, no litellm);
`tests/vm-e2e.sh` sends the offending shape to the fast box.
Deploy: `git pull --ff-only && docker compose up -d --force-recreate --no-deps litellm`
(the directory bind makes a new file visible immediately, but the proxy loads
callbacks and plugins at startup).
