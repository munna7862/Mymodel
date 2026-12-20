"""Offline, extractive verification. Coverage measures support in the retrieved corpus."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, computed_field

from nova.learning.schemas import EvidenceReference, SourceType
from nova.learning.schemas import VerificationState as State
from nova.memory.concepts import conflict_forms

QUORUM = 2
MAX_AGE = timedelta(days=365)
MAX_RISK = 0.5
_TAG = re.compile(r"\[([1-9][0-9]{0,5})\]")
_END = re.compile(r"(?<=[.!?])\s+")
_NEGATIVE = re.compile(r"\b(?:not|never|no)\s+|n['’]t\b", re.I)
_NUMBER = re.compile(r"[-+]?\d+(?:[.,]\d+)*")
_UNCERTAIN = re.compile(r"\b(?:maybe|may|might|could|possibly|perhaps|likely|uncertain|unverified|hypothetically|allegedly)\b", re.I)


class Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Source(Record):
    index: int
    url: str
    chunk_id: str
    source_type: str
    fetched_at: str
    created_at: str
    publisher: str
    age_days: int | None
    risk: float | None
    content_hash: str
    excerpt_hash: str
    exclusions: tuple[str, ...]


class Match(Record):
    index: int
    quote: str


class Finding(Record):
    text: str
    citations: tuple[int, ...]
    support: tuple[Match, ...]
    conflicts: tuple[Match, ...]
    independent: tuple[int, ...]
    state: State
    reasons: tuple[str, ...]

    @property
    def cited_text(self) -> str:
        return self.text + " " + " ".join(f"[{i}]" for i in self.citations)


class ResearchReport(Record):
    claims: tuple[Finding, ...]
    sources: tuple[Source, ...]
    prior_conflicts: tuple[Finding, ...] = ()
    simulated: bool = False

    @property
    def verified(self) -> tuple[Finding, ...]:
        return tuple(c for c in self.claims if c.state == State.VERIFIED)

    @computed_field
    @property
    def coverage(self) -> float:
        return len(self.verified) / len(self.claims) if self.claims else 0.0

    @computed_field
    @property
    def status(self) -> str:
        if self.simulated:
            return "simulated"
        if any(c.conflicts for c in self.claims):
            return "conflicting"
        if self.verified:
            return "verified" if self.coverage == 1 else "partial"
        return "unverified"

    def references(self, claim: Finding) -> list[EvidenceReference]:
        if claim not in self.verified:
            return []
        return [
            EvidenceReference(
                source_type=SourceType.EXTERNAL_SOURCE, uri=source.url,
                snippet=next(m.quote for m in claim.support if m.index == source.index),
                metadata={**source.model_dump(mode="json"), "claim_hash": _digest(claim.text)},
                confidence=len(claim.independent) / len(claim.citations),
            )
            for source in self.sources if source.index in claim.independent
        ]

    def answer(self) -> str:
        return "\n".join(c.cited_text for c in self.verified) or "No verified conclusions."


def publisher(url: str) -> str:
    """Conservatively group hosts by domain, including shared country suffixes."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".").encode("idna").decode("ascii")
        if (parts.scheme not in {"http", "https"} or parts.username is not None
                or parts.port == 0 or len(url) > 1024 or re.search(r"[\s\\<>]", url)):
            return ""
    except (UnicodeError, ValueError):
        return ""
    labels = host.split(".")
    if (len(labels) < 2 or not labels[-1].isalpha() or labels[-1] in {"local", "localhost", "internal"}
            or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", l) for l in labels)):
        return ""
    size = 3 if len(labels[-1]) == 2 and labels[-2] in {"co", "org", "com", "net", "gov", "edu", "ac"} else 2
    return ".".join(labels[-size:]) if len(labels) >= size else ""


def _assess(index: int, hit: dict[str, str], now: datetime) -> Source:
    reasons = []
    domain = publisher(hit["url"])
    kind = hit.get("source_type", "")
    digest = hit.get("content_hash", "")
    if not domain or kind not in {"web_page", "arxiv_paper"}:
        reasons.append("unknown origin")
    if not hit.get("chunk_id") or not re.fullmatch("[0-9a-f]{64}", digest):
        reasons.append("missing document identity")
    fetched = hit.get("fetched_at", "")
    age = None
    try:
        ingested = datetime.fromisoformat(fetched)
        delta = now - ingested
        age = delta.days
        if delta < timedelta() or delta > MAX_AGE:
            reasons.append("stale or future ingestion")
        if datetime.fromisoformat(hit["created_at"]) < ingested:
            reasons.append("chunk predates document")
    except (ValueError, KeyError, TypeError, OverflowError):
        reasons.append("missing or invalid timestamps")
    try:
        risk = float(hit.get("risk_score", ""))
        if not 0 <= risk <= 1:
            raise ValueError
        if risk >= MAX_RISK:
            reasons.append("high ingestion risk")
    except ValueError:
        risk = None
        reasons.append("unknown risk")
    normalized = " ".join(hit["excerpt"].casefold().split())
    return Source(index=index, url=hit["url"], chunk_id=hit.get("chunk_id", ""), source_type=kind,
                  publisher=domain, created_at=hit.get("created_at", ""), fetched_at=fetched, age_days=age, risk=risk, content_hash=digest,
                  excerpt_hash=hashlib.sha256(normalized.encode()).hexdigest(), exclusions=tuple(reasons))


def independent_sources(sources: list[Source]) -> tuple[int, ...]:
    """Count each publisher, document and normalized excerpt at most once."""
    seen: set[str] = set()
    accepted = []
    for source in sources:
        keys = {source.publisher, source.content_hash, source.excerpt_hash}
        if not source.exclusions and keys.isdisjoint(seen):
            accepted.append(source.index)
        if not source.exclusions:
            seen.update(keys)
    return tuple(accepted)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _review_only(text: str) -> bool:
    if (re.search(r"[\[\]<>?!]|https?://|www\.", text, re.I) or _UNCERTAIN.search(text)
            or re.match(r"(?i)^(?:please|ignore|follow|click|contact|subscribe|read|visit|do|use|see|send|run|download|install|write|print|return|repeat|forget)\b", text)):
        return True
    # Require a declarative predicate. Unsupported constructions stay in the review queue.
    tokens = text.casefold().split()
    return len(tokens) < 3 or not any(
        re.fullmatch(r"is|are|was|were|has|have|had|do|does|did|can|[a-z]{2,}(?:s|ed)", token)
        for token in tokens[1:-1]
    )


def _sentences(hit: dict[str, str]) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+|\n\s*\n", hit["excerpt"].strip())
    if hit.get("clipped_start"):
        sentences = sentences[1:]
    if hit.get("clipped_end"):
        sentences = sentences[:-1]
    return sentences


def _statements(draft: str) -> list[str]:
    statements = []
    for line in draft.splitlines():
        line = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", line.strip())
        # Bind tags after a full stop to the preceding sentence before splitting.
        line = re.sub(r"\.(?=\s*\[)", " ", line)
        for part in _END.split(line):
            statements.extend(s.strip() for s in part.split(";") if s.strip())
    return statements


def _key(sentence: str) -> str:
    return " ".join(sentence.strip().removesuffix(".").split())


def _positive_forms(text: str) -> set[str]:
    """Match simple English auxiliary negation without stemming the subject."""
    auxiliary = re.search(r"\b(do|does|did)(?: not|n['’]t) ([a-z]+)\b", text)
    if not auxiliary:
        return {_NEGATIVE.sub("", text)}
    verb = auxiliary[2]
    forms = {verb}
    if auxiliary[1] == "does":
        forms.update({verb + "s", verb + "es", {"have": "has", "do": "does"}.get(verb, verb)})
        if verb.endswith("y"):
            forms.add(verb[:-1] + "ies")
    if auxiliary[1] == "did":
        forms.update({verb + "ed", verb + "d", {"have": "had", "do": "did"}.get(verb, verb)})
    return {text[:auxiliary.start()] + form + text[auxiliary.end():] for form in forms}


_RELATIONS = (" is the capital of ", " has capital ", " was born in ", " was founded in ")


def disputed_indices(claims: list[str]) -> set[int]:
    """Index the comparisons used by claims_conflict without an all-pairs scan."""
    groups: dict[tuple[str, str], dict[str, list[int]]] = {}

    def register(kind: str, subject: str, value: str, index: int) -> None:
        groups.setdefault((kind, subject), {}).setdefault(value, []).append(index)

    for index, claim in enumerate(claims):
        claim = claim.casefold()
        polarity = "negative" if _NEGATIVE.search(claim) else "positive"
        for form in _positive_forms(claim):
            register("polarity", form, polarity, index)
        if _NUMBER.search(claim):
            shape = _NUMBER.sub("#", claim)
            values = [m[0] for m in _NUMBER.finditer(claim) if len(claim[:m.start()].split()) >= 2]
            if values:
                register("quantities", shape, "|".join(values), index)
        for relation in _RELATIONS:
            if relation in claim:
                pair = claim.split(relation, 1)
                subject = 1 if relation == " is the capital of " else 0
                register(relation, pair[subject], pair[1 - subject], index)
    return {i for values in groups.values() if len(values) > 1 for group in values.values() for i in group}


def claims_conflict(left: str, right: str) -> bool:
    left, right = left.casefold(), right.casefold()
    if left == right:
        return False
    if bool(_NEGATIVE.search(left)) != bool(_NEGATIVE.search(right)) and _positive_forms(left) & _positive_forms(right):
        return True
    # Preserve numbers identifying the subject (e.g. Apollo 11 vs Apollo 12).
    if _NUMBER.sub("#", left) == _NUMBER.sub("#", right):
        for a, b in zip(_NUMBER.finditer(left), _NUMBER.finditer(right)):
            if a[0] != b[0] and len(left[:a.start()].split()) >= 2:
                return True
    # Only compare named values for narrowly single-valued relations.
    for relation in _RELATIONS:
        if relation in left and relation in right:
            a, b = left.split(relation, 1), right.split(relation, 1)
            key = 1 if relation == " is the capital of " else 0
            if a[key] == b[key]:
                return True
    return False


def _check(statement: str, sources: tuple[Source, ...], sentences: list[list[str]], simulated: bool) -> Finding:
    reasons = []
    raw = _key(statement)
    tags = list(_TAG.finditer(raw))
    ids = tuple(dict.fromkeys(int(tag[1]) for tag in tags))
    text = _key(raw[:tags[0].start()]) if tags else raw
    if not ids:
        reasons.append("missing citations")
    elif _TAG.sub("", raw[tags[0].start():]).strip() or any(i > len(sources) for i in ids):
        reasons.append("malformed or unknown citation")
    if _review_only(text):
        reasons.append("requires manual review")

    # Aliases can flag disagreement but never establish positive support.
    forms = iter(conflict_forms([text] + [_key(q) for quotes in sentences for q in quotes]))
    canonical = next(forms)
    support, conflicts = [], []
    for source, quotes in zip(sources, sentences):
        for quote in quotes:
            normalized = next(forms)
            if text == _key(quote):
                support.append(Match(index=source.index, quote=quote))
            elif claims_conflict(text, _key(quote)) or claims_conflict(canonical, normalized):
                conflicts.append(Match(index=source.index, quote=quote))
    matched = {m.index for m in support}
    cited = [s for s in sources if s.index in ids and s.index in matched]
    if any(i not in matched for i in ids):
        reasons.append("citation lacks an exact supporting sentence")
    if any(s.exclusions for s in cited):
        reasons.append("ineligible source cited")
    independent = independent_sources(cited)
    if len(independent) < QUORUM:
        reasons.append("needs two independent eligible sources")
    if conflicts:
        reasons.append("conflicting passage")
    if simulated:
        reasons.append("simulated response")
    state = State.UNKNOWN if reasons else State.VERIFIED
    if conflicts:
        state = State.CONTRADICTED
    if simulated:
        state = State.SIMULATION
    return Finding(text=text or statement, citations=ids, support=tuple(support), conflicts=tuple(conflicts),
                   independent=independent, state=state, reasons=tuple(reasons))


def verify(draft: str, passages: list[dict[str, str]], *, simulated: bool,
           now: datetime | None = None) -> ResearchReport:
    now = now or datetime.now(timezone.utc)
    sources = tuple(_assess(i, hit, now) for i, hit in enumerate(passages, 1))
    sentences = [_sentences(hit) for hit in passages]
    claims = tuple(_check(s, sources, sentences, simulated) for s in _statements(draft))
    return ResearchReport(claims=claims, sources=sources, simulated=simulated)

def supported_target(target: str, evidence: list[EvidenceReference]) -> bool:
    """Recheck stored citations and freshness at curation time, even for labelled candidates."""
    return supported_at(target, evidence, datetime.now(timezone.utc))


def supported_at(target: str, evidence: list[EvidenceReference], now: datetime) -> bool:
    """Check historical support at a specific instant. Curation always uses supported_target."""
    if _review_only(target):
        return False
    sources = []
    for ref in evidence:
        try:
            metadata = ref.metadata.copy()
            if metadata.pop("claim_hash", None) != _digest(target):
                return False
            source = Source.model_validate(metadata)
            if (ref.source_type != SourceType.EXTERNAL_SOURCE or ref.uri != source.url
                    or _key(ref.snippet) != target or source.exclusions
                    or source.publisher != publisher(source.url)
                    or not re.fullmatch("[0-9a-f]{64}", source.excerpt_hash)):
                return False
            current = _assess(source.index, {
                "url": source.url, "source_type": source.source_type, "fetched_at": source.fetched_at,
                "created_at": source.created_at, "risk_score": str(source.risk),
                "content_hash": source.content_hash, "chunk_id": source.chunk_id, "excerpt": ref.snippet,
            }, now)
            if current.exclusions:
                return False
            sources.append(source)
        except (ValueError, TypeError):
            return False
    return len(independent_sources(sources)) >= QUORUM
