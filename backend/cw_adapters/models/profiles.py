"""Load provider/model profiles from SQLite into adapter configuration.

Only the composition root needs this module: adapters receive plain values and
the model never sees a credential, just an opaque ``secret_ref``.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from cw_core.errors import Invalid, NotFound

DEFAULT_EFFORTS = ["auto", "low", "medium", "high"]

PROVIDER_PROTOCOLS = ("openai-chat", "openai-compatible")


def catalog_from_db(db, provider_id: str) -> List[Dict[str, Any]]:
    provider = db.one("SELECT * FROM providers WHERE provider_id=?", (provider_id,))
    if provider is None:
        raise NotFound(f"provider {provider_id} not found")
    models = []
    for row in db.query(
        "SELECT * FROM model_profiles WHERE provider_id=? ORDER BY model_id", (provider_id,)
    ):
        try:
            efforts = json.loads(row["efforts_json"])
        except ValueError:
            efforts = list(DEFAULT_EFFORTS)
        models.append({
            "modelId": row["model_id"],
            "toolMode": row["tool_mode"],
            "efforts": efforts,
            "usageProtocol": row["usage_protocol"],
            "reasoningIncludedInOutput": (
                None if row["reasoning_included_in_output"] is None
                else bool(row["reasoning_included_in_output"])
            ),
            "streamUsage": row["stream_usage"],
            "displayName": row["display_name"],
        })
    return models


def build_openai_compatible(db, provider_id: str, *, secret_resolver: Any = None,
                            base_url: Optional[str] = None, timeout: float = 120.0):
    """Build the compatible adapter from ``providers`` + ``model_profiles``.

    The provider row supplies protocol/base URL/secret_ref; the adapter resolves
    the ref through the vault only when it is about to call the provider.
    """
    from .openai_compatible import OpenAICompatibleModel

    provider = db.one("SELECT * FROM providers WHERE provider_id=?", (provider_id,))
    if provider is None:
        raise NotFound(f"provider {provider_id} not found")
    protocol = provider["protocol"] or "openai-chat"
    if protocol not in PROVIDER_PROTOCOLS:
        raise Invalid(f"provider {provider_id} uses unsupported protocol {protocol}")
    resolved_base = base_url or provider["base_url"]
    if not resolved_base:
        raise Invalid(f"provider {provider_id} has no base URL")
    return OpenAICompatibleModel(
        provider_id=provider_id,
        base_url=resolved_base,
        model_catalog=catalog_from_db(db, provider_id),
        secret_ref=provider["secret_ref"],
        secret_resolver=secret_resolver,
        timeout=timeout,
        protocol=protocol,
    )
