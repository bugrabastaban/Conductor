"""Select the LLM adapter on a live cache miss."""

from conductor.config.settings import Settings
from conductor.llm.base import LLMProvider
from conductor.llm.gemini import GeminiProvider
from conductor.llm.groq import GroqProvider
from conductor.llm.live import LiveCalls


def make_llm_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "gemini":
        if settings.gemini_api_key is None:
            raise ValueError("Set GEMINI_API_KEY for live Gemini calls")
        return GeminiProvider(settings.gemini_api_key.get_secret_value())

    if settings.groq_api_key is None:
        raise ValueError("Set GROQ_API_KEY for live Groq calls")
    return GroqProvider(settings.groq_api_key.get_secret_value())


def make_live_calls(settings: Settings) -> LiveCalls:
    return LiveCalls(settings.cache_dir, settings.provider_rpm, mode=settings.eval_mode)
