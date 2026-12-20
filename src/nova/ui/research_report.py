"""Plain text for the terminal and literal blocks in mission artifacts."""

import re

from nova.learning.research import ResearchReport
from nova.search.live import WebTrace


def plain(text: str) -> str:
    return re.sub(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]", "", text)


def render_web(trace: WebTrace) -> str:
    lines = [f"Web research | {trace.engine}"]
    if trace.note:
        lines.append(trace.note)
    for query in trace.queries:
        lines.append(f"Search ({query.status}) {query.query}")
    for page in trace.pages:
        target = f" -> {page.final_url}" if page.final_url and page.final_url != page.url else ""
        ref = f" [{page.source_id}]" if page.source_id else ""
        lines.append(f"Page ({page.status}){ref} {page.url}{target}")
    for i, check in enumerate(trace.checks, 1):
        lines.append(f"Check {i} | {check.status} | {check.coverage:.1%} verified")
    return plain("\n".join(lines))


def render_evidence(report: ResearchReport) -> str:
    lines = [
        f"Evidence: {report.status} | {len(report.verified)}/{len(report.claims)} claims verified "
        f"({report.coverage:.1%} coverage)",
        report.answer(),
    ]
    for title, claims in (("Claim review", report.claims), ("Before revision", report.prior_conflicts)):
        if not claims:
            continue
        lines.extend(["", title])
        for claim in claims:
            lines.append(f"{claim.state.value} | {claim.cited_text.strip()}")
            lines.append(f"  Independent sources: {len(claim.independent)}")
            if claim.reasons:
                lines.append("  " + ", ".join(claim.reasons))
            for label, matches in (("Support", claim.support), ("Conflict", claim.conflicts)):
                lines.extend(f"  {label} [{m.index}] {m.quote}" for m in matches)
    lines.extend(["", "Sources (age since ingestion)"])
    for source in report.sources:
        age = f"{source.age_days} days" if source.age_days is not None else "unknown age"
        lines.append(f"[{source.index}] {source.url} | {age} | risk {source.risk if source.risk is not None else 'unknown'}")
        lines.append("  " + (", ".join(source.exclusions) or "eligible") + f" | chunk {source.chunk_id or 'unknown'}")
    if not report.sources:
        lines.append("No matching sources.")
    return plain("\n".join(lines))
