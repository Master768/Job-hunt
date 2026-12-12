"""SQLite-backed deterministic cache for structured LLM calls."""

import hashlib
import sqlite3
from pathlib import Path


class LLMCache:
    """Persistent key-value cache for LLM responses."""

    def __init__(self, db_path: str | Path = ".jobpilot_cache/llm_cache.sqlite") -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS llm_cache (
                cache_key TEXT PRIMARY KEY,
                response_json TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        self._conn.commit()

    @staticmethod
    def make_key(model: str, schema_name: str, system_prompt: str, user_prompt: str) -> str:
        payload = f"{model}\n---\n{schema_name}\n---\n{system_prompt}\n---\n{user_prompt}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def get(self, key: str) -> str | None:
        row = self._conn.execute(
            "SELECT response_json FROM llm_cache WHERE cache_key = ?", (key,)
        ).fetchone()
        return row[0] if row else None

    def set(self, key: str, response_json: str) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO llm_cache (cache_key, response_json) VALUES (?, ?)",
            (key, response_json),
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()
