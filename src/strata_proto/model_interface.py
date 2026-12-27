"""Optional, strictly opt-in external model adapter interface.

HONESTY & SAFETY CONTRACT:
- This prototype runs 100% offline with zero LLM or network calls by default.
- Built-in synthesis uses `DisabledModelAdapter` (deterministic template/rule
  mode) and MUST NOT be misrepresented as a Large Language Model.
- Researchers who wish to attach a local or API-hosted LLM in future work can
  subclass `OptionalModelAdapter` and inject it explicitly into
  `StrataMultiRolePipeline(..., model_adapter=...)`.
- This file intentionally creates no API keys and performs no network I/O.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from .schemas import Citation


@dataclass(frozen=True)
class ModelSynthesisRequest:
    """Bounded, citation-grounded prompt payload passed to an optional LLM."""

    query: str
    jurisdiction: str
    scheme_id: str
    citations: tuple[Citation, ...]
    max_output_tokens: int = 256


@dataclass(frozen=True)
class ModelSynthesisResponse:
    """Output returned by an optional model adapter."""

    provider_name: str
    used_external_model: bool
    text: str | None
    notes: str = ""


class OptionalModelAdapter(ABC):
    """Abstract opt-in interface for connecting a real LLM in future studies."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Human-readable identifier for audit logs."""

    @property
    @abstractmethod
    def is_enabled(self) -> bool:
        """Whether this adapter actually calls an external/local model."""

    @abstractmethod
    def synthesize(self, request: ModelSynthesisRequest) -> ModelSynthesisResponse:
        """Optionally draft a grounded answer from pre-verified citations."""


class DisabledModelAdapter(OptionalModelAdapter):
    """Default offline adapter: performs zero model calls and zero network I/O."""

    @property
    def provider_name(self) -> str:
        return "disabled_deterministic_rule_mode"

    @property
    def is_enabled(self) -> bool:
        return False

    def synthesize(self, request: ModelSynthesisRequest) -> ModelSynthesisResponse:
        return ModelSynthesisResponse(
            provider_name=self.provider_name,
            used_external_model=False,
            text=None,
            notes="Offline deterministic mode: no LLM connected.",
        )


class MockOptionalModelAdapter(OptionalModelAdapter):
    """In-memory test double verifying how the pipeline interacts with an opt-in adapter.

    Strictly for unit testing the adapter boundary — NOT a real LLM.
    """

    def __init__(self, prefix: str = "[MOCK_OPTIONAL_ADAPTER_TEST_ONLY]") -> None:
        self._prefix = prefix
        self.call_count = 0

    @property
    def provider_name(self) -> str:
        return "mock_optional_adapter_unit_test_only"

    @property
    def is_enabled(self) -> bool:
        return True

    def synthesize(self, request: ModelSynthesisRequest) -> ModelSynthesisResponse:
        self.call_count += 1
        cite_tags = ", ".join(f"[{c.versioned_id}]" for c in request.citations)
        snippets = " ".join(c.snippet for c in request.citations)
        return ModelSynthesisResponse(
            provider_name=self.provider_name,
            used_external_model=True,
            text=f"{self._prefix} Grounded summary ({cite_tags}): {snippets}",
            notes="Simulated in-memory test double (no network call).",
        )
