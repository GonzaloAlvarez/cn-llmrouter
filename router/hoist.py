"""cn-llmrouter — LiteLLM pre-call hook: hoist mid-conversation system messages.

Claude Code sends some reminder and environment text as ``{"role": "system"}``
entries *inside* ``messages`` (after the first user turn) for Claude Opus 4.8,
newer models and every model id it does not recognize — which is every row of
this router (gateway compatibility guide, "Mid-conversation system messages";
seen with 2.1.303 and 2.1.337). Anthropic, Bedrock and Fireworks accept that
shape. The llama-server rows do not: the Qwen3.8 chat template raises
"System message must be at the beginning" for any system/developer message
outside the leading run, llama-server answers **500** (not 400, so Claude
Code's own retry-without-system-messages never fires), LiteLLM cools the
healthy box down (``allowed_fails: 1``) and every client sees
``429 … All deployments for selected model are in cooldown`` for 120 s.

This hook runs on ``/v1/messages`` before routing. For model groups that can
reach a llama-server deployment (``openai/…``) or go through an auto router
(which may pick the local pool) it moves those entries, in order, into the
top-level ``system`` block list and drops them from ``messages``
(``cache_control`` markers on the moved text are dropped; the client's own
``system`` blocks are kept untouched). Cloud-only rows are left exactly as
the client sent them. llama-server accepts ``[system, system, user]`` on both
``/v1/responses`` and ``/v1/chat/completions`` (checked 2026-12-05).

Referenced from config.yaml as
``litellm_settings.callbacks: ["prometheus", "router.hoist.handler"]``
(./router is mounted read-only at /app/router, next to the config file).
Unit tests: ``python3 -m unittest tests/test_hoist.py`` (no litellm needed).
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Optional

try:
    from litellm.integrations.custom_logger import CustomLogger
except ImportError:  # unit tests outside the litellm image
    class CustomLogger:  # type: ignore[no-redef]
        pass

try:
    # the proxy routes this logger to stdout at LITELLM_LOG level; a bare
    # logging.getLogger("litellm") INFO line never shows up in `docker logs`
    from litellm._logging import verbose_proxy_logger as log
except ImportError:  # unit tests outside the litellm image
    log = logging.getLogger("litellm")

STRAY_ROLES = ("system", "developer")
HOIST_CALL_TYPES = ("anthropic_messages", "aanthropic_messages")
# litellm_params.model prefixes whose requests can end on a llama-server
HOIST_MODEL_PREFIXES = ("openai/", "auto_router/")


def _text_blocks(content: Any) -> list[dict[str, str]]:
    """Plain Anthropic text blocks for a message's content (markers stripped)."""
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content.strip() else []
    blocks: list[dict[str, str]] = []
    if isinstance(content, list):
        for block in content:
            if isinstance(block, str):
                if block.strip():
                    blocks.append({"type": "text", "text": block})
            elif isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text")
                if isinstance(text, str) and text.strip():
                    blocks.append({"type": "text", "text": text})
    return blocks


def _system_as_list(system: Any) -> list[Any]:
    """The request's own `system` as a block list, kept as the client sent it."""
    if isinstance(system, str):
        return [{"type": "text", "text": system}] if system.strip() else []
    if isinstance(system, list):
        return list(system)
    return []


def hoist_system_messages(data: dict) -> int:
    """Move role:system/developer entries out of data["messages"] into data["system"].

    Mutates ``data`` in place and returns how many entries were moved.
    """
    messages = data.get("messages")
    if not isinstance(messages, list):
        return 0
    stray = [m for m in messages if isinstance(m, dict) and m.get("role") in STRAY_ROLES]
    if not stray:
        return 0
    system = _system_as_list(data.get("system"))
    for entry in stray:
        system.extend(_text_blocks(entry.get("content")))
    data["messages"] = [m for m in messages if not (isinstance(m, dict) and m.get("role") in STRAY_ROLES)]
    if system:
        data["system"] = system
    return len(stray)


def _proxy_router() -> Any:
    try:
        from litellm.proxy import proxy_server  # type: ignore[import-not-found]
    except Exception:
        return None
    return getattr(proxy_server, "llm_router", None)


def needs_hoist(model_name: Any, router: Any = None) -> bool:
    """False only when every deployment of the group is a cloud backend.

    Unknown groups, a missing router and lookup errors all hoist: a leading
    `system` is accepted by every backend, so hoisting is the safe default.
    """
    if not isinstance(model_name, str) or not model_name:
        return True
    if router is None:
        return True
    try:
        deployments = router.get_model_list(model_name=model_name) or []
    except Exception:
        return True
    if not deployments:
        return True
    for deployment in deployments:
        params = deployment.get("litellm_params") if isinstance(deployment, dict) else getattr(deployment, "litellm_params", None)
        model = params.get("model") if isinstance(params, dict) else getattr(params, "model", None)
        if str(model or "").startswith(HOIST_MODEL_PREFIXES):
            return True
    return False


class SystemMessageHoist(CustomLogger):
    """`async_pre_call_hook` for the proxy's /v1/messages route."""

    def __init__(self, router_getter: Optional[Callable[[], Any]] = None) -> None:
        super().__init__()
        self._router_getter = router_getter or _proxy_router

    async def async_pre_call_hook(self, user_api_key_dict: Any, cache: Any, data: dict, call_type: str) -> Optional[dict]:
        if call_type not in HOIST_CALL_TYPES or not isinstance(data, dict):
            return None
        model = data.get("model")
        if not needs_hoist(model, self._router_getter()):
            return None
        moved = hoist_system_messages(data)
        if not moved:
            return None
        log.info(
            "cn-llmrouter hoist: model=%s moved %d mid-conversation system message(s) into `system` (%d blocks now)",
            model, moved, len(data.get("system") or []),
        )
        return data


handler = SystemMessageHoist()
