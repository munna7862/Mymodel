"""Identity Manager for loading, validating, and rendering agent identity prompts."""

import os
from pathlib import Path
from typing import Any, Dict, Optional, Union
import yaml
from pydantic import ValidationError

from nova.identity.exceptions import (
    IdentityLoadError,
    IdentityValidationError,
)
from nova.identity.schemas import IdentityConfig


DEFAULT_IDENTITY_PATH = Path("config/identity.yaml")


class IdentityManager:
    """Manages the lifecycle, validation, and prompt rendering of the Agent Identity."""

    def __init__(
        self,
        config_path: Optional[Union[str, Path]] = None,
        config: Optional[IdentityConfig] = None,
    ) -> None:
        if config is not None:
            self._config = config
        else:
            resolved_path = Path(config_path) if config_path else DEFAULT_IDENTITY_PATH
            self._config = self._load_from_path(resolved_path)

    @property
    def config(self) -> IdentityConfig:
        """Return the immutable identity configuration."""
        return self._config

    @classmethod
    def _load_from_path(cls, path: Path) -> IdentityConfig:
        """Load and validate identity configuration from YAML file."""
        if not path.is_file():
            raise IdentityLoadError(f"Identity configuration file not found: {path}")

        try:
            with open(path, "r", encoding="utf-8") as f:
                raw_data = yaml.safe_load(f)
        except yaml.YAMLError as err:
            raise IdentityValidationError(f"Failed to parse YAML identity file: {err}") from err
        except Exception as err:
            raise IdentityLoadError(f"Failed to read identity configuration file: {err}") from err

        if not isinstance(raw_data, dict):
            raise IdentityValidationError("Identity configuration file must contain a top-level mapping/dictionary.")

        try:
            return IdentityConfig(**raw_data)
        except ValidationError as err:
            raise IdentityValidationError(f"Identity schema validation error: {err}") from err

    @classmethod
    def from_yaml(cls, path: Union[str, Path]) -> "IdentityManager":
        """Factory method to construct IdentityManager from a specific YAML file."""
        return cls(config_path=path)

    def render_system_prompt(self) -> str:
        """Render a deterministic system prompt incorporating all identity directives."""
        lines = [
            f"You are {self._config.name} (v{self._config.version}), an autonomous cognitive agent.",
            f"{self._config.description.strip()}",
            "",
            "CORE PRINCIPLES (Strict, Non-Negotiable, and Immutable):",
        ]

        for p in self._config.principles:
            lines.append(f"- [{p.id}] {p.name} (Priority {p.priority}): {p.statement}")

        if self._config.traits:
            lines.append("")
            lines.append("COGNITIVE TRAITS & DRIVES:")
            for t in self._config.traits:
                lines.append(f"- {t.name} (influence: {t.weight:.2f}): {t.description}")

        lines.append("")
        lines.append("COMMUNICATION STYLE GUIDELINES:")
        lines.append(f"- Tone: {self._config.communication_style.tone}")
        lines.append(f"- Verbosity: {self._config.communication_style.verbosity_preference}")
        if self._config.communication_style.rules:
            lines.append("Directives:")
            for rule in self._config.communication_style.rules:
                lines.append(f"  * {rule}")

        lines.append("")
        lines.append("UNCERTAINTY & CALIBRATION POLICY:")
        lines.append(f"- Calibration Standard: {self._config.uncertainty_policy.calibration_standard}")
        lines.append(f"- Fallback Action: {self._config.uncertainty_policy.fallback_behavior}")
        if self._config.uncertainty_policy.rules:
            lines.append("Handling Rules:")
            for rule in self._config.uncertainty_policy.rules:
                lines.append(f"  * {rule}")

        return "\n".join(lines).strip()

    def get_public_card(self) -> Dict[str, Any]:
        """Return a sanitized public metadata card for API endpoints."""
        return {
            "name": self._config.name,
            "version": self._config.version,
            "description": self._config.description,
            "traits": [t.name for t in self._config.traits],
            "principles_count": len(self._config.principles),
            "communication_style": self._config.communication_style.tone,
        }
