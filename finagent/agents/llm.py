"""LLM provider abstraction for FinAgent agents.

Isolates model communication behind a provider-agnostic interface so agents
can switch between cloud APIs, local models, or deterministic test mocks
without modifying financial or orchestration logic.
"""

from abc import ABC, abstractmethod
import json
import logging
from typing import Any, Optional, Type, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from finagent.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """Base exception for LLM provider errors."""


class LLMServiceUnavailableError(LLMError):
    """Raised when the LLM provider is unconfigured, unreachable, or times out."""


class LLMResponseValidationError(LLMError):
    """Raised when the LLM returns malformed JSON or violates the output schema."""


class LLMProvider(ABC):
    """Abstract base class for all LLM providers."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Identifier of the LLM provider (e.g., 'openai', 'mock')."""

    @abstractmethod
    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
    ) -> T:
        """Generate a response validated against the given Pydantic `response_model`.

        Args:
            system_prompt: Instructions defining the agent's role and constraints.
            user_prompt: Structured context (verified metrics and retrieved evidence).
            response_model: Pydantic model class that the response must conform to.

        Returns:
            Validated instance of `response_model`.

        Raises:
            LLMServiceUnavailableError: If the model service cannot be reached.
            LLMResponseValidationError: If the output cannot be parsed or validated.
        """


class UnconfiguredLLMProvider(LLMProvider):
    """Default placeholder provider when no external LLM API is configured."""

    @property
    def provider_name(self) -> str:
        return "unconfigured"

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
    ) -> T:
        raise LLMServiceUnavailableError(
            "No live LLM provider is configured. Set LLM_PROVIDER and credentials in .env "
            "or inject a mock/custom LLMProvider instance."
        )


class CallableMockLLMProvider(LLMProvider):
    """Test-friendly LLM provider backed by a static payload or custom function.

    Used in offline unit tests to verify schema validation, citation filtering,
    and error-handling behavior without live network or API key dependencies.
    """

    def __init__(
        self,
        response_payload: Optional[dict[str, Any] | str] = None,
        raise_error: Optional[Exception] = None,
        name: str = "mock_llm",
    ) -> None:
        self._payload = response_payload
        self._raise_error = raise_error
        self._name = name

    @property
    def provider_name(self) -> str:
        return self._name

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
    ) -> T:
        if self._raise_error is not None:
            raise self._raise_error

        if self._payload is None:
            raise LLMServiceUnavailableError("MockLLMProvider has no configured payload.")

        try:
            if isinstance(self._payload, str):
                parsed = json.loads(self._payload)
            else:
                parsed = self._payload
            return response_model.model_validate(parsed)
        except (json.JSONDecodeError, ValidationError, TypeError) as exc:
            raise LLMResponseValidationError(
                f"LLM response failed schema validation for {response_model.__name__}: {exc}"
            ) from exc


