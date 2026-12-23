Last verified 2026-12-07. Source of truth for the mechanics: `cn-llmrouter` (the router, `config.yaml` is the catalogue), the dotfiles bundle `llm.client` (the clients), `localllm.server` + gear `localllm` (the local servers), and the host rows in `homelab/architecture.md`. This page replaces "Local LLMs across the homelab — where to point your client".

## One address

Every client points at **`https://llmrouter.lab.gn.al`** — the LiteLLM gateway on kaiser. The same name works on the LAN (pfSense/Technitium → kaiser, step-ca certificate) and on the tailnet (`ts up` → VPS traefik-lab, Let's Encrypt). There is no API key: the Headscale ACL and the LAN are the trust boundary, exactly like the llama-servers behind it. The router owns the model list; you pick a row with `/model`.

```sh
seshat install llm.client                          # Claude Code + qwen-code + OpenCode → the router (any personal Mac or Linux box)
seshat install llm.client --set local_host=127.0.0.1   # on a serving machine: also keep DIRECT entries to its own llama-server
claude                                             # /model lists the rows below
qwen                                               # /model lists every row incl. the think variants
```

Prerequisites once per machine: `claude --version` (native installer) and `qwen --version` (gear com/qwen; Linux needs Node ≥ 20 from the package manager or NodeSource). The bundle writes `~/.claude/settings.json#/env` + `#/modelPicker` and `~/.qwen/settings.json` + `~/.qwen/.env`; it replaced `llm.claude.bedrock` and `llm.qwen.local` (Bedrock and the local servers are router rows now). Re-point with `--set router_url=…`, change the startup row with `--set default_model=…`.

**OpenCode** (since 2026-11-21): `opencode --version` once (gear `com/opencode`, pinned release into `~/bin`) and the same bundle renders `~/.config/opencode/opencode.json` — provider `llmrouter` with every row below as `llmrouter/<row>`, plus provider `local` when `local_host` is set. It is the preferred harness for the local rows (native chat completions, compaction at the real 64k/32k window, small toolset); Claude Code stays the pick for the Claude rows. `small_model` (titles) defaults to `deepseek-flash`; `--set small_model=qwen-klaus` keeps it local. OpenCode starts on `default_model` like the other CLIs unless `--set opencode_model=<row>` gives it its own (klaus: `qwen4-minerva-think`); new sessions take that key over the last-used model, and the running background server picks the change up without a restart.

## The rows

| `/model` | What answers | When to use it |
|---|---|---|
| **`auto`** (default) | local Qwen pool for easy turns, DeepSeek 4.1 Flash for hard ones | everyday; classifies the last user turn, pins the model for the whole tool loop, escalates on long prompts, falls to DeepSeek when no box is up. Claude Code's compaction/auxiliary/Explore traffic always goes local |
| `auto-claude` | same split, hard tier on Claude Sonnet (Bedrock) | when you want Claude quality for the hard turns |
| `deepseek-flash` | DeepSeek 4.1 Flash on Fireworks (Anthropic-compatible endpoint, 1M context) | the default workhorse before the router existed; cheapest strong model |
| `qwen-local` / `qwen-think` | first local box that is up: minerva → klaus → travelblock (LAN), then klaus/travelblock over the tailnet; Qwen4 on the Macs, Qwen3.8 on travelblock | free; `-think` = reasoning on |
| `qwen-travelblock` (+ `-think`) | that box only (Qwen3.8) | pick a machine explicitly; a sleeping box errors in ~4 s instead of rerouting |
| `inkling-klaus` | Inkling 2 Mini (26B MoE, 5.4B active, vision + tools) on klaus — stock ggml-org `IQ4_NL` | a different model family to compare against Qwen; low reasoning effort; prefer qwen-code for it (small model, Claude Code's prompt is constraint-heavy); first call swaps the Qwen out for a few seconds |
| `qwen4-klaus` / `qwen4-minerva` (+ `-think`) | Qwen4-35B-A3B (35B MoE, 3B active, vision + tools, 1M-context model served at **500k**) on that Mac — Unsloth `UD-IQ4_XS` | the fast local coder: ~3x Qwen3.8's generation speed; `-think` = reasoning effort low (the template takes off/low/high/xhigh, not medium); same swap-out caveat as inkling |
| `inkling-minerva` | Inkling 2 Mini **Unbound** (nokeepai's abliterated re-cut, v2-`Q4_K_M`) on minerva — vision + tools | the uncensored sibling of `inkling-klaus` (same base model and mmproj, different weights); LAN only; same swap-out caveat |
| `mistral5-minerva` (+ `-think`) | Mistral 5 Nano Preview (95B MoE, 6.7B active, tools, text only here) on minerva — Unsloth `UD-Q2_K_XL`, **128k** window with 32k of output | since 2026-12-23: a second model family for agent work, scored above Qwen4 on the hard tool-use benchmark (96 vs 92) at about half its speed (~30 tok/s); plain row = reasoning effort low, `-think` = high (the template takes low/high/max, not medium); it fills minerva's memory while loaded, the first call swaps Qwen4 out (~20 s); LAN only |
| `claude-opus`, `claude-sonnet`, `claude-haiku` | AWS Bedrock us-east-2 | Fable is not available on this account |
| `gpt-5.5` | GPT-5.5 on Bedrock | |
| `ergo` | Amazon Ergo 1.0 on Bedrock (1.1T MoE, 55B active; open weights) | the big agentic coder for hard turns; always reasons; 1M context, 128k output; $1.10/$3.30 per 1M tokens — a cold Claude Code turn is a few cents |
| `nova-2-lite`, `nova-pro`, `nova-lite`, `nova-micro` | Amazon Nova over the Nova developer API (not Bedrock) | `nova-2-lite` = cheap reasoning with a 1M window; `nova-pro`/`nova-lite` = multimodal 300k; `nova-micro` = tiny, text only |
| `gemini-hydrogen` | Gemini 4 Hydrogen (Google, Gemini API) | Google's everyday coding/agentic model: 1M context, vision/audio/PDF in, tools; thinking always on (effort low/medium/high; `xhigh` is rejected) |

Health check from anywhere: `curl https://llmrouter.lab.gn.al/v1/models`. Which box served a request: response header `x-litellm-model-id`, or the VPS Grafana dashboard **llmrouter**.

## The local servers

All three run gear `localllm` in llama-server **router mode**, one model resident at a time (alias swap ≈ 10-20 s, page-cached). klaus and minerva serve **Qwen4-35B-A3B** as `qwen4-35b-a3b-code` (reasoning off) and `qwen4-35b-a3b-think` (reasoning effort low) at a 500k context on llama.cpp b13032 (MTP on, engram table left on SSD), plus Inkling 2 Mini as a third alias (`inkling-2-mini` stock on klaus, `inkling-2-mini-unbound` abliterated on minerva — same server, so picking it swaps the Qwen out). travelblock keeps the Qwen3.8 pair (`qwen3.8-27b-code` thinking off, `qwen3.8-27b-think` reasoning effort medium).

| Server | Address | Model | Speed | Availability |
|---|---|---|---|---|
| **minerva** (Mac, M4 Pro 48 GB) | `minerva.lan` = `10.2.0.32` (pfSense static lease); no tailnet | Qwen4-35B-A3B UD-IQ4_XS code/think, ctx 500000 (q8 KV), MTP; + Inkling 2 Mini Unbound v2-Q4_K_M (third alias) | ≈67 tok/s (Qwen4) | on demand: `tmux new -s llm 'localllm serve'`; usually left serving |
| **klaus** (MacBook, M4 Max) | `klaus.lan` = `10.2.0.31`; tailnet 100.64.0.37 when `ts up` | Qwen4-35B-A3B UD-IQ4_XS code/think, ctx 500000 (K q8 / V q4), MTP; + Inkling 2 Mini IQ4_NL (third alias) | ≈86 tok/s, 15 s cold load | on demand; a closed lid sleeps |
| **travelblock** (Minisforum EM780, Debian 13) | `travelblock.lan` = `10.2.0.33`; `travelblock.local` (mDNS); tailnet 100.64.0.44 (`tag:svc`) | Qwen3.8-27B UD-Q3_K_XL, ctx 32768, MTP both aliases | ≈9 tok/s, ≈55 tok/s prompt | automatic from power-on (`systemd --user` + linger); unloads after 30 idle min |

The router addresses the boxes by these pinned addresses (a Tailscale sidecar netns cannot resolve `.lan`). klaus and minerva use macOS *private Wi-Fi addresses*: they must stay **Fixed** for the home SSID or the static lease stops matching — if a box gets a different address, re-map it in `cn-home` `LAN_STATIC_MAPPINGS` and the router's `.env`.

Which to prefer: a Mac when one is serving (higher-quality quant, three times faster prompt processing); travelblock is the always-on fallback at home and the only box on the road. Honest limit: on the Macs a cold Claude Code turn costs ~30 s and the 500k window holds a long session (Claude Code itself compacts at 200k for these rows); travelblock's dense 27B still needs minutes for a cold turn and its 32k window cannot hold a long Claude Code session — `auto` escalates on length. Claude Code also sends a `role: "system"` entry inside `messages` for every router row (it does not recognize the ids); the router folds it into the system prompt before a llama-server sees it (Qwen3.8's template would reject it with a 500 and the row would sit in a 120 s cooldown), so the Qwen rows take Claude Code sessions as well since 2026-12-05.

## Situations

| You are | Do |
|---|---|
| Home, any personal machine | nothing special — `llmrouter.lab.gn.al` resolves on the LAN (step-ca; amun's pki role trusts it; qwen-code gets the root through the dotfiles `NODE_EXTRA_CA_CERTS` export — on macOS fetch the root once: `mkdir -p ~/.config/cn-pki && curl -fsS http://pki.lan/cert/ca.crt -o ~/.config/cn-pki/root_ca.crt`) |
| Away, personal machine | `ts up` — the same name now resolves to the VPS (Let's Encrypt). The local rows work only for boxes that are on the tailnet and awake (klaus with `ts up`, travelblock powered on) |
| Travelling with travelblock, no internet | the router is unreachable; use the direct entries: `seshat install llm.client --set local_host=travelblock.local` (or the travel router's lease IP) and pick `qwen3.8-27b-code` / `-think` in qwen-code |
| A serving Mac without network | `--set local_host=127.0.0.1` keeps direct entries to its own server |
| Work Mac at home | never on the tailnet, but on the LAN: `https://llmrouter.lab.gn.al` works directly (trust the step-ca root for Node as above) |
| Rolled out 2026-10-18 | klaus, minerva, travelblock (`--set local_host=127.0.0.1`); lenovot14 was off — run `seshat remove llm.qwen.local && seshat install llm.client` there |
| Work Mac away | the lab is reachable only through the cn-socksnode proxy, which Claude Code and qwen-code cannot use; forward the router over SSH instead: `ssh -o 'ProxyCommand=nc -x 127.0.0.1:1055 %h %p' -i ~/.ssh/gonzalo_main_private_key.pem -N -L 14000:127.0.0.1:4000 gonzalo@kaiser.lan` then `seshat install llm.client --set router_url=http://127.0.0.1:14000`; back home `--set router_url=https://llmrouter.lab.gn.al` |

## Operating the pieces

```sh
# router (kaiser)
docker compose -p cn-llmrouter ps; docker logs -f cn-llmrouter-litellm-1
git pull && docker compose up -d --force-recreate --no-deps litellm   # after a config.yaml change
# a Mac server
tmux new -s llm 'localllm serve'   # start;  localllm status | localllm stop
seshat install localllm.server --set <var>=<value>   # change a setting, then restart serve
# travelblock
systemctl --user status localllm; journalctl --user -u localllm -f
```

travelblock keeps its tuned settings (`ngl=all`, `server_env=GGML_VK_PREFER_HOST_MEMORY=1`, `kv_quant=q8_0`, `sleep_idle=1800`, MTP on both aliases) and the kernel GTT parameters (`amdgpu.gttsize=22528 ttm.pages_limit=5767168 ttm.page_pool_size=2883584`) — without them the Vulkan device is lost once a long prompt grows the KV cache past the default 14.5 GiB pool. If first-turn latency bites, the designed-in alternative is a 3B-active MoE pair (Qwen3-Coder-30B-A3B / Qwen3.6-35B-A3B) installed with `--set model_file=… model_sha256=… model2_hf_repo=… model2_file=… model2_sha256=…`.

Adding a model or a combination = a few lines in `cn-llmrouter/config.yaml` plus a row in the `llm.client` templates; the end-to-end test (`cn-llmrouter/test`) proves it from a fresh VM.
