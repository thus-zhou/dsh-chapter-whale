"""Normalise provider usage into mutually exclusive buckets."""

from __future__ import annotations

from typing import Any, Dict, Optional


def openai_usage(payload: Dict[str, Any], *, protocol: str = "openai-chat",
                 reasoning_included: Optional[bool] = None) -> Dict[str, Any]:
    prompt = payload.get("prompt_tokens")
    completion = payload.get("completion_tokens")
    cached = None
    details = payload.get("prompt_tokens_details") or {}
    if isinstance(details, dict):
        cached = details.get("cached_tokens")
    reasoning = None
    completion_details = payload.get("completion_tokens_details") or {}
    if isinstance(completion_details, dict):
        reasoning = completion_details.get("reasoning_tokens")
    uncached = None
    if prompt is not None:
        uncached = int(prompt) - int(cached or 0)
        if uncached < 0:
            uncached = None
    return {
        "uncachedInput": uncached,
        "cacheRead": None if cached is None else int(cached),
        "cacheWrite": None,
        "outputTotal": None if completion is None else int(completion),
        "reasoning": None if reasoning is None else int(reasoning),
        "reasoningIncludedInOutput": reasoning_included,
        "source": "reported" if prompt is not None or completion is not None else "unknown",
        "protocol": protocol,
    }


def dsh_split_usage(payload: Dict[str, Any], *, reasoning_included: Optional[bool] = None) -> Dict[str, Any]:
    """DSH reports input already split; never add cache to input twice."""
    input_total = payload.get("inputTokens", payload.get("input_tokens"))
    cache_read = payload.get("cacheReadTokens", payload.get("cache_read_tokens"))
    cache_write = payload.get("cacheWriteTokens", payload.get("cache_write_tokens"))
    output = payload.get("outputTokens", payload.get("output_tokens"))
    reasoning = payload.get("reasoningTokens", payload.get("reasoning_tokens"))
    return {
        "uncachedInput": None if input_total is None else int(input_total),
        "cacheRead": None if cache_read is None else int(cache_read),
        "cacheWrite": None if cache_write is None else int(cache_write),
        "outputTotal": None if output is None else int(output),
        "reasoning": None if reasoning is None else int(reasoning),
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
