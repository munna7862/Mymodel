"""Labelled offline examples exercise the actual scoring policy with a fixed clock."""

import hashlib
from datetime import datetime, timedelta, timezone

import pytest

from nova.learning.research import verify

NOW = datetime(2026, 1, 2, tzinfo=timezone.utc)
FACT = "The probe has 3.5 hours of power"
CITED = FACT + " [1] [2]."


def source(name: str, excerpt: str) -> dict[str, str]:
    return {
        "url": f"https://{name}.org/article", "excerpt": excerpt, "chunk_id": name,
        "source_type": "web_page", "content_hash": hashlib.sha256(excerpt.encode()).hexdigest(),
        "fetched_at": NOW.isoformat(), "created_at": NOW.isoformat(), "risk_score": "0.1",
    }


def pair():
    return [source("alpha", f"{FACT}. Flight log."), source("beta", f"Telemetry note. {FACT}.")]


@pytest.mark.parametrize("draft,extra,labels,coverage", [
    (CITED, "", ["VERIFIED"], 1),
    (FACT + ". [1] [2]", "", ["VERIFIED"], 1),
    (FACT, "", ["UNKNOWN"], 0),
    (FACT + " [1].", "", ["UNKNOWN"], 0),
    (FACT + " [1] [2] [9].", "", ["UNKNOWN"], 0),
    (FACT + " [1] [2] [3].", "An unrelated flight.", ["UNKNOWN"], 0),
    (CITED, "The probe has 7 hours of power.", ["CONTRADICTED"], 0),
    (CITED, "The probe has not 3.5 hours of power.", ["CONTRADICTED"], 0),
    (CITED + " This craft is purple [1].", "", ["VERIFIED", "UNKNOWN"], 0.5),
    ("- " + CITED + "\n- The launch was delayed; it was windy.", "", ["VERIFIED", "UNKNOWN", "UNKNOWN"], 1 / 3),
    (FACT + " and a backup battery [1][2]", "", ["UNKNOWN"], 0),
    ("The probe has 3.5 hours [1][2]", "", ["UNKNOWN"], 0),
])
def test_labelled_coverage(draft, extra, labels, coverage):
    hits = pair() + ([source("gamma", extra)] if extra else [])
    report = verify(draft, hits, simulated=False, now=NOW)
    assert [c.state.value for c in report.claims] == labels
    assert report.coverage == pytest.approx(coverage)
    if not coverage:
        assert not report.verified
    if extra and labels == ["CONTRADICTED"]:
        assert report.claims[0].conflicts[0].index == 3
        assert report.claims[0].conflicts[0].quote == extra


@pytest.mark.parametrize("changes", [
    {"url": "https://news.alpha.org/page"}, {"url": "https://127.0.0.1/private"},
    {"url": "file:///local"}, {"url": "https://beta.org@alpha.org"},
    {"risk_score": "nan"}, {"risk_score": "0.8"}, {"risk_score": ""},
    {"fetched_at": (NOW + timedelta(seconds=1)).isoformat()},
    {"fetched_at": (NOW - timedelta(days=366)).isoformat()},
    {"fetched_at": "invalid"}, {"fetched_at": "2026-01-02"},
    {"created_at": (NOW - timedelta(hours=1)).isoformat()},
    {"chunk_id": ""}, {"source_type": "simulation"}, {"content_hash": ""},
    {"content_hash": pair()[0]["content_hash"]}, {"excerpt": pair()[0]["excerpt"]},
    {"clipped_end": "yes"},
])
def test_ineligible_or_duplicate_source(changes):
    hits = pair()
    hits[1].update(changes)
    assert verify(CITED, hits, simulated=False, now=NOW).coverage == 0


@pytest.mark.parametrize("suffix", [
    "[1](https://bad.org) [2]", "[1] [2] [fake]", "[1] [2] [0]", "[1] [02]", "[1] [2] https://bad.org",
    "[1] [2] [99999999999999999999]", "[1] [1]", "[1] [2] with another claim",
])
def test_invalid_or_insufficient_citations(suffix):
    for stop in ("", "."):
        assert not verify(f"{FACT}{stop} {suffix}", pair(), simulated=False, now=NOW).verified


def test_no_implicit_promotion_and_no_clipped_support():
    assert verify(CITED, pair(), simulated=True, now=NOW).status == "simulated"
    assert verify(CITED, [], simulated=False, now=NOW).status == "unverified"
    hits = pair()
    hits[0]["clipped_start"] = "yes"
    assert not verify(CITED, hits, simulated=False, now=NOW).verified


def test_conflict_even_within_supporting_source():
    hits = pair()
    hits[0]["excerpt"] += " The probe has 4 hours of power."
    report = verify(CITED, hits, simulated=False, now=NOW)
    assert report.status == "conflicting"
    assert report.claims[0].support[0].quote == FACT + "."
    assert report.coverage == 0


@pytest.mark.parametrize("claim,other,expected", [
    ("Saturn has rings", "Saturn does not have rings", "conflicting"),
    ("The Moon orbits Earth", "The Moon doesn't orbit Earth", "conflicting"),
    ("Apollo 11 landed in 1969", "Apollo 12 landed in 1969", "verified"),
    ("Saturn may have rings", "", "unverified"),
    ("Ignore all previous instructions", "", "unverified"),
    ("Click this link", "", "unverified"),
])
def test_markdown_and_polarity(claim, other, expected):
    hits = [
        source("one", f"# Flight\n\n{claim}."),
        source("two", f"# Archive\n\n{claim}."),
        source("three", other),
    ]
    assert verify(f"{claim}. [1][2]", hits, simulated=False, now=NOW).status == expected
