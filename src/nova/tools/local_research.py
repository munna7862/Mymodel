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


def _best_excerpt(text: str, terms: set[str]) -> tuple[int, str, int]:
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
    return score, text[start:start + _EXCERPT], start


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
            # Legacy indexes remain searchable, but cannot supply verified evidence.
            docs = {row[1] for row in db.execute("PRAGMA table_info(scraped_documents)")}
            chunks = {row[1] for row in db.execute("PRAGMA table_info(document_chunks)")}
            metadata = ""
            if {"fetched_at", "risk_score", "content_hash", "source_type"} <= docs and "chunk_id" in chunks:
                metadata = ", d.fetched_at, d.risk_score, d.content_hash, d.source_type, c.chunk_id, c.created_at"
            db.row_factory = sqlite3.Row
            rows = db.execute(f"""
                SELECT c.document_url, c.text {metadata}
                FROM document_chunks c JOIN scraped_documents d ON d.url = c.document_url
                WHERE d.status = 'completed' AND c.text IS NOT NULL
                ORDER BY c.created_at DESC, c.rowid DESC LIMIT 500
            """)
            hits: dict[str, tuple[int, dict[str, str]]] = {}
            for row in rows:
                url, text = row[:2]
                score, excerpt, start = _best_excerpt(text, terms)
                if score <= hits.get(url, (0, {}))[0]:
                    continue
                hit = {"url": url, "excerpt": excerpt}
                hit.update({key: str(row[key]) for key in row.keys()[2:] if row[key] is not None})
                if start:
                    hit["clipped_start"] = "yes"
                if start + len(excerpt) < len(text):
                    hit["clipped_end"] = "yes"
                hits[url] = score, hit
        ranked = sorted(hits.values(), key=lambda hit: hit[0], reverse=True)
        return [hit for _, hit in ranked[:3]]
