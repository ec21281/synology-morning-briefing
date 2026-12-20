from datetime import datetime
import json
import os
import sqlite3
import threading
from typing import Any
from zoneinfo import ZoneInfo

DEFAULT_SETTINGS: dict[str, Any] = {
    "location_name": "서울",
    "latitude": 37.5665,
    "longitude": 126.9780,
    "schedule_enabled": True,
    "schedule_time": "07:00",
    "schedule_days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
    "umbrella_enabled": True,
    "umbrella_time": "21:00",
    "umbrella_threshold": 50,
    "news_keywords": ["AI", "IT", "경제"],
    "news_per_keyword": 3,
    "calendars": [],
    "naver_caldav_enabled": False,
    "naver_caldav_url": "https://caldav.calendar.naver.com",
    "naver_caldav_username": "",
    "naver_caldav_password": "",
    "telegram_bot_token": "",
    "telegram_chat_id": "",
    "use_ai_summary": True,
    "gemini_api_key": "",
    "gemini_model": "gemini-2.5-flash",
}


class BriefingStore:
    def __init__(self, db_path: str, timezone_name: str = "Asia/Seoul") -> None:
        self.db_path = db_path
        self.tz = ZoneInfo(timezone_name)
        self._lock = threading.RLock()
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS app_settings (
                        key TEXT PRIMARY KEY,
                        value_json TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS briefing_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        kind TEXT NOT NULL,
                        trigger_source TEXT NOT NULL,
                        status TEXT NOT NULL,
                        used_ai INTEGER NOT NULL DEFAULT 0,
                        content_html TEXT NOT NULL,
                        error_message TEXT,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.commit()

    def get_settings(self) -> dict[str, Any]:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT value_json FROM app_settings WHERE key = 'main'"
                ).fetchone()
        merged = dict(DEFAULT_SETTINGS)
        if row:
            try:
                saved = json.loads(row["value_json"])
                if isinstance(saved, dict):
                    merged.update(saved)
            except json.JSONDecodeError:
                pass
        return merged

    def save_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            current = self.get_settings()
            for key in DEFAULT_SETTINGS:
                if key in updates:
                    current[key] = updates[key]
            now_iso = datetime.now(self.tz).isoformat(timespec="seconds")
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO app_settings (key, value_json, updated_at)
                    VALUES ('main', ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = excluded.updated_at
                    """,
                    (json.dumps(current, ensure_ascii=False), now_iso),
                )
                conn.commit()
            return current

    def add_history(
        self,
        kind: str,
        trigger_source: str,
        status: str,
        used_ai: bool,
        content_html: str,
        error_message: str | None = None,
    ) -> int:
        now_iso = datetime.now(self.tz).isoformat(timespec="seconds")
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO briefing_history (
                        kind, trigger_source, status, used_ai,
                        content_html, error_message, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        kind,
                        trigger_source,
                        status,
                        1 if used_ai else 0,
                        content_html,
                        error_message,
                        now_iso,
                    ),
                )
                conn.commit()
                return int(cur.lastrowid)

    def list_history(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT id, kind, trigger_source, status, used_ai,
                           content_html, error_message, created_at
                    FROM briefing_history
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        return [
            {
                "id": r["id"],
                "kind": r["kind"],
                "trigger_source": r["trigger_source"],
                "status": r["status"],
                "used_ai": bool(r["used_ai"]),
                "content_html": r["content_html"],
                "error_message": r["error_message"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]
