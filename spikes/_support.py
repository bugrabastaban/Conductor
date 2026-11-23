import os

from pydantic import BaseModel, ConfigDict

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
TAVILY_SEARCH_URL = "https://api.tavily.com/search"
SEARCH_QUERY = "Python documentation list comprehensions"
CAPITAL_PROMPT = "Identify Oslo's country and whether Oslo is its capital. Use the given schema."


class CapitalFact(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    city: str
    country: str
    is_capital: bool


def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"Set {name} in .env or the shell environment. See docs/spikes.md.")
    return value
