"""Environment-based configuration. No secrets or model names are hardcoded."""
import os
from dotenv import load_dotenv

load_dotenv()


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


class Settings:
    @property
    def gemini_api_key(self): return os.getenv("GEMINI_API_KEY", "").strip()
    @property
    def gemini_model(self): return os.getenv("GEMINI_MODEL", "").strip()
    @property
    def tavily_api_key(self): return os.getenv("TAVILY_API_KEY", "").strip()
    @property
    def database_url(self): return os.getenv("DATABASE_URL", "sqlite:///./leadscout.db")
    @property
    def max_iterations(self): return _int("MAX_AGENT_ITERATIONS", 120)
    @property
    def http_timeout(self): return _int("HTTP_TIMEOUT_SECONDS", 12)
    @property
    def max_page_bytes(self): return _int("MAX_PAGE_BYTES", 1_500_000)
    @property
    def rate_limit(self): return _int("RATE_LIMIT_PER_MINUTE", 30)
    @property
    def cors_origins(self):
        return [o.strip() for o in os.getenv("CORS_ORIGINS", "http://127.0.0.1:8000").split(",") if o.strip()]

    def missing_config(self) -> list[str]:
        out = []
        if not self.gemini_api_key: out.append("GEMINI_API_KEY")
        if not self.gemini_model: out.append("GEMINI_MODEL")
        if not self.tavily_api_key: out.append("TAVILY_API_KEY")
        return out


settings = Settings()
