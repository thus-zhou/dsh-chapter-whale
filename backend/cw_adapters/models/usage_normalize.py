"""Normalise provider usage into mutually exclusive buckets."""

from __future__ import annotations

from typing import Any, Dict, Optional


def _count(value: Any) -> Optional[int]:
    """Provider counters are integers; negative/garbage fields become unknown."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if number != value or number < 0:
        return None
    return number


def openai_usage(payload: Dict[str, Any], *, protocol: str = "openai-chat",
                 reasoning_included: Optional[bool] = True) -> Dict[str, Any]:
    """Normalise OpenAI usage.

    ``completion_tokens`` already contains ``reasoning_tokens`` for OpenAI
    chat/reasoning models, so inclusion defaults to true.  A model profile may
    pass the real value through ``reasoning_included``.
    """
    prompt = _count(payload.get("prompt_tokens"))
    completion = _count(payload.get("completion_tokens"))
    cached = None
    details = payload.get("prompt_tokens_details") or {}
    if isinstance(details, dict):
        cached = _count(details.get("cached_tokens"))
    if cached is None:
        # DeepSeek reports its context cache as prompt_cache_hit_tokens.
        cached = _count(payload.get("prompt_cache_hit_tokens"))
    reasoning = None
    completion_details = payload.get("completion_tokens_details") or {}
    if isinstance(completion_details, dict):
        reasoning = _count(completion_details.get("reasoning_tokens"))
    uncached = None
    if prompt is not None:
        uncached = prompt - (cached or 0)
        if uncached < 0:
            uncached = None
    return {
        "uncachedInput": uncached,
        "cacheRead": cached,
        "cacheWrite": None,
        "outputTotal": completion,
        "reasoning": reasoning,
        "reasoningIncludedInOutput": reasoning_included,
        "source": "reported" if prompt is not None or completion is not None else "unknown",
        "protocol": protocol,
    }


def dsh_split_usage(payload: Dict[str, Any], *, reasoning_included: Optional[bool] = None) -> Dict[str, Any]:
    """DSH reports input already split; never add cache to input twice."""
    input_total = _count(payload.get("inputTokens", payload.get("input_tokens")))
    cache_read = _count(payload.get("cacheReadTokens", payload.get("cache_read_tokens")))
    cache_write = _count(payload.get("cacheWriteTokens", payload.get("cache_write_tokens")))
    output = _count(payload.get("outputTokens", payload.get("output_tokens")))
    reasoning = _count(payload.get("reasoningTokens", payload.get("reasoning_tokens")))
    return {
        "uncachedInput": input_total,
        "cacheRead": cache_read,
        "cacheWrite": cache_write,
        "outputTotal": output,
        "reasoning": reasoning,
        "reasoningIncludedInOutput": reasoning_included,
        "source": "reported" if any(v is not None for v in (input_total, output)) else "unknown",
        "protocol": "dsh-bridge",
    }


def estimate_from_text(prompt_text: str, output_text: str) -> Dict[str, Any]:
    """Only used when the provider reports nothing; labelled estimated, never billed."""
    return {
        "uncachedInput": max(1, len(prompt_text) // 3),
        "cacheRead": 0,
        "cacheWrite": 0,
        "outputTotal": max(1, len(output_text) // 3),
        "reasoning": 0,
        "reasoningIncludedInOutput": True,
        "source": "estimated",
        "protocol": "text-estimate",
    }
