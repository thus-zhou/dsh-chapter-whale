"""Context assembly for the loop: only current book, adopted rules and cited evidence."""

from __future__ import annotations

from typing import Any, Dict, List, Optional


class ContextBuilder:
    def __init__(self, journal, books=None) -> None:
        self.journal = journal
        self.books = books

    def build(self, session_id: str, *, book_id: Optional[str], max_messages: int = 30,
              max_chars: int = 24000) -> List[Dict[str, Any]]:
        messages = self.journal.messages(session_id, limit=max_messages)
        out: List[Dict[str, Any]] = []
        used = 0
        for message in messages:
            text = message["text"][:4000]
            if used + len(text) > max_chars:
                break
            used += len(text)
            out.append({"role": message["role"], "content": text})
        return out
