"""Bounded, offline retrieval from NOVA's ingested documents."""

import re
import sqlite3
from contextlib import closing
from pathlib import Path

from pydantic import BaseModel, Field

from nova.tools.policy import ToolCapability
from nova.tools.registry import BaseTool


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
        terms = set(re.findall(r"[^\W_]{3,}", query.casefold()))
        terms -= {"the", "for", "and", "what", "how", "are", "with", "from"}
        if not terms or not self.database.is_file():
            return []
        uri = self.database.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='document_chunks'"
            ).fetchone():
                return []
            rows = db.execute("""
                SELECT c.document_url, substr(c.text, 1, 800)
                FROM document_chunks c JOIN scraped_documents d ON d.url = c.document_url
                WHERE d.status = 'completed'
                ORDER BY c.created_at DESC LIMIT 500
            """)
            hits: dict[str, tuple[int, str]] = {}
            for url, text in rows:
                score = len(terms.intersection(re.findall(r"[^\W_]+", text.casefold())))
                if score > hits.get(url, (0, ""))[0]:
                    hits[url] = score, text
        ranked = sorted(hits, key=lambda url: hits[url][0], reverse=True)
        return [{"url": url, "excerpt": hits[url][1]} for url in ranked[:3]]
