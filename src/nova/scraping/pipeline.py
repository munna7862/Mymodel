"""End-to-End Web Ingestion, Cleansing, Security Sanitization & SQLite Indexing Pipeline."""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
import aiosqlite

from nova.memory.vector_store import VectorStore, VectorEntry
from nova.scraping.cleanser import ContentCleanser
from nova.scraping.crawler import ArxivFetcher, URLDocumentFetcher
from nova.scraping.chunker import SemanticTextChunker
from nova.scraping.sanitizer import WebSecuritySanitizer
from nova.scraping.schemas import (
    CrawlerConfig,
    DocumentChunk,
    IngestionResult,
    IngestionStatus,
    ScrapedDocument,
)

logger = logging.getLogger("nova.scraping.pipeline")


class WebIngestionPipeline:
    """Orchestrates web fetching, content cleansing, security sanitization, and SQLite storage."""

    def __init__(
        self,
        db_path: str = "data/memory/nova_memory.db",
        crawler_config: Optional[CrawlerConfig] = None,
        fetcher: Optional[URLDocumentFetcher] = None,
        cleanser: Optional[ContentCleanser] = None,
        sanitizer: Optional[WebSecuritySanitizer] = None,
        chunker: Optional[SemanticTextChunker] = None,
        vector_store: Optional[VectorStore] = None,
    ):
        self.db_path = db_path
        self.fetcher = fetcher or URLDocumentFetcher(config=crawler_config)
        self.arxiv_fetcher = ArxivFetcher(fetcher=self.fetcher)
        self.cleanser = cleanser or ContentCleanser()
        self.sanitizer = sanitizer or WebSecuritySanitizer()
        self.chunker = chunker or SemanticTextChunker()
        self.vector_store = vector_store
        self._initialized = False

    def init_sync_schema(self) -> None:
        """Synchronously initialize SQLite tables for scraped documents and chunks."""
        # Support in-memory sqlite paths
        if self.db_path != ":memory:" and not self.db_path.startswith("file:"):
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        conn = sqlite3.connect(self.db_path)
        try:
            with conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS scraped_documents (
                        url TEXT PRIMARY KEY,
                        title TEXT,
                        content_hash TEXT,
                        raw_char_count INTEGER,
                        cleaned_char_count INTEGER,
                        status TEXT,
                        source_type TEXT,
                        risk_score REAL,
                        fetched_at TEXT,
                        metadata_json TEXT
                    )
                """)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS document_chunks (
                        chunk_id TEXT PRIMARY KEY,
                        document_url TEXT,
                        chunk_index INTEGER,
                        total_chunks INTEGER,
                        text TEXT,
                        token_count INTEGER,
                        chunk_hash TEXT,
                        created_at TEXT,
                        FOREIGN KEY(document_url) REFERENCES scraped_documents(url) ON DELETE CASCADE
                    )
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS idx_chunks_doc_url ON document_chunks(document_url)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_scraped_hash ON scraped_documents(content_hash)")
        finally:
            conn.close()
        self._initialized = True

    async def initialize(self) -> None:
        """Asynchronously initialize database schema and pragma settings."""
        self.init_sync_schema()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("PRAGMA journal_mode = WAL")
            await db.execute("PRAGMA foreign_keys = ON")
            await db.commit()
        self._initialized = True

    async def ingest_url(
        self,
        url: str,
        force_refresh: bool = False,
    ) -> IngestionResult:
        """Execute complete ingestion pipeline for a target URL."""
        if not self._initialized:
            await self.initialize()

        start_time = time.time()

        try:
            # 1. Fetch
            doc = await self.fetcher.fetch(url)
            return await self._process_and_store_document(doc, force_refresh, start_time)

        except Exception as e:
            duration = time.time() - start_time
            logger.error(f"Ingestion failed for '{url}': {e}")
            return IngestionResult(
                url=url,
                title="",
                status=IngestionStatus.FAILED,
                duration_seconds=round(duration, 3),
                error_message=str(e),
            )

    async def ingest_arxiv(
        self,
        arxiv_id_or_query: str,
        force_refresh: bool = False,
    ) -> IngestionResult:
        """Fetch and ingest an academic paper from arXiv."""
        if not self._initialized:
            await self.initialize()

        start_time = time.time()
        try:
            # Check if input is a direct ID or search query
            clean_input = arxiv_id_or_query.strip()
            if "/" in clean_input or "." in clean_input:
                doc = await self.arxiv_fetcher.fetch_by_id(clean_input)
            else:
                papers = await self.arxiv_fetcher.search_papers(clean_input, max_results=1)
                doc = papers[0] if papers else None

            if not doc:
                return IngestionResult(
                    url=arxiv_id_or_query,
                    title="",
                    status=IngestionStatus.FAILED,
                    duration_seconds=round(time.time() - start_time, 3),
                    error_message=f"No arXiv paper found matching '{arxiv_id_or_query}'",
                )

            return await self._process_and_store_document(doc, force_refresh, start_time)

        except Exception as e:
            duration = time.time() - start_time
            logger.error(f"arXiv ingestion failed for '{arxiv_id_or_query}': {e}")
            return IngestionResult(
                url=arxiv_id_or_query,
                title="",
                status=IngestionStatus.FAILED,
                duration_seconds=round(duration, 3),
                error_message=str(e),
            )

    async def ingest_scraped_document(
        self,
        doc: ScrapedDocument,
        force_refresh: bool = False,
    ) -> IngestionResult:
        """Process and ingest an in-memory ScrapedDocument directly."""
        if not self._initialized:
            await self.initialize()

        start_time = time.time()
        try:
            return await self._process_and_store_document(doc, force_refresh, start_time)
        except Exception as e:
            duration = time.time() - start_time
            logger.error(f"Ingestion failed for document '{doc.url}': {e}")
            return IngestionResult(
                url=doc.url,
                title="",
                status=IngestionStatus.FAILED,
                duration_seconds=round(duration, 3),
                error_message=str(e),
            )

    async def _process_and_store_document(
        self,
        doc: ScrapedDocument,
        force_refresh: bool,
        start_time: float,
    ) -> IngestionResult:
        """Cleanse, sanitize, chunk, and commit document to SQLite and vector store."""
        # 2. Cleansing
        cleaned = self.cleanser.clean_document(doc)

        # Check deduplication
        if not force_refresh:
            existing = await self._get_existing_by_hash(cleaned.content_hash)
            if existing:
                duration = time.time() - start_time
                return IngestionResult(
                    url=doc.url,
                    title=existing.get("title", cleaned.title),
                    status=IngestionStatus.SKIPPED,
                    chunks_count=0,
                    total_tokens=0,
                    content_hash=cleaned.content_hash,
                    duration_seconds=round(duration, 3),
                    error_message="Document already ingested with identical content hash",
                )

        # 3. Security Sanitization
        sec_audit = self.sanitizer.sanitize(cleaned.markdown_content)

        # If adversarial injection detected and unsafe risk
        if not sec_audit.is_safe:
            duration = time.time() - start_time
            await self._record_document(
                url=doc.url,
                title=cleaned.title,
                content_hash=cleaned.content_hash,
                raw_char_count=cleaned.raw_char_count,
                cleaned_char_count=cleaned.cleaned_char_count,
                status=IngestionStatus.QUARANTINED.value,
                source_type=doc.source_type,
                risk_score=sec_audit.risk_score,
                metadata={"warnings": sec_audit.audit_warnings, "detected": sec_audit.detected_patterns},
            )
            return IngestionResult(
                url=doc.url,
                title=cleaned.title,
                status=IngestionStatus.QUARANTINED,
                chunks_count=0,
                total_tokens=0,
                security_audit=sec_audit,
                content_hash=cleaned.content_hash,
                duration_seconds=round(duration, 3),
                error_message=f"Document quarantined due to prompt injection or high security risk: {', '.join(sec_audit.detected_patterns)}",
            )

        # 4. Semantic Chunking
        chunks = self.chunker.chunk_document(
            text=sec_audit.sanitized_text,
            document_url=doc.url,
            metadata={"title": cleaned.title, "source": doc.source_type},
        )
        total_tokens = sum(c.token_count for c in chunks)

        # 5. SQLite Persistence
        await self._record_document(
            url=doc.url,
            title=cleaned.title,
            content_hash=cleaned.content_hash,
            raw_char_count=cleaned.raw_char_count,
            cleaned_char_count=cleaned.cleaned_char_count,
            status=IngestionStatus.COMPLETED.value,
            source_type=doc.source_type,
            risk_score=sec_audit.risk_score,
            metadata=doc.metadata,
        )
        await self._store_chunks(chunks)

        # 6. Vector Store Indexing (if available)
        if self.vector_store:
            try:
                for chunk in chunks:
                    if hasattr(self.vector_store, "add"):
                        self.vector_store.add(
                            memory_id=chunk.chunk_id,
                            content=chunk.text,
                            metadata={
                                "document_url": doc.url,
                                "title": cleaned.title,
                                "chunk_index": chunk.chunk_index,
                                "chunk_hash": chunk.chunk_hash,
                            },
                        )
            except Exception as ve:
                logger.warning(f"Vector store indexing notice for '{doc.url}': {ve}")


        duration = time.time() - start_time
        return IngestionResult(
            url=doc.url,
            title=cleaned.title,
            status=IngestionStatus.COMPLETED,
            chunks_count=len(chunks),
            total_tokens=total_tokens,
            security_audit=sec_audit,
            content_hash=cleaned.content_hash,
            duration_seconds=round(duration, 3),
        )

    async def _get_existing_by_hash(self, content_hash: str) -> Optional[Dict[str, Any]]:
        """Look up document by SHA-256 hash."""
        if not content_hash:
            return None
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM scraped_documents WHERE content_hash = ?",
                (content_hash,),
            ) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row else None

    async def _record_document(
        self,
        url: str,
        title: str,
        content_hash: str,
        raw_char_count: int,
        cleaned_char_count: int,
        status: str,
        source_type: str,
        risk_score: float,
        metadata: Dict[str, Any],
    ) -> None:
        """Insert or replace document record in SQLite."""
        now_iso = datetime.now(timezone.utc).isoformat()
        meta_json = json.dumps(metadata)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT OR REPLACE INTO scraped_documents
                (url, title, content_hash, raw_char_count, cleaned_char_count, status, source_type, risk_score, fetched_at, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (url, title, content_hash, raw_char_count, cleaned_char_count, status, source_type, risk_score, now_iso, meta_json),
            )
            await db.commit()

    async def _store_chunks(self, chunks: List[DocumentChunk]) -> None:
        """Insert document chunks into SQLite."""
        if not chunks:
            return

        now_iso = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            # Delete previous chunks if updating existing document
            doc_url = chunks[0].document_url
            await db.execute("DELETE FROM document_chunks WHERE document_url = ?", (doc_url,))

            chunk_records = [
                (
                    c.chunk_id,
                    c.document_url,
                    c.chunk_index,
                    c.total_chunks,
                    c.text,
                    c.token_count,
                    c.chunk_hash,
                    now_iso,
                )
                for c in chunks
            ]
            await db.executemany(
                """
                INSERT INTO document_chunks
                (chunk_id, document_url, chunk_index, total_chunks, text, token_count, chunk_hash, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                chunk_records,
            )
            await db.commit()

    async def get_document(self, url: str) -> Optional[Dict[str, Any]]:
        """Retrieve document metadata by URL."""
        if not self._initialized:
            await self.initialize()
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM scraped_documents WHERE url = ?", (url,)) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row else None

    async def list_documents(self, limit: int = 50) -> List[Dict[str, Any]]:
        """List ingested web documents."""
        if not self._initialized:
            await self.initialize()
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM scraped_documents ORDER BY fetched_at DESC LIMIT ?", (limit,)
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(r) for r in rows]

    async def get_chunks_for_document(self, url: str) -> List[Dict[str, Any]]:
        """Retrieve all semantic chunks for a given document URL."""
        if not self._initialized:
            await self.initialize()
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM document_chunks WHERE document_url = ? ORDER BY chunk_index ASC", (url,)
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(r) for r in rows]

    async def get_all_chunks(self, limit: int = 500) -> List[DocumentChunk]:
        """Retrieve all semantic chunks across all ingested documents."""
        if not self._initialized:
            await self.initialize()
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM document_chunks ORDER BY created_at DESC LIMIT ?", (limit,)
            ) as cursor:
                rows = await cursor.fetchall()
                chunks: List[DocumentChunk] = []
                for r in rows:
                    chunks.append(
                        DocumentChunk(
                            chunk_id=r["chunk_id"],
                            document_url=r["document_url"],
                            chunk_index=r["chunk_index"],
                            total_chunks=r["total_chunks"],
                            text=r["text"],
                            token_count=r["token_count"],
                            char_start=0,
                            char_end=len(r["text"]),
                            chunk_hash=r["chunk_hash"],
                        )
                    )
                return chunks
