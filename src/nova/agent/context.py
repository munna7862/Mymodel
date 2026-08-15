"""Context Builder for assembling prompts from identity, history, and user input."""

from typing import Any, Dict, List, Optional
from nova.agent.schemas import ChatMessage
from nova.identity.manager import IdentityManager
from nova.model.schemas import GenerationRequest


class ContextBuilder:
    """Constructs deterministic model generation prompts with strict identity separation."""

    def __init__(
        self,
        identity_manager: IdentityManager,
        default_max_tokens: int = 2048,
        default_temperature: float = 0.7,
    ) -> None:
        self._identity_manager = identity_manager
        self.default_max_tokens = default_max_tokens
        self.default_temperature = default_temperature

    @property
    def identity(self) -> IdentityManager:
        return self._identity_manager

    def format_chatml_prompt(
        self,
        user_input: str,
        history: Optional[List[ChatMessage]] = None,
    ) -> str:
        """Format messages into ChatML standard format (<|im_start|>role\ncontent<|im_end|>)."""
        system_prompt = self._identity_manager.render_system_prompt()
        prompt_parts: List[str] = [
            f"<|im_start|>system\n{system_prompt}<|im_end|>"
        ]

        if history:
            for msg in history:
                prompt_parts.append(f"<|im_start|>{msg.role}\n{msg.content}<|im_end|>")

        prompt_parts.append(f"<|im_start|>user\n{user_input}<|im_end|>\n<|im_start|>assistant\n")
        return "\n".join(prompt_parts)

    def build_generation_request(
        self,
        user_input: str,
        history: Optional[List[ChatMessage]] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        top_p: Optional[float] = None,
        model_name: Optional[str] = None,
        extra_options: Optional[Dict[str, Any]] = None,
    ) -> GenerationRequest:
        """Assemble a fully-formed GenerationRequest for the ModelProvider layer."""
        prompt = self.format_chatml_prompt(user_input, history)
        system_prompt = self._identity_manager.render_system_prompt()

        return GenerationRequest(
            prompt=prompt,
            system=system_prompt,
            model_name=model_name,
            max_tokens=max_tokens or self.default_max_tokens,
            temperature=temperature if temperature is not None else self.default_temperature,
            top_p=top_p if top_p is not None else 0.9,
            stop_sequences=["<|im_end|>", "<|im_start|>"],
            extra_options=extra_options or {},
        )
