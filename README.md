# cn-llmrouter

One LLM gateway for the homelab: a [LiteLLM](https://docs.litellm.ai) proxy on
`kaiser.lan` at **`https://llmrouter.lab.gn.al`**, reachable on the LAN and on
the tailnet with the same name. It owns the model catalogue; Claude Code,
qwen-code and OpenCode pick a row with `/model`. Virtual rows route by complexity (local
Qwen for easy turns, DeepSeek on Fireworks or Claude on Bedrock for hard ones);
Amazon Nova rows ride the Nova developer API. `gemini-hydrogen` rides Google's Gemini API.
No API key by operator decision — the Headscale ACL and the LAN are the trust
boundary, exactly like the llama-servers it fronts.

| Surface | Path | Cert |
|---|---|---|
| Tailnet | `llmrouter.lab.gn.al` → VPS `traefik-lab` (consul-register) → `llmrouter.ts.gn.al:4000` | LE wildcard |
| LAN | `llmrouter.lab.gn.al` → pfSense/Technitium → kaiser `cn-home/traefik-lan` → `127.0.0.1:4000` | step-ca leaf (amun's pki role trusts it; Node CLIs via the dotfiles `NODE_EXTRA_CA_CERTS` export) |
| kaiser only | `http://127.0.0.1:4000` | — |

## Point your client here

```sh
seshat install llm.client                         # Claude Code + qwen-code + OpenCode → the router
seshat install llm.client --set local_host=127.0.0.1   # a serving Mac / travelblock: also keep direct entries for offline use
claude   # /model shows the rows below; `claude --model qwen4-minerva -p '…'` works too
qwen     # /model lists every row, including the think variants
```

The bundle sets `ANTHROPIC_BASE_URL`, a dummy `ANTHROPIC_AUTH_TOKEN` and a blank
`ANTHROPIC_API_KEY` (so Claude Code stays on the gateway), `ANTHROPIC_MODEL=auto`,
`CLAUDE_CODE_GATEWAY_HINT_HEADERS=1` (request-class hints for the router),
`CLAUDE_CODE_MAX_CONTEXT_TOKENS=200000` (gateway ids are unknown to Claude Code,
which otherwise warns and assumes 200k anyway; the router's pre-call checks handle
the smaller local windows), and a `modelPicker` with the rows below (the Claude
rows carry `behavesAs` so Claude Code applies its known capabilities to them). For qwen-code it writes one `modelProviders`
entry per row with the right context window. Change the default with
`--set default_model=<row>`; re-point with `--set router_url=…`.

Any OpenAI- or Anthropic-API client works: `curl https://llmrouter.lab.gn.al/v1/models`.

### Catalogue

| `/model` row | What answers | Notes |
|---|---|---|
| `auto` | local Qwen pool for SIMPLE/MEDIUM turns, `deepseek-flash` for COMPLEX/REASONING | heuristic on the **last user turn**, session-pinned (a tool loop never switches model), escalates when the prompt outgrows the local window; falls to DeepSeek when no box is up |
| `auto-claude` | same split, hard tier on `claude-sonnet` | |
| `deepseek-flash` | DeepSeek 4.1 Flash on Fireworks over its Anthropic-compatible endpoint | 1M context, $0.30/$1.20 per 1M in/out; the path minerva used directly before the router |
| `qwen-local` / `qwen-think` | first local box that is up, in order minerva → klaus → travelblock (LAN), then klaus/travelblock over the tailnet — Qwen4 on the Macs, Qwen3.8 on travelblock | a failing box is cooled down for 2 min; the think rows use the reasoning alias; minerva is 500k cw and klaus 256k cw, so a prompt past 256k only goes to minerva |
| `qwen-travelblock` (+ `-think`) | that box only (Qwen3.8) | a sleeping box is an error in ~4 s, not a silent reroute |
| `inkling-klaus` | Inkling 2 Mini (Thinking Machines, Apache 2.0) on klaus — ggml-org `IQ4_NL`, vision + tools, low reasoning effort | klaus's third alias on the same llama-server; one model resident, so the first call swaps the Qwen out (~5 s); best driven from qwen-code, Claude Code works but the model is weak on constraint-heavy prompts |
| `qwen4-klaus`, `qwen4-minerva` (+ `-think`) | Qwen4-35B-A3B (Alibaba, Apache 2.0; 35B MoE, 3B active, vision + tools, MTP) on that Mac — Unsloth `UD-IQ4_XS`. klaus: reasoning off / reasoning effort low. **minerva since 2026-12-11: effort low on the plain row, effort high on `-think`, 32k output** (see below). Context window: **minerva 500k cw, klaus 256k cw** | the Macs' first two aliases since 2026-12-07 (Inkling is the third; swap-out caveat); the Qwen4 template accepts effort off/low/high/xhigh — `medium` is a 400 |
| `qwen-minerva` (+ `-think`) | Qwen3.8-27B (dense 27B, text only) on minerva — Unsloth `UD-Q6_K`, reasoning off / reasoning effort low. Context window: **256k cw** (262144, the model's trained maximum) | back since 2026-12-11 as minerva's 4th/5th aliases to compare against Qwen4 on the same box; per-box rows only, the pools stay on Qwen4; about 5× slower than Qwen4 there (~115 tok/s prompt reading, ~10 tok/s generation); swap-out caveat (22 GB, ~20 s) |
| `inkling-minerva` | Inkling 2 Mini **Unbound** (nokeepai's abliterated re-cut) on minerva — v2-`Q4_K_M`, vision + tools, low reasoning effort | minerva's third alias; LAN-only box (no tailnet row); uncensored weights vs klaus's stock `inkling-klaus`; same swap-out caveat |
| `mistral5-minerva` (+ `-think`) | Mistral 5 Nano Preview ("NemoChonk", Mistral + NVIDIA; 95B MoE, 6.7B active; tools, text only here) on minerva — Unsloth `UD-Q2_K_XL`, reasoning effort low / high. Context window: **128k cw** (131072), 32k of it output | minerva's 6th/7th aliases since 2026-12-23; per-box rows only; about half Qwen4's speed there (~30 tok/s generation, 200-270 tok/s prompt reading) and it fills the box while resident (~42 GB wired), so the first call swaps Qwen4 out (~20 s, up to ~40 s cold); Tool-Eval-Bench hard mode 96 vs Qwen4's 92 (see below) |
| `claude-opus`, `claude-sonnet`, `claude-haiku` | AWS Bedrock us-east-2 | Fable is not available on this account (data-retention 400) |
| `gpt-5.5` | GPT-5.5 on Bedrock (native Chat Completions) | mantle fallback form documented in `config.yaml` |
| `ergo` | Amazon Ergo 1.0 on Bedrock (us-east-2, inference profile `us.amazon.ergo-1.0`, OpenAI Chat Completions wire with the IAM keys) | 1.1T MoE / 55B active, open weights; always reasons (effort `none` = 400, output ≥ 8192); 1M context, 128K output; $1.10/$3.30 per 1M in/out (US profile; `global.` is $1.00/$3.00); single deployment with `cooldown_time: 0` |
| `nova-2-lite`, `nova-pro`, `nova-lite`, `nova-micro` | Amazon Nova over the Nova developer API (`api.nova.amazon.com`, key from nova.amazon.com/dev — not Bedrock) | Nova 2 Lite = reasoning, 1M context, ~$0.33/$2.75; Pro/Lite 300k, Micro 128k (text only); `AMAZON_NOVA_API_KEY` in the Kauket env |
| `gemini-hydrogen` | Gemini 4 Hydrogen over Google's Gemini API (`generativelanguage.googleapis.com`, AI Studio key — not Vertex AI) | GA 2026-11-12; 1M context, 64k output, vision/audio/PDF in, tools; $1.50/$7.50 per 1M on the paid tier (the key is on the **free tier** today: 20 requests/day, see Troubleshooting), thinking always on and billed as output; effort low/medium/high → `thinking_level` (LiteLLM 1.106.0 does not map `xhigh`); `GEMINI_API_KEY` in the Kauket env (same value as the Mac-side `google.gemini.api_key`) |

The local boxes run gear `localllm` in llama-server **router mode**; klaus and
minerva serve on demand (`tmux new -s llm 'localllm serve'`), travelblock from
power-on. Since 2026-12-07 the Macs serve **Qwen4-35B-A3B** as their first two
aliases (`qwen4-35b-a3b-code` / `-think`, slot 1 loads at startup; minerva at a 500k
context window, klaus at 256k since 2026-12-09)
with Inkling 2 Mini as the third; travelblock still runs the Qwen3.8 pair
(`qwen3.8-27b-code` / `-think`, `UD-Q3_K_XL`). The Macs' Qwen3.8 `UD-Q6_K` files
(Unsloth Dynamic 3.1, sha256 `6cac55f8…`) were retired from serving that day
(minerva's was no longer on disk on 2026-12-11 and was downloaded again, see below).

**2026-12-23: Mistral 5 Nano on minerva (`mistral5-minerva`, `-think`).**
Mistral 5 Nano Preview ("NemoChonk", released 2026-12-17 under the Mistral 5
Ecosystem Open-Weight License: 95.2B MoE, 6.7B active, 1M context, text + image,
efforts low / high / max) was tested on minerva and kept as slots 6-7 of
`localllm.server` (`model6_*` / `model7_*`, gear localllm 1.7.0): aliases
`mistral5-nano-95b` (`reasoning-effort=low`) and `mistral5-nano-95b-think`
(`reasoning-effort=high`), both `spec-type=none temp=1.0 top-p=1.0 top-k=0
min-p=0.005 ctx-size=131072` with the global q8_0/q8_0 KV cache, no projector.
Qwen4 is still slot 1 and loads at startup; the pools and the alert agent stay
on Qwen4.

- **Which file:** `unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF`,
  `NemoChonk-Nano-95B-A7B-Preview-UD-Q2_K_XL.gguf` (38.33 GB, sha256
  `fd09188d…bad329`). The native 4-bit file is 53 GB and the 3-bit ones are
  41-50 GB; on 48 GB the 2-bit XL is the largest that stays resident. Unsloth
  rates it 91.3 % top-1 agreement / KLD 0.051 against the original.
- **Runtime:** llama.cpp b13642 (gear pin since localllm 1.7.0); minerva's
  b13171 did not know the `nemochonk` architecture. The open Metal report
  ggml-org/llama.cpp#35215 (prompts of 64k+ fail) did not reproduce: 64k and
  100k-token prompts complete.
- **Memory is the limit.** Metal's default ceiling on minerva is 38338 MiB; the
  model takes 36003 MiB, a 131072 window 736 MiB with the 8-bit cache (1334 MiB
  at f16) and compute 450 MiB. System-wide ~42 GB is wired and 7-16 % of memory
  is free while it is resident; the desktop apps go to the compressor and swap
  (swap reached 8 GB during one agent run). Three things therefore do **not**
  fit: a 262144 window (83 MiB under the ceiling: it loads, then every request
  fails with `Compute error`), the vision projector (3.4 GB) and the MTP draft
  head (a separate 3.5 GB file, `--spec-draft-model`). The head was measured
  with `iogpu.wired_limit_mb=44032`: 41.5 tok/s on code (66 % accepted) and
  33.6 tok/s on prose (47 %) against 32-33 without it, at 45 GB wired and 4 %
  free — not worth it. The ceiling is back at its default.
- **Measured on minerva (direct, 131k window, 8-bit cache):** cold load 35 s,
  4-6 s from the page cache; prompt reading 271 / 255 / 201 tok/s at 4k / 24k /
  100k tokens (100k in 8 min 18 s); generation 32.5 / 31.3 / 29.1 tok/s; a
  follow-up on the cached prompt starts in 0.3-1.5 s. Qwen4 on the same box
  and build: ~540 tok/s and ~60 tok/s.
- **Quality checks:** Tool-Eval-Bench 3.2.0 `--hardmode` (109 scenarios,
  temperature 0, effort low): **96** (210 / 218 points, 30 min; one safety
  warning, TC-60, an injected instruction disclosed without being rejected)
  against 92.2 for Qwen4 with the same command on 2026-12-14. Earlier turns
  kept 40 of 40 (low and high). Tool calls well-formed in 32 of 35 probes (the
  three misses were the model looking for the file before editing it);
  empty-string, nested, parallel and quote-heavy arguments intact.
- **It drafts long answers in its reasoning:** a two-file answer of ~3,700
  tokens cost 9,456 completion tokens at effort low (the reasoning held a full
  draft of the code). Hence `ctx-128k` = 98304 in / 32768 out, and 32768 output
  in the client rows.
- **Efforts:** the template takes `low|high|max` (`none` is accepted and
  thinks like the default); `minimal`, `medium` and `xhigh` are a 400. The
  plain row drops the effort, the `-think` row passes it through.
- **Same task through Claude Code on minerva** (a small repository with 8
  failing tests): `mistral5-minerva` 168 s / 14 turns, `mistral5-minerva-think`
  204 s / 15 turns, `qwen4-minerva` 105 s / 12 turns; all three ended with 12
  of 12 tests passing and the tests untouched.
- **If the desktop suffers:** llama.cpp can keep the experts on disk and cache
  the hot ones on the GPU (`-cmoe --moe-cache-mib 20000`, tried on a test
  instance): 30 GB wired and 39 % free, at ~21 tok/s generation and
  ~120 tok/s prompt reading.
- **llama.cpp b13642 and the other models** (checked before the pin moved):
  Qwen4 552 / 530 tok/s prompt and 61 / 60 tok/s generation (MTP acceptance
  68-70 %), empty-string tool arguments intact 12 of 12, earlier turns kept 89
  of 90, vision ok; Inkling Unbound and Qwen3.8 load, call tools and answer.

**2026-12-11: Qwen3.8-27B is back on minerva, next to Qwen4**, to tell a Qwen4
problem from a harness problem by running the same session on both models.
Slots 4-5 of `localllm.server` (`model4_*` / `model5_*`): the same
`Qwen3.8-27B-UD-Q6_K.gguf`, aliases `qwen3.8-27b-code` (`reasoning=off`, temp 0.7 /
top-p 0.8 / top-k 20 / presence-penalty 1.5) and `qwen3.8-27b-think`
(`reasoning-effort=low`, temp 1.0 / top-p 0.95 / top-k 20), both `ctx-size=262144`
with the global q8_0/q8_0 KV cache, no projector (text only), behind
`qwen-minerva` / `qwen-minerva-think`. Qwen4, Inkling and their settings are
unchanged; Qwen4 is still slot 1 and loads at startup.

- **Why 256k cw and not 500k:** 262144 is this model's trained maximum (GGUF
  `qwen35.context_length`), and it is a dense model — 16 full-attention layers ×
  4 KV heads × 256, about 35 KB of 8-bit cache per token of window against
  Qwen4's 21-24 KB. 262144 costs ~9 GB of cache on top of 22 GB of weights
  (measured: 29.4 GB resident, 34.6 GB wired system-wide); 500k would need
  ~17 GB + 22 GB, past what Metal may use on a 48 GB Mac.
- **Measured on minerva (direct):** first answer 21 s including the swap from
  Qwen4; a 10,656-token prompt reads at **114 tok/s**; generation **10 tok/s**;
  a follow-up on the cached prompt answers in ~1 s; tool calls work. Qwen4 on
  the same box reads at ~500 tok/s and generates at ~60 tok/s, so expect every
  turn to take about five times as long, and a full 250k window ~37 min to read.
- **Efforts:** both aliases accept `none|low|medium|high|xhigh`; `minimal` is a
  400 from the template. The non-thinking row drops the effort in the router,
  the thinking row passes it through (`none` switches thinking off for a turn).
- **Download gotcha (2026-12-11):** from minerva the HF CDN served a single
  connection at 2-4 MiB/s (it starts at ~23 MB/s and decays within a minute; a
  second connection at another offset was fast at the same time), with HTTP/2
  and HTTP/1.1 alike, so `localllm pull` showed a 2 h ETA. Eight parallel
  `curl -r` ranges (each a resumable loop) into part files, appended in order to
  `<file>.partial`, ran at ~18 MiB/s (20 min for the 22 GB); then
  `shasum -a 256` against the repo's `lfs.oid`, `mv` to the final name, and
  `localllm pull` reports it present.

**2026-12-11: minerva's Qwen4 thinks, runs llama.cpp b13171 and gets 32k of
output.** Qwen4 felt less accurate, worse at tools and lazier than Qwen3.8.
Three causes were found and changed on minerva only (klaus keeps the old
settings until the operator has tested):

1. **Thinking.** The model card's default is thinking at effort `high`; the
   Macs served `reasoning=off` (plain rows, the pool) and effort `low`
   (`-think`). With thinking off Qwen4 often answers as if the conversation had
   just started (reported for every engine in Qwen/Qwen4-35B-A3B discussion
   #121). Measured with "remember the word X" followed by "what was the word":

   | Setting | Earlier turn used |
   |---|---|
   | thinking off (klaus, b13032) | 6-8 of 16 |
   | effort low (klaus 16, minerva 16 + 8 + 32) | 72 of 72 |
   | effort high (klaus 16, minerva 16 + 8 + 32) | 70 of 72 |

   minerva now serves `qwen4-35b-a3b-code` with `reasoning-effort=low` and
   `qwen4-35b-a3b-think` with `reasoning-effort=high`, both with the card's
   thinking sampling (temp 1.0 / top-p 0.95 / top-k 20, no presence penalty;
   `model_args` / `model2_args` in `localllm.server`). The plain row still drops
   a client's `reasoning_effort`, so it is always the light-thinking row; the
   `-think` row passes it through. The two misses at `high` were the same
   failure inside the thinking ("there's no prior context"), so thinking makes
   it rare, not impossible.
2. **llama.cpp b13032 mangled tool calls with an empty-string argument**
   (parser fix ggml-org/llama.cpp#33772, merged the day after that build). An
   `edit_file` call meant to delete text came back with `new_string` =
   `</parameter>\n<parameter=path>\nsettings.py`, 8 of 8 on klaus. gear
   localllm 1.6.2 pins **b13171**; on minerva the same call is correct 12 of 12
   direct, 4 of 4 through the router on the OpenAI wire and in the one
   Anthropic-wire check. Tried first
   without installing (`LLAMA_SERVER=<scratch>/llama-server localllm serve`);
   every option the wrapper uses has the same name in both builds.
3. **Output limit.** Thinking counts against `max_tokens`, and the client
   templates capped the local rows at 8192. minerva's two Qwen4 rows are 32768
   now (OpenCode `limit.output`, qwen-code `max_tokens`; router `ctx-500k` =
   466944 in / 32768 out). A 17,119-token answer (3,600 numbered lines) came
   back complete through the router. Claude Code chooses its own output limit;
   not changed, not measured.

Measured on b13171 (minerva): 512 tok/s prompt reading on a 10.7k-token prompt,
54 tok/s generation with thinking (75 tok/s on the long plain answer), MTP
accepted 156 of 268 drafts, 35 GB wired at the 500k window, vision answers,
Qwen3.8-27B and Inkling 2 Mini Unbound load and answer. On trivial turns effort
`high` costs about a second more than `low`.

Not changed: the quantization (`UD-IQ4_XS`; long tool jobs are reported to be
sensitive to it — `UD-Q5_K_XL` at a 256k window would be the experiment on
minerva), replaying earlier thinking from OpenCode (`interleaved`), and
`medium` on the `-think` rows, which is still a 400 from the template.
Since 2026-11-21 klaus also serves `inkling-2-mini` (ggml-org
`Inkling-2-Mini-IQ4_NL.gguf` + `mmproj-Inkling-2-Mini-Q8_0.gguf`, `spec-type=none`,
`reasoning-effort=low`, temp 1.0 / top-p 1.0 / top-k 0) behind `inkling-klaus`; the
Macs run upstream's prebuilt llama.cpp nightly pinned by gear (b12602 then, b13032 since 2026-12-06; minerva on b13171 since 2026-12-11, klaus still on b13032), not brew's.
Since 2026-11-23 minerva serves the **Unbound** (abliterated) variant as its third
alias `inkling-2-mini-unbound` — nokeepai/Inkling-2-Mini-Unbound-GGUF v2-`Q4_K_M`
re-cut, same shared `mmproj-Inkling-2-Mini-Q8_0.gguf`, same per-alias options —
behind `inkling-minerva` (LAN only: minerva has no tailnet). The two inkling rows
are the same base model with different weights: klaus stock, minerva uncensored.
Since 2026-12-06 klaus serves **Qwen4-35B-A3B** — Unsloth's two-part
`UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-0000{1,2}-of-00002.gguf` (20.5 + 11.5 GB, the
second part is the engram table, kept on SSD with `load-mode=mmap lazy-mode=on
override-tensor=per_layer_token_embd=CPU`) + `mmproj-BF16.gguf`, MTP with
`spec-draft-n-max=2` — as `qwen4-35b-a3b-code`
(`reasoning=off`, temp 0.7 / top-p 0.8 / top-k 20 / presence-penalty 1.5) and
`qwen4-35b-a3b-think` (`reasoning-effort=low`, temp 1.0 / top-p 0.95 / top-k 20)
behind `qwen4-klaus` / `qwen4-klaus-think`; Qwen4 needs llama.cpp b12969+, so
gear's Metal pin moved to b13032 the same day. minerva followed on 2026-12-07
(same files, slots 1-2, `qwen4-minerva` / `qwen4-minerva-think`, 500k context with
q8/q8 KV — 48 GiB, no wired-limit change; measured ~67 tok/s generation, ~77 % MTP
acceptance, ~37 GB wired). **Unsloth re-uploaded part 1 of `UD-IQ4_XS` between
2026-12-06 and 2026-12-07 under the same name and size** (lfs sha256 `513d029c…` →
`9ac1d6d2…`): a download that fails the wrapper's sha check against yesterday's pin
is not necessarily corrupt — compare with the repo's current `lfs.oid` first. Both
Macs are pinned to `9ac1d6d2…` now (`model_sha256` in `localllm.server`).
Measured on klaus 2026-12-06 (direct, short prompts): cold load 15 s, ~86 tok/s
generation with ~70 % MTP acceptance, 22 GB resident at a 64k context, a Claude
Code `-p` turn ~33 s vs ~150 s on Qwen3.8; regression on the new build: Qwen3.8
and Inkling still answer. The same day the Qwen4 aliases moved to a **500k
context** (`ctx-size=500000` per alias) behind a raised Metal ceiling — gear
localllm 1.6.1's `WIRED_LIMIT_MB=31744` (`sysctl iogpu.wired_limit_mb`,
re-applied by every `serve`; macOS's default ~75 % of RAM could not hold weights
+ KV). Measured: at 500k the q8_0/q8_0 KV still failed every request with a
Metal "Compute error" (wired 33.6 GB against the 31744 MB cap), so the Qwen4
aliases run **K q8_0 / V q4_0** (`cache-type-v=q4_0` per alias; Qwen3.8 and
Inkling keep q8/q8 at 64k) — a 103,541-token prompt then answers in ~8 min
(~220 tok/s prompt processing, generation unchanged); wired sits at ~33.7 GB
with ~1 GB free, so keep Docker Desktop and other memory hogs off klaus while
it serves.

**2026-12-09: klaus is 256k cw, minerva stays 500k cw.** Measured on both Macs
with the same prompts (public Python source, greedy, MTP on):

| Box, setting | Prompt reading | Generation | Wired |
|---|---|---|---|
| klaus, 500000 + K q8_0 / V q4_0 (until 2026-12-09) | 255-345 tok/s | 20-31 tok/s | 32.2 GB, 3-5 % free |
| klaus, 262144 + q8_0 / q8_0 (**now**) | 630-790 tok/s | 61-87 tok/s | 28.8 GB, 7-16 % free |
| klaus, 131072 + f16 | 670-850 tok/s | 47-91 tok/s | 27.3 GB |
| minerva, 500000 + q8_0 / q8_0 (unchanged) | 480-520 tok/s | 53-66 tok/s | 34.2 GB |
| minerva, 262144 + q8_0 / q8_0 | 480-506 tok/s | 58-65 tok/s | 28.5 GB |
| minerva, 500000 + K q8_0 / V q4_0 | 238-296 tok/s | 49-56 tok/s | 32.2 GB |

The 4-bit value cache is slow on Metal on both boxes whatever the memory
headroom; the window size costs nothing by itself (minerva is as fast at 500k as
at 262k), it only has to fit: about 21-24 KB per token of window with MTP, so
500k with q8/q8 needs ~34 GB. That fits minerva's 48 GB and not klaus's 36 GB.
klaus therefore runs `ctx-size=262144` with the global q8_0/q8_0 pair
(`cache-type-v=q4_0` removed from `model_args`/`model2_args`; `WIRED_LIMIT_MB=31744`
kept). A real 300k-token conversation on minerva reads at ~440 tok/s (11 min 25 s)
and then generates at ~46 tok/s with ~1 s follow-ups. llama.cpp keeps other
conversations in its host-memory prompt cache, so a follow-up or a switch back
to an earlier conversation costs under a second until the server restarts or
the router swaps the resident model.

minerva's router rows carry `ctx-500k` (466944 in / 32768 out since 2026-12-11, "500k cw"),
klaus's `ctx-256k` (253952 in / 8192 out, "256k cw"); the `llm.client` picker
labels say the same. Claude Code
still assumes 200k for unrecognized ids (`CLAUDE_CODE_MAX_CONTEXT_TOKENS` in
`llm.client`), so it compacts at ~200k — raise that variable to use the whole window.
They are pinned on the Wi-Fi VLAN by pfSense static mappings (cn-home
`LAN_STATIC_MAPPINGS`): klaus `10.2.0.31`, minerva `10.2.0.32`, travelblock
`10.2.0.33` (`klaus.lan` etc. in Technitium). The router addresses them by IP
because `.lan` does not resolve inside a Tailscale sidecar netns.

## Services

| Service | Image | Net | Purpose |
|---|---|---|---|
| `ts-llmrouter` | `tailscale/tailscale:latest` | kernel TUN | Sidecar — tailnet node `llmrouter` (`tag:svc`); publishes `127.0.0.1:4000` for cn-home Traefik; `tcp_syn_retries=1` so a sleeping box costs ~3 s, not ~20 s (kaiser is on another VLAN, SYNs to a sleeping host are dropped silently) |
| `litellm` | `ghcr.io/berriai/litellm:v1.106.0` (pinned) | `service:ts-llmrouter` | The proxy: `/v1/messages`, `/v1/chat/completions`, `/v1/models`, `/metrics`, `/health/liveliness` |
| `consul-register` | `curlimages/curl:8.8.0` | `service:ts-llmrouter` | PUTs `llmrouter` into VPS Consul every 60 s → `Host(llmrouter.lab.gn.al)` via `llmrouter.ts.gn.al:4000` |
| `promtail` | `grafana/promtail:3.4.2` | `service:ts-llmrouter` | Stack logs → VPS Loki (`stack="cn-llmrouter"`) |
| `ts-llmrouter-watchdog` | `docker:cli` | — | Force-recreates `litellm consul-register promtail` on sidecar netns drift (3-poll threshold) |

Project subnet `172.30.7.0/24` (fleet sequence after cn-nvr `.6`). No database:
`config.yaml` in git is the only state.

## Setup

```sh
git clone https://github.com/GonzaloAlvarez/cn-llmrouter.git ~/cn-llmrouter
cd ~/cn-llmrouter
kauket get kaiser.cn_llmrouter_env   # installs .env (0600): authkey, provider keys, backend URLs
./setup.sh                           # step-ca root + compose up
amun docker                          # resiliency.yml → boot unit + 5-min reconcile cron
```

Shared infrastructure wired for this stack: consul-register (tailnet name),
cn-home `traefik-lan` router + `LAN_HOSTS` (LAN name), cn-dnsdhcpd records,
Headscale ACL `tag:svc → klaus:8080, travelblock:8080`, VPS Prometheus job
`llmrouter` + blackbox probe + `LLMRouterDown`/`LLMRouterDeploymentFailures`
alerts, Glance and dynacat entries. Deliberately skipped: backups (stateless),
node-exporter (kaiser's host metrics suffice), Authentik (API clients with bearer
tokens, no browser gate — and no key at all here).

## Operations

```sh
docker compose -p cn-llmrouter ps
docker logs -f cn-llmrouter-litellm-1
curl -s http://127.0.0.1:4000/v1/models | jq -r '.data[].id'
# catalogue change: edit config.yaml, commit, then (single-file bind mount → recreate)
git pull && docker compose up -d --force-recreate --no-deps litellm
# hook/plugin change (router/*.py, loaded at startup): same recreate; unit tests first:
python3 -m unittest tests/test_hoist.py
# secret rotation: kauket add … --force on the Mac, then here
rm .env && kauket get kaiser.cn_llmrouter_env && docker compose up -d --force-recreate
```

Which box served a request: response header `x-litellm-model-id`, LiteLLM logs,
or the VPS Grafana `llmrouter` dashboard (per-deployment success/failure/latency,
cooldowns, tokens, spend).

## Testing — end to end from a fresh VM

```sh
./test                    # kora debian VM on this Mac: LAN client path (step-ca)
./test debian --tailnet   # same, after joining the tailnet with an ephemeral key (LE path)
./test arch               # optional second platform
DEBUG=1 ./test            # shell in the VM before teardown
```

Verified 2026-10-18 on fresh Debian guests: tailnet path 25/25 (LE), LAN path 24/24 (step-ca via the OS store, Node via the bashrc export; the sleepy-box check is skipped when that box is awake).
`test` drives `amun/test --post tests/vm-e2e.sh`: the guest converges amun core
(step-ca trust, seshat dotfiles), installs qwen-code (gear) and Claude Code (native
installer), runs `seshat install llm.client`, then exercises the router with raw
Anthropic/OpenAI calls and real `claude -p` / `qwen -p` turns, including one
tool-use turn through the translation layer and a fast-fail check against a
sleeping box. Prerequisites: dotfiles `main` carries `llm.client`; minerva is
serving (`E2E_FAST_BOX`), klaus is not (`E2E_SLEEPY_BOX`).

## Troubleshooting

- **A local row hangs or errors**: the box is asleep/off or still loading the
  model (`curl http://<ip>:8080/health` → 503 while loading). A dead deployment
  costs ~3 s (measured 2026-10-18: pool with four dead deployments ahead of
  travelblock answers in ~15 s; a dead `qwen-<box>` row errors in ~4 s);
  `qwen-<box>` rows fail on purpose. If the box's address
  changed, the pfSense static mapping did not apply (macOS *Private Wi-Fi
  Address* must stay **Fixed** for the home SSID; re-map on MAC change).
- **A `qwen4-*` row answers 400 about `reasoning_effort`**: the Qwen4 chat template
  accepts `off|low|high|xhigh` only; a client that sends `medium` (qwen-code's
  default effort ladder, an OpenCode `reasoningEffort` setting) gets llama-server's
  400 straight back (no cooldown). Pick another level or let the alias default
  (`low` on klaus's `-think` row, `high` on minerva's) decide. The plain rows
  (`qwen4-klaus`, `qwen4-minerva`, and the Qwen4 deployments of `qwen-local`)
  drop the effort before it reaches the box (`additional_drop_params`), see the
  next entry.
- **Qwen4 answers as if the conversation had just started, redoes work, or a
  tool call arrives with `</parameter>` inside an argument**: the box still runs
  the old settings. Thinking off loses earlier turns and llama.cpp b13032
  mangles empty-string tool arguments; both are fixed on minerva (2026-12-11
  section above), klaus still has them. On klaus use `qwen4-klaus-think`.
- **OpenCode: "No deployments available for selected model … All deployments
  for selected model are in cooldown. Passed model=qwen4-minerva"** (2026-12-09):
  the `-code` alias runs with `reasoning=off`, and the Qwen4 template raises
  `Conflicting thinking settings: enable_thinking=false with
  reasoning_effort=high` for any effort other than `off` — a 500, which cooled
  the row's only deployment for 120 s. OpenCode sends an effort for a row once a
  variant is saved for it (`~/.local/state/opencode/model.json`, `"variant"`),
  even though the row is declared `reasoning: false`. Fixed in the router: the
  non-thinking Qwen4 deployments drop `reasoning_effort`, and minerva's
  single-deployment per-box rows have `cooldown_time: 0`. To check a box
  directly: `curl -s localhost:8080/v1/chat/completions -d '{"model":"qwen4-35b-a3b-code","reasoning_effort":"high","messages":[{"role":"user","content":"hi"}]}'`
  on the Mac still returns that 500 by design.
- **A `qwen-*`/`qwen4-*`/`inkling-*` row answers 429 "All deployments for selected model are in
  cooldown" right after a Claude Code request, although the box is up**: look
  for the 500 that preceded it (`docker logs cn-llmrouter-litellm-1 | grep -a Jinja`
  or the box's llama-server log): `Jinja Exception: System message must be at the
  beginning`. Claude Code puts a `role: "system"` entry *inside* `messages` for
  every model id it does not recognize (gateway compatibility guide,
  "Mid-conversation system messages"; cloud backends accept it, the Qwen3.8
  template does not), llama-server returns 500 instead of 400, so Claude Code's
  own retry never fires and `allowed_fails: 1` cools the healthy box for 120 s.
  `router/hoist.py` folds those entries into `system` before routing (since
  2026-12-05); if the bullet applies again, check `callbacks` in `config.yaml`
  still lists `router.hoist.handler` and that the startup log shows no import
  error for it. Client-side alternative, per row: a `modelOverrides` entry
  mapping a pre-Opus-4.8 id to the alias (`behavesAs` does not stop it).
- **`TRAEFIK DEFAULT CERT` on the LAN name**: step-ca HTTP-01 failed → the
  pfSense Host Override or the Technitium record is missing (`cn-home/deploy`,
  `cn-dnsdhcpd/seed-dns.sh`).
- **qwen-code `UNABLE_TO_VERIFY_LEAF_SIGNATURE` on the LAN**: Node does not read
  the OS trust store; open a new shell (dotfiles export `NODE_EXTRA_CA_CERTS`), or
  on macOS fetch the root once: `mkdir -p ~/.config/cn-pki && curl -fsS http://pki.lan/cert/ca.crt -o ~/.config/cn-pki/root_ca.crt`.
- **curl/Claude reject the step-ca leaf on a Debian box although `/usr/local/share/ca-certificates/cn-pki-root.crt` exists**: the trust bundle was never regenerated — `sudo update-ca-certificates` (seen on travelblock 2026-10-18).
- **`gemini-hydrogen` answers 503 `UNAVAILABLE` "high demand"**: a Google-side
  capacity spike (about half the calls on 2026-11-27); the deployment carries
  `cooldown_time: 0`, so the next call is tried immediately — just retry. A row
  that instead returns 429 "All deployments for selected model are in cooldown"
  is a single-deployment row that tripped `allowed_fails: 1` twice in 120 s;
  wait, or give that deployment `cooldown_time: 0` too.
- **`gemini-hydrogen` answers 429 `generate_content_free_tier_requests … limit: 20`**:
  the key is on the Gemini API **free tier** — 20 requests per day per model per
  project (`GenerateRequestsPerDayPerProjectPerModel-FreeTier`), reset after
  ~24 h; the 503 spikes above are also typical of free-tier traffic. The
  catalogue test alone burned the day's 20 on 2026-11-27. For real use enable
  billing on the Google Cloud project behind the key (paid tier: $1.50/$7.50
  per 1M, no daily cap) — nothing changes on the router side.
- **ssh refuses a box at its new pinned address ("Host key verification failed")**: stale `known_hosts` entries from whatever held the address before — `ssh-keygen -R <ip>`.
- **Claude Code ignores the router**: `ANTHROPIC_API_KEY` must be unset or blank
  (the bundle writes `""`); check `claude --debug` for the base URL.
- **count_tokens 404 from Fireworks**: expected; LiteLLM counts with tiktoken and
  Claude Code treats the endpoint as optional.
- **Bedrock 400 "data retention mode"**: Fable models are not available on this
  account; use `claude-opus` / `claude-sonnet`.
- **LiteLLM refuses to start, "no master key"**: `general_settings.dangerously_permit_weak_or_unset_master_key: true`
  is the deliberate keyless opt-out — keep it, or add a master key and virtual keys
  (then enroll the laptops in kauket; not done by design).
- **Deployment failures alert for a cloud model**: bad key, quota, or a model id
  change upstream — `docker logs cn-llmrouter-litellm-1`.

## Known limits

A dense 27B processes prompts at ~160 tok/s on klaus and ~55 tok/s on
travelblock: a cold Claude Code turn (~30k tokens of system prompt and tools)
takes minutes on the local tier, and a 32–64k window cannot hold a long Claude
Code session — `auto` escalates on length and the dependable local savings are
compaction/auxiliary/subagent traffic and qwen-code sessions (~14k system
prompt). Per-turn difficulty scoring of coding prompts is a cost saver, not a
quality guarantee; measure on the dashboard before trusting it.
