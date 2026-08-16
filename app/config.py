"""Runtime configuration, sourced entirely from environment variables.

Design note: the pipeline runs in two modes.

- LLM_PROVIDER=none  (default, no key required) -> fully deterministic,
  rule-based classification + templated drafting. This is what makes
  `pip install -r requirements.txt && <entry point>` work out of the box
  with zero credentials, satisfying the "runs clean" requirement.
- LLM_PROVIDER=anthropic | openai -> routes classification reasoning and
  narrative generation through the configured model. Falls back to the
  rule-based path automatically if the call errors or times out.
"""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    llm_provider: str = os.getenv("LLM_PROVIDER", "none")  # none | anthropic | openai | gemini
    llm_model: str = os.getenv("LLM_MODEL", "gemini-3.6-flash")
    llm_api_key: str = os.getenv("LLM_API_KEY", "")
    llm_temperature: float = float(os.getenv("LLM_TEMPERATURE", "0.0"))
    llm_seed: int = int(os.getenv("LLM_SEED", "42"))
    llm_timeout_s: float = float(os.getenv("LLM_TIMEOUT_S", "15"))

    data_dir: str = os.getenv("DATA_DIR", "data")
    kb_dir: str = os.getenv("KB_DIR", "knowledge_base")

    prompt_version: str = os.getenv("PROMPT_VERSION", "triage-v1.3 / tam-v1.2")

    cache_backend: str = os.getenv("CACHE_BACKEND", "memory")  # memory | redis | none
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    cache_ttl_s: int = int(os.getenv("CACHE_TTL_S", "3600"))

    retrieval_mode: str = os.getenv("RETRIEVAL_MODE", "tfidf")  # tfidf | hybrid


settings = Settings()
