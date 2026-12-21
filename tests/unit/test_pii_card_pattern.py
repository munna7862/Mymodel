"""Card detection must not fire on UUIDs (chunk and sample ids)."""
import uuid

from nova.training.quality_gate import QualityGate


def test_card_numbers_still_detected_and_scrubbed():
    for text in ["card 4111 1111 1111 1111.", "4111-1111-1111-1111", "pay 4111111111111111 now"]:
        assert [name for name, _ in QualityGate.detect_pii(text)] == ["credit_card"], text
        assert "4111" not in QualityGate.scrub_text(text)


def test_digit_only_uuid_groups_are_not_cards():
    for value in ["12345678-1234-4123-8123-123456789abc", "11111111-1111-1111-1111-111111111111"]:
        assert QualityGate.detect_pii(value) == []
        assert QualityGate.detect_pii(f"https://alpha.org/rings\nSaturn has rings.\n{value}\n") == []
        assert QualityGate.scrub_text(value) == value


def test_random_uuids_never_match():
    assert not any(QualityGate.detect_pii(str(uuid.uuid4())) for _ in range(20000))


def test_dash_adjacent_card_and_uuid():
    uid = "12345678-1234-4123-8123-123456789abc"
    card = "4111-1111-1111-1111"
    text = f"{uid} card-{card}-paid"
    assert QualityGate.detect_pii(text) == [("credit_card", card)]
    assert QualityGate.scrub_text(text) == f"{uid} card-[REDACTED_CREDIT_CARD]-paid"


def test_card_cannot_start_before_a_uuid_and_consume_its_prefix():
    uid = "12345678-1234-4123-8123-123456789abc"
    card = "4111-1111-1111-1111"
    for separator in (" ", "-", "\n"):
        citation = f"2026{separator}{uid}"
        assert QualityGate.detect_pii(citation) == []
        assert QualityGate.scrub_text(citation) == citation
        text = f"{citation}-{card}-{uid}"
        assert QualityGate.detect_pii(text) == [("credit_card", card)]
        assert QualityGate.scrub_text(text) == f"{citation}-[REDACTED_CREDIT_CARD]-{uid}"
