"""Settings from environment / .env. Nothing here makes network calls."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

DEFAULT_OLLAMA_URL = "http://localhost:11434/v1"
DEFAULT_OLLAMA_MODEL = "qwen3.5:4b"


def provider():
    return os.environ.get("LLM_PROVIDER", "ollama").strip().lower()


def default_model():
    if provider() == "openai":
        model = os.environ.get("OPENAI_MODEL", "").strip()
        if not model:
            raise SystemExit("LLM_PROVIDER=openai requires OPENAI_MODEL in .env")
        return model
    return os.environ.get("LLM_MODEL", "").strip() or DEFAULT_OLLAMA_MODEL


def make_client():
    """OpenAI SDK client for Ollama (default) or the OpenAI cloud API."""
    from openai import OpenAI

    timeout = float(os.environ.get("LLM_TIMEOUT", "180"))
    if provider() == "openai":
        key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not key:
            raise SystemExit("LLM_PROVIDER=openai requires OPENAI_API_KEY in .env")
        return OpenAI(api_key=key, timeout=timeout, max_retries=2)
    url = os.environ.get("LLM_BASE_URL", "").strip() or DEFAULT_OLLAMA_URL
    # Ollama ignores the key, the SDK only requires a non-empty value.
    return OpenAI(base_url=url, api_key="ollama", timeout=timeout,
                  max_retries=1)


def call_params():
    """Extra arguments for chat.completions.parse, only those that apply.

    reasoning_effort="none" turns thinking off for qwen3.5 / qwen3 in Ollama
    (assignment item 9). For OpenAI it is sent only if set explicitly, since
    not every cloud model accepts it.
    """
    params = {"max_tokens": int(os.environ.get("LLM_MAX_TOKENS", "1000"))}
    effort = os.environ.get("LLM_REASONING_EFFORT")
    if effort is None and provider() == "ollama":
        effort = "none"
    if effort:
        params["reasoning_effort"] = effort
    return params


def price_usd(client, usage):
    """API cost of one call. Local Ollama is $0 (hardware and electricity are
    not counted). For cloud models no price table is kept: None, not a guess."""
    base = str(getattr(client, "base_url", ""))
    if "localhost" in base or "127.0.0.1" in base:
        return 0.0
    return None
