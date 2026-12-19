"""Plain text for the terminal and literal blocks in mission artifacts."""

import re

from nova.learning.research import ResearchReport


def plain(text: str) -> str:
    return re.sub(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]", "", text)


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
    lines.extend(["", "Local sources (age since ingestion)"])
    for source in report.sources:
        age = f"{source.age_days} days" if source.age_days is not None else "unknown age"
        lines.append(f"[{source.index}] {source.url} | {age} | risk {source.risk if source.risk is not None else 'unknown'}")
        lines.append("  " + (", ".join(source.exclusions) or "eligible") + f" | chunk {source.chunk_id or 'unknown'}")
    if not report.sources:
        lines.append("No matching local sources.")
    return plain("\n".join(lines))
