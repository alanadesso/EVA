"""Centralized LLM boundary for the whole application.

CLAUDE.md mandates that **every** LLM call (query parsing, ranking assistance, venue
profiling summarisation, translation, ...) routes through this single layer so that
models, prompts, and cost controls stay in one place. No module should ever call an LLM
provider directly.

Implementation follows the ``ai-hub`` skill (a small LangChain ``RunnableLambda`` over
``requests`` POSTing to ``{base_url}/chat/completions``), but reads its configuration from
the typed ``Settings`` (``get_settings()``) rather than ``os.environ`` directly, keeping
config Pydantic-first.
"""

from __future__ import annotations

import requests
from langchain_core.runnables import RunnableLambda

from eva_api.settings import Settings, get_settings

# Conservative defaults for a deterministic summarisation step. Profiling wants
# low-temperature, factual output, not creative generation.
_DEFAULT_TEMPERATURE = 0.2
_DEFAULT_MAX_TOKENS = 1024
_DEFAULT_TIMEOUT_SECONDS = 60


class AIHubConfigError(RuntimeError):
    """Raised when the AI Hub is called without a configured API key."""


def _build_runnable(settings: Settings) -> RunnableLambda[str, str]:
    """Build a LangChain runnable that sends a single user prompt to the AI Hub."""

    if not settings.aihub_api_key:
        raise AIHubConfigError(
            "aihub_api_key is not set; configure AIHUB_API_KEY before making LLM calls. "
            "All LLM calls must route through the ai-hub layer (see CLAUDE.md)."
        )

    base_url = settings.aihub_base_url.rstrip("/")
    api_key = settings.aihub_api_key
    model = settings.aihub_model

    def _invoke(prompt: str) -> str:
        response = requests.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": _DEFAULT_TEMPERATURE,
                "max_tokens": _DEFAULT_MAX_TOKENS,
            },
            timeout=_DEFAULT_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]

    return RunnableLambda(_invoke)


def chat(prompt: str, settings: Settings | None = None) -> str:
    """Send a single prompt to the AI Hub and return the assistant's text.

    Synchronous, ``requests``-based. Raises :class:`AIHubConfigError` if no API key is
    configured. ``settings`` is injectable for testing; defaults to ``get_settings()``.
    """

    settings = settings or get_settings()
    runnable = _build_runnable(settings)
    return runnable.invoke(prompt)
