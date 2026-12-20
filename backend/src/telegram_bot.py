import asyncio
import logging
from typing import Any, Awaitable, Callable, Optional

import httpx

logger = logging.getLogger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"
MAX_CHUNK_LEN = 3900


def parse_chat_ids(raw: str) -> list[str]:
    return [c.strip() for c in str(raw or "").split(",") if c.strip()]


def _split_html_chunks(text: str, max_len: int = MAX_CHUNK_LEN) -> list[str]:
    if len(text) <= max_len:
        return [text]
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for line in text.split("\n"):
        add_len = len(line) + 1
        if current and (current_len + add_len) > max_len:
            chunks.append("\n".join(current))
            current = [line]
            current_len = len(line)
        else:
            current.append(line)
            current_len += add_len
    if current:
        chunks.append("\n".join(current))
    return chunks


async def send_telegram_message(
    bot_token: str,
    chat_id_raw: str,
    html_text: str,
) -> list[str]:
    """Sends HTML message to one or more comma-separated Telegram chat IDs."""
    token = bot_token.strip()
    chat_ids = parse_chat_ids(chat_id_raw)
    if not token:
        raise ValueError("텔레그램 Bot Token이 설정되지 않았습니다.")
    if not chat_ids:
        raise ValueError("텔레그램 Chat ID가 설정되지 않았습니다.")

    chunks = _split_html_chunks(html_text)
    url = f"{TELEGRAM_API_BASE}/bot{token}/sendMessage"
    sent_ids: list[str] = []

    async with httpx.AsyncClient(timeout=20.0) as client:
        for cid in chat_ids:
            for chunk in chunks:
                resp = await client.post(
                    url,
                    json={
                        "chat_id": cid,
                        "text": chunk,
                        "parse_mode": "HTML",
                        "disable_web_page_preview": True,
                    },
                )
                if resp.status_code != 200:
                    raise RuntimeError(
                        f"Telegram API 오류 ({resp.status_code}): {resp.text[:300]}"
                    )
            sent_ids.append(cid)
    return sent_ids


async def detect_recent_chat_ids(bot_token: str) -> list[dict[str, str]]:
    """Reads recent Telegram getUpdates to help the user find their Chat ID automatically."""
    token = bot_token.strip()
    if not token:
        raise ValueError("먼저 텔레그램 Bot Token을 입력해 주세요.")

    url = f"{TELEGRAM_API_BASE}/bot{token}/getUpdates"
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(url, params={"limit": 20})
        resp.raise_for_status()
        data = resp.json()

    if not data.get("ok"):
        raise RuntimeError(f"Telegram 오류: {data}")

    found: dict[str, dict[str, str]] = {}
    for upd in data.get("result") or []:
        msg = upd.get("message") or upd.get("edited_message") or {}
        chat = msg.get("chat") or {}
        cid = chat.get("id")
        if cid is None:
            continue
        cid_str = str(cid)
        label = (
            chat.get("title")
            or " ".join(
                p for p in [chat.get("first_name"), chat.get("last_name")] if p
            )
            or chat.get("username")
            or cid_str
        )
        found[cid_str] = {
            "chat_id": cid_str,
            "label": str(label),
            "type": str(chat.get("type") or "private"),
        }
    return list(found.values())


class TelegramPollingBot:
    """
    Lightweight outbound-only Telegram long-polling bot (no NAS port forwarding required).
    Automatically picks up token/chat_id changes saved in the web UI.
    """

    def __init__(
        self,
        get_settings: Callable[[], dict[str, Any]],
        on_command: Callable[[str, str], Awaitable[str]],
    ) -> None:
        self._get_settings = get_settings
        self._on_command = on_command
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()
        self._offset: int = 0
        self._last_token: str = ""
        self.polling_active: bool = False
        self.last_error: Optional[str] = None
        self.recent_chats: dict[str, dict[str, str]] = {}

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        self.polling_active = False

    async def _run_loop(self) -> None:
        logger.info("Telegram polling loop started.")
        while not self._stop_event.is_set():
            cfg = self._get_settings()
            token = str(cfg.get("telegram_bot_token") or "").strip()
            if not token:
                self.polling_active = False
                await asyncio.sleep(5.0)
                continue

            if token != self._last_token:
                self._offset = 0
                self._last_token = token
                self.last_error = None

            self.polling_active = True
            url = f"{TELEGRAM_API_BASE}/bot{token}/getUpdates"
            try:
                async with httpx.AsyncClient(timeout=35.0) as client:
                    resp = await client.get(
                        url,
                        params={
                            "offset": self._offset,
                            "timeout": 25,
                            "allowed_updates": '["message"]',
                        },
                    )
                    if resp.status_code == 409:
                        # Conflict (e.g. detect-chat-id briefly called getUpdates)
                        await asyncio.sleep(3.0)
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                    self.last_error = None

                for upd in data.get("result") or []:
                    self._offset = max(self._offset, int(upd["update_id"]) + 1)
                    msg = upd.get("message") or {}
                    text = str(msg.get("text") or "").strip()
                    chat = msg.get("chat") or {}
                    chat_id = str(chat.get("id") or "")
                    if chat_id:
                        label = (
                            chat.get("title")
                            or " ".join(
                                p
                                for p in [chat.get("first_name"), chat.get("last_name")]
                                if p
                            )
                            or chat.get("username")
                            or chat_id
                        )
                        self.recent_chats[chat_id] = {
                            "chat_id": chat_id,
                            "label": str(label),
                            "type": str(chat.get("type") or "private"),
                        }
                    if not text or not chat_id:
                        continue
                    await self._handle_message(token, cfg, chat_id, text)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self.last_error = str(exc)
                logger.warning("Telegram polling warning: %s", exc)
                await asyncio.sleep(5.0)

        self.polling_active = False

    async def _handle_message(
        self,
        token: str,
        cfg: dict[str, Any],
        chat_id: str,
        text: str,
    ) -> None:
        allowed = parse_chat_ids(str(cfg.get("telegram_chat_id") or ""))

        # Helpful bootstrap: if Chat ID isn't configured yet, reply with their Chat ID
        if not allowed:
            await send_telegram_message(
                token,
                chat_id,
                f"👋 안녕하세요! 당신의 <b>Chat ID</b>는 <code>{chat_id}</code> 입니다.\n"
                "웹 설정 화면의 <b>Telegram Chat ID</b> 칸에 붙여넣고 저장해 주세요!",
            )
            return

        if chat_id not in allowed:
            logger.info("Ignoring Telegram message from unauthorized chat_id=%s", chat_id)
            return

        cmd = text.split()[0].lower()
        # Strip @botname suffix from slash commands if present
        if "@" in cmd and cmd.startswith("/"):
            cmd = cmd.split("@", 1)[0]

        try:
            reply_html = await self._on_command(cmd, chat_id)
            if reply_html:
                await send_telegram_message(token, chat_id, reply_html)
        except Exception as exc:
            logger.exception("Telegram command error (%s): %s", cmd, exc)
            await send_telegram_message(
                token,
                chat_id,
                f"⚠️ 요청 처리 중 오류가 발생했습니다:\n<code>{str(exc)[:200]}</code>",
            )
