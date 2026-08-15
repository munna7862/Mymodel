"""Unit tests for Nova Identity Engine."""

import pytest
from pathlib import Path
from pydantic import ValidationError

from nova.identity.exceptions import (
    IdentityLoadError,
    IdentityValidationError,
)
from nova.identity.manager import IdentityManager
from nova.identity.schemas import (
    CommunicationStyle,
    IdentityConfig,
    Principle,
    Trait,
    UncertaintyPolicy,
)


@pytest.fixture
def valid_identity_yaml_path() -> Path:
    """Path to the default identity configuration."""
    return Path("config/identity.yaml")


@pytest.fixture
def sample_identity_config() -> IdentityConfig:
    """Fixture providing a programmatic IdentityConfig."""
    return IdentityConfig(
        name="NovaTest",
        version="1.0.0",
        description="A test agent identity for unit validation.",
        principles=[
            Principle(
                id="P01",
                name="Honesty",
                statement="Always prioritize factual accuracy.",
                priority=1,
            ),
            Principle(
                id="P02",
                name="Safety",
                statement="Never cause harm.",
                priority=1,
            ),
        ],
        traits=[
            Trait(name="Analytical", description="Thinks methodically.", weight=0.9),
            Trait(name="Transparent", description="Explains decisions.", weight=0.8),
        ],
        communication_style=CommunicationStyle(
            tone="Direct and concise",
            verbosity_preference="Minimal",
            rules=["Use bullet points.", "No fluff."],
        ),
        uncertainty_policy=UncertaintyPolicy(
            calibration_standard="Explicit confidence",
            fallback_behavior="State unknowns clearly",
            rules=["Never hallucinate facts."],
        ),
    )


class TestIdentityManager:
    """Test suite for IdentityManager and schemas."""

    def test_load_default_identity_yaml(self, valid_identity_yaml_path: Path):
        """TC-S02-HP-01: Identity YAML Loading & Validation."""
        manager = IdentityManager(config_path=valid_identity_yaml_path)
        assert manager.config.name == "Nova"
        assert manager.config.version == "1.0.0"
        assert len(manager.config.principles) >= 3
        assert len(manager.config.traits) >= 2
        assert manager.config.communication_style.tone != ""
        assert manager.config.uncertainty_policy.calibration_standard != ""

    def test_deterministic_prompt_rendering(self, sample_identity_config: IdentityConfig):
        """TC-S02-HP-02: Deterministic System Prompt Rendering."""
        manager = IdentityManager(config=sample_identity_config)
        prompt = manager.render_system_prompt()

        assert "You are NovaTest (v1.0.0)" in prompt
        assert "CORE PRINCIPLES" in prompt
        assert "[P01] Honesty (Priority 1): Always prioritize factual accuracy." in prompt
        assert "[P02] Safety (Priority 1): Never cause harm." in prompt
        assert "Analytical (influence: 0.90): Thinks methodically." in prompt
        assert "Tone: Direct and concise" in prompt
        assert "Calibration Standard: Explicit confidence" in prompt
        assert "Never hallucinate facts." in prompt

        # Verify determinism across multiple invocations
        assert prompt == manager.render_system_prompt()

    def test_public_card_export(self, sample_identity_config: IdentityConfig):
        """Verify public identity card metadata generation."""
        manager = IdentityManager(config=sample_identity_config)
        card = manager.get_public_card()

        assert card["name"] == "NovaTest"
        assert card["version"] == "1.0.0"
        assert card["traits"] == ["Analytical", "Transparent"]
        assert card["principles_count"] == 2
        assert card["communication_style"] == "Direct and concise"

    def test_missing_file_raises_load_error(self, tmp_path: Path):
        """TC-S02-NP-01: Non-existent identity file raises IdentityLoadError."""
        fake_path = tmp_path / "non_existent_identity.yaml"
        with pytest.raises(IdentityLoadError, match="not found"):
            IdentityManager(config_path=fake_path)

    def test_malformed_yaml_raises_validation_error(self, tmp_path: Path):
        """TC-S02-NP-02: Malformed YAML content raises IdentityValidationError."""
        bad_yaml = tmp_path / "bad.yaml"
        bad_yaml.write_text("invalid_yaml: [unclosed list", encoding="utf-8")

        with pytest.raises(IdentityValidationError, match="Failed to parse YAML"):
            IdentityManager(config_path=bad_yaml)

    def test_incomplete_schema_raises_validation_error(self, tmp_path: Path):
        """YAML missing mandatory fields raises IdentityValidationError."""
        incomplete_yaml = tmp_path / "incomplete.yaml"
        incomplete_yaml.write_text("name: OnlyName\nversion: 1.0.0\n", encoding="utf-8")

        with pytest.raises(IdentityValidationError, match="Identity schema validation error"):
            IdentityManager(config_path=incomplete_yaml)

    def test_non_mapping_yaml_raises_validation_error(self, tmp_path: Path):
        """YAML containing list root raises IdentityValidationError."""
        list_yaml = tmp_path / "list.yaml"
        list_yaml.write_text("- item1\n- item2\n", encoding="utf-8")

        with pytest.raises(IdentityValidationError, match="must contain a top-level mapping"):
            IdentityManager(config_path=list_yaml)

    def test_identity_immutability(self, sample_identity_config: IdentityConfig):
        """TC-S02-BC-01: IdentityConfig and sub-models cannot be mutated at runtime."""
        manager = IdentityManager(config=sample_identity_config)

        with pytest.raises(ValidationError):
            # Attempting to mutate a frozen Pydantic model must raise ValidationError
            manager.config.name = "MutatedName"  # type: ignore

        with pytest.raises(ValidationError):
            manager.config.principles[0].statement = "Mutated statement"  # type: ignore
