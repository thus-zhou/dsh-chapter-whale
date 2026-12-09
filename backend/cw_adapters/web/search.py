from __future__ import annotations

from typing import Any, Dict, List


class StaticSearchProvider:
    """Deterministic provider for tests and offline demos."""

    def __init__(self, corpus: List[Dict[str, Any]] | None = None) -> None:
        self.corpus = corpus or []

    def search(self, query: str, limit: int = 5) -> Dict[str, Any]:
        terms = [term for term in query.lower().split() if term]
        hits = []
        for item in self.corpus:
            blob = (item.get("title", "") + " " + item.get("snippet", "")).lower()
            if all(term in blob for term in terms) or not terms:
                hits.append({**item, "fetchedAt": item.get("fetchedAt", "2026-01-01T00:00:00Z")})
            if len(hits) >= limit:
                break
        return {"query": query, "results": hits, "source": "static-fixture"}
