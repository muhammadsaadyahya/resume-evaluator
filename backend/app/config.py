import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


class Settings:
    @property
    def groq_api_key(self) -> str:
        key = os.getenv("GROQ_API_KEY", "").replace("your_groq_api_key_here", "").strip()
        if not key:  # pick up a key pasted into .env while the server is running
            load_dotenv(ROOT / ".env", override=True)
            key = os.getenv("GROQ_API_KEY", "").replace("your_groq_api_key_here", "").strip()
        return key

    # openai/gpt-oss-120b: strong reasoning model; llama-3.3-70b-versatile is a faster alternative.
    model: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
    # Polite-client settings: one resume at a time, and a pause between every Groq call.
    max_concurrency: int = max(1, int(os.getenv("MAX_CONCURRENCY", "1")))
    request_delay_seconds: float = max(0.0, float(os.getenv("REQUEST_DELAY_SECONDS", "3")))
    max_file_mb: float = float(os.getenv("MAX_FILE_MB", "5"))
    max_resume_chars: int = int(os.getenv("MAX_RESUME_CHARS", "40000"))
    frontend_dir: Path = ROOT / "frontend"


settings = Settings()
