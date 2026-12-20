"""Local gap suggestions are never an authority for sending a question online."""
from __future__ import annotations

from collections import Counter

from pydantic import BaseModel
from sqlalchemy import select, text

from nova.memory import concepts
from nova.memory.models import MemoryDBModel, MemoryStatus, MemoryType
from nova.memory.recall import DATABASE, recall, recall_terms, research_reader
from nova.scraping.sanitizer import WebSecuritySanitizer


class Gap(BaseModel):
    question: str
    count: int


def vetted_questions(values: tuple[str, ...]) -> tuple[str, ...]:
    """Validate explicit public search goals without adding any inferred words."""
    if len(values) > 20:
        raise ValueError("Too many approved questions")
    selected: dict[str, str] = {}
    for question in values:
        if not 3 <= len(question) <= 350 or not question.isprintable():
            raise ValueError("Invalid public question")
        question = " ".join(question.split())
        audit = WebSecuritySanitizer().sanitize(question)
        terms = recall_terms(concepts.normalize(question))
        if (not audit.is_safe or audit.injection_detected or audit.sanitized_text != question
                or not 1 <= len(terms) <= 8):
            raise ValueError("Unsupported public question")
        selected.setdefault(question.casefold(), question)
    return tuple(selected.values())


async def gaps() -> list[Gap]:
    """Inspect recent explicitly marked local questions. Ignore all assistant content."""
    if not DATABASE.is_file():
        return []
    async with research_reader(None, DATABASE) as session:
        if not await session.scalar(text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='memories'")):
            return []
        rows = await session.scalars(select(MemoryDBModel.content).where(
            MemoryDBModel.source_type == "recall_miss",
            MemoryDBModel.type == MemoryType.EPISODIC.value,
            MemoryDBModel.status == MemoryStatus.ACTIVE.value,
            MemoryDBModel.is_simulation.is_(False),
        ).order_by(MemoryDBModel.created_at.desc()).limit(200))
        counts: Counter[str] = Counter()
        labels: dict[str, str] = {}
        for entry in rows:
            first, separator, _ = entry.partition("\nNova: ")
            if not separator or not first.startswith("User: ") or not first.rstrip().endswith("?"):
                continue
            try:
                question, = vetted_questions((first[6:],))
            except ValueError:
                continue
            key = question.casefold()
            counts[key] += 1
            labels.setdefault(key, question)
    suggestions = []
    for key, count in counts.most_common(20):
        if (await recall(labels[key])).status == "empty":
            suggestions.append(Gap(question=labels[key], count=count))
    return suggestions
