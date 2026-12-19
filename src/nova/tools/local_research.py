"""Bounded, offline retrieval from NOVA's ingested documents."""

import re
import sqlite3
from collections import Counter, deque
from contextlib import closing
from pathlib import Path

from pydantic import BaseModel, Field

from nova.tools.policy import ToolCapability
from nova.tools.registry import BaseTool


_WORD = re.compile(r"[^\W_]+")
_STOP_WORDS = {"the", "for", "and", "what", "how", "are", "with", "from",
               "is", "of", "in", "at", "to", "on", "or", "as", "an", "by"}
_EXCERPT = 800


def _best_excerpt(text: str, terms: set[str]) -> tuple[int, str]:
    """Rank a passage by the distinct query terms visible in the returned window."""
    window: deque[tuple[int, str]] = deque()
    counts: Counter[str] = Counter()
    score = start = 0
    for match in _WORD.finditer(text):
        term = match.group().casefold()
        if term not in terms or len(match.group()) > _EXCERPT:
            continue
        window.append((match.start(), term))
        counts[term] += 1
        while match.end() - window[0][0] > _EXCERPT:
            _, expired = window.popleft()
            counts[expired] -= 1
            if not counts[expired]:
                del counts[expired]
        if len(counts) > score:
            score = len(counts)
            center = (window[0][0] + match.end()) // 2
            start = max(0, min(center - _EXCERPT // 2, len(text) - _EXCERPT))
            if score == len(terms):
                break
    return score, text[start:start + _EXCERPT]


class SearchInput(BaseModel):
    query: str = Field(min_length=1, max_length=4096)


class LocalResearchTool(BaseTool):
    name = "search_local_documents"
    description = "Search completed local ingestions for relevant passages."
    required_capabilities = [ToolCapability.WORKSPACE_READ.value]
    parameters_model = SearchInput

    def __init__(self, database: Path = Path("data/memory/nova_memory.db")) -> None:
        self.database = database

    def run(self, query: str) -> list[dict[str, str]]:
        terms = {word for word in _WORD.findall(query.casefold()) if len(word) >= 2} - _STOP_WORDS
        if not terms or not self.database.is_file():
            return []
        uri = self.database.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='document_chunks'"
            ).fetchone():
                return []
            rows = db.execute("""
                SELECT c.document_url, c.text
                FROM document_chunks c JOIN scraped_documents d ON d.url = c.document_url
                WHERE d.status = 'completed' AND c.text IS NOT NULL
                ORDER BY c.created_at DESC, c.rowid DESC LIMIT 500
            """)
            hits: dict[str, tuple[int, str]] = {}
            for url, text in rows:
                score, excerpt = _best_excerpt(text, terms)
                if score > hits.get(url, (0, ""))[0]:
                    hits[url] = score, excerpt
        ranked = sorted(hits, key=lambda url: hits[url][0], reverse=True)
        return [{"url": url, "excerpt": hits[url][1]} for url in ranked[:3]]