class OpenAICompatibleLLMProvider(LLMProvider):
    """HTTP-based provider for OpenAI-compatible chat completion endpoints."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: float = 30.0,
        settings: Optional[Settings] = None,
    ) -> None:
        cfg = settings or get_settings()
        self.api_key = api_key if api_key is not None else cfg.OPENAI_API_KEY
        self.model = model if model is not None else cfg.OPENAI_MODEL
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    @property
    def provider_name(self) -> str:
        return f"openai_compatible:{self.model}"

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
    ) -> T:
        if not self.api_key:
            raise LLMServiceUnavailableError(
                "OPENAI_API_KEY is not configured for OpenAICompatibleLLMProvider."
            )

        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        schema_hint = (
            f"\nYou must respond ONLY with a raw JSON object conforming exactly to this JSON schema:\n"
            f"{json.dumps(response_model.model_json_schema())}"
        )
        effective_system_prompt = f"{system_prompt}\n{schema_hint}"
        payload = {
            "model": self.model,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": effective_system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.0,
        }

        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(url, headers=headers, json=payload)
                response.raise_for_status()
                body = response.json()
        except httpx.HTTPError as exc:
            raise LLMServiceUnavailableError(
                f"HTTP request to LLM provider failed: {exc}"
            ) from exc
        except ValueError as exc:
            raise LLMResponseValidationError(
                f"Non-JSON HTTP body returned by LLM provider: {exc}"
            ) from exc

        try:
            content = body["choices"][0]["message"]["content"]
            clean_content = content.strip()
            if clean_content.startswith("```json"):
                clean_content = clean_content[7:]
            if clean_content.startswith("```"):
                clean_content = clean_content[3:]
            if clean_content.endswith("```"):
                clean_content = clean_content[:-3]
            clean_content = clean_content.strip()

            parsed = json.loads(clean_content)
            if isinstance(parsed, dict):
                try:
                    return response_model.model_validate(parsed)
                except ValidationError:
                    if len(parsed) == 1 and isinstance(next(iter(parsed.values())), dict):
                        return response_model.model_validate(next(iter(parsed.values())))
                    raise
            return response_model.model_validate(parsed)
        except (KeyError, IndexError, json.JSONDecodeError, ValidationError, TypeError) as exc:
            raise LLMResponseValidationError(
                f"Failed to parse structured {response_model.__name__} from LLM output: {exc}"
            ) from exc


class GeminiLLMProvider(OpenAICompatibleLLMProvider):
    """Google Gemini LLM provider using the OpenAI-compatible v1beta API endpoint."""

    DEFAULT_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta/openai"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout_seconds: float = 30.0,
        settings: Optional[Settings] = None,
    ) -> None:
        cfg = settings or get_settings()
        resolved_key = (
            api_key
            if api_key is not None
            else (
                getattr(cfg, "GEMINI_API_KEY", "").strip()
                or getattr(cfg, "GOOGLE_API_KEY", "").strip()
                or cfg.OPENAI_API_KEY.strip()
            )
        )
        resolved_model = (
            model
            if model is not None
            else getattr(cfg, "GEMINI_MODEL", "gemini-1.5-flash")
        )
        resolved_base_url = (
            base_url
            if base_url is not None
            else (getattr(cfg, "LLM_BASE_URL", "").strip() or self.DEFAULT_BASE_URL)
        )
        super().__init__(
            api_key=resolved_key,
            model=resolved_model,
            base_url=resolved_base_url,
            timeout_seconds=timeout_seconds,
            settings=cfg,
        )

    @property
    def provider_name(self) -> str:
        return f"gemini:{self.model}"


_DEFAULT_BASE_URLS: dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "openai_compatible": "https://api.openai.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "ollama": "http://localhost:11434/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
}


def create_llm_provider(settings: Optional[Settings] = None) -> LLMProvider:
    """Instantiate an `LLMProvider` from application settings (`Settings`).

    Falls back to `UnconfiguredLLMProvider` when `LLM_PROVIDER` is `'mock'` /
    `'unconfigured'` or when a cloud provider has no real API key configured.
    """
    cfg = settings or get_settings()
    mode = cfg.LLM_PROVIDER.strip().lower()

    if mode in {"", "mock", "unconfigured"}:
        return UnconfiguredLLMProvider()

    if mode in _DEFAULT_BASE_URLS:
        base_url = getattr(cfg, "LLM_BASE_URL", "").strip() or _DEFAULT_BASE_URLS[mode]

        if mode == "gemini":
            raw_key = (
                getattr(cfg, "GEMINI_API_KEY", "").strip()
                or getattr(cfg, "GOOGLE_API_KEY", "").strip()
                or cfg.OPENAI_API_KEY.strip()
            )
            model = getattr(cfg, "GEMINI_MODEL", "").strip() or "gemini-2.5-flash"
            is_placeholder = raw_key in {"", "your_gemini_api_key_here", "your_openai_api_key_here"}
            if is_placeholder:
                logger.info(
                    "LLM_PROVIDER='gemini' has no valid API key set; using deterministic fallback."
                )
                return UnconfiguredLLMProvider()
            return GeminiLLMProvider(
                api_key=raw_key,
                model=model,
                base_url=base_url,
                settings=cfg,
            )

        raw_key = cfg.OPENAI_API_KEY.strip()
        is_placeholder = raw_key in {"", "your_openai_api_key_here"}
        if mode != "ollama" and is_placeholder:
            logger.info(
                "LLM_PROVIDER='%s' has no valid API key set; using deterministic fallback.",
                mode,
            )
            return UnconfiguredLLMProvider()

        return OpenAICompatibleLLMProvider(
            api_key="ollama" if (mode == "ollama" and is_placeholder) else raw_key,
            model=cfg.OPENAI_MODEL,
            base_url=base_url,
            settings=cfg,
        )

    raise ValueError(
        f"Unsupported LLM_PROVIDER '{cfg.LLM_PROVIDER}'. "
        "Supported values: mock, unconfigured, openai, groq, ollama, gemini, openai_compatible."
    )
