from contextlib import asynccontextmanager
import logging
import os
from typing import Any, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .auth import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    create_session_token,
    require_auth,
    verify_password,
    verify_session_token,
)
from .briefing_service import BriefingService
from .calendar_ics import NAVER_CALDAV_DEFAULT_URL, test_naver_caldav
from .config import config
from .scheduler import BriefingScheduler
from .store import BriefingStore
from .telegram_bot import TelegramPollingBot, detect_recent_chat_ids
from .weather import geocode_city

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

store = BriefingStore(config.db_path, timezone_name=config.timezone_name)
service = BriefingService(store, timezone_name=config.timezone_name)
scheduler = BriefingScheduler(service, timezone_name=config.timezone_name)
telegram_bot = TelegramPollingBot(
    get_settings=store.get_settings,
    on_command=service.handle_telegram_command,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    current_settings = store.get_settings()
    scheduler.start(current_settings)
    telegram_bot.start()
    logger.info("Synology Morning Briefing Bot started.")
    yield
    await telegram_bot.stop()
    scheduler.shutdown()


app = FastAPI(title="Synology NAS Morning Briefing Bot", lifespan=lifespan)


# ---------------------- Auth ----------------------


class LoginRequest(BaseModel):
    password: str


@app.get("/api/auth/me")
def auth_me(request: Request):
    if not config.app_password:
        return {"auth_enabled": False, "authenticated": True}
    token = request.cookies.get(SESSION_COOKIE_NAME, "")
    return {
        "auth_enabled": True,
        "authenticated": bool(token and verify_session_token(token)),
    }


@app.post("/api/auth/login")
def auth_login(req: LoginRequest, response: Response):
    if not verify_password(req.password):
        raise HTTPException(status_code=401, detail="비밀번호가 올바르지 않습니다.")
    token = create_session_token()
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
    )
    return {"ok": True}


# ---------------------- Status & Settings ----------------------


@app.get("/api/status", dependencies=[Depends(require_auth)])
def get_status():
    cfg = store.get_settings()
    history = store.list_history(limit=1)
    return {
        **scheduler.get_next_runs(),
        "telegram_configured": bool(
            str(cfg.get("telegram_bot_token") or "").strip()
            and str(cfg.get("telegram_chat_id") or "").strip()
        ),
        "telegram_polling_active": telegram_bot.polling_active,
        "telegram_last_error": telegram_bot.last_error,
        "ai_configured": bool(
            cfg.get("use_ai_summary") and str(cfg.get("gemini_api_key") or "").strip()
        ),
        "location_name": cfg.get("location_name"),
        "latest_briefing": history[0] if history else None,
    }


class CalendarItem(BaseModel):
    name: str
    url: str


class SettingsPayload(BaseModel):
    location_name: str = "서울"
    latitude: float = 37.5665
    longitude: float = 126.9780
    schedule_enabled: bool = True
    schedule_time: str = "07:00"
    schedule_days: list[str] = Field(
        default_factory=lambda: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    )
    umbrella_enabled: bool = True
    umbrella_time: str = "21:00"
    umbrella_threshold: int = Field(default=50, ge=10, le=100)
    news_keywords: list[str] = Field(default_factory=lambda: ["AI", "IT", "경제"])
    news_per_keyword: int = Field(default=3, ge=1, le=10)
    calendars: list[CalendarItem] = Field(default_factory=list)
    naver_caldav_enabled: bool = False
    naver_caldav_url: str = NAVER_CALDAV_DEFAULT_URL
    naver_caldav_username: str = ""
    naver_caldav_password: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    use_ai_summary: bool = True
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"


@app.get("/api/settings", dependencies=[Depends(require_auth)])
def get_settings():
    return store.get_settings()


@app.put("/api/settings", dependencies=[Depends(require_auth)])
def update_settings(payload: SettingsPayload):
    saved = store.save_settings(payload.model_dump())
    scheduler.sync_jobs(saved)
    return {"ok": True, "settings": saved, **scheduler.get_next_runs()}


# ---------------------- Helpers & Actions ----------------------


@app.get("/api/geocode", dependencies=[Depends(require_auth)])
async def search_city(q: str = Query(min_length=1)):
    try:
        items = await geocode_city(q)
        return {"items": items}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"지역 검색 실패: {exc}") from exc


class DetectChatIdRequest(BaseModel):
    bot_token: Optional[str] = None


@app.post("/api/telegram/detect-chat-id", dependencies=[Depends(require_auth)])
async def detect_chat_id(req: DetectChatIdRequest):
    saved_token = str(store.get_settings().get("telegram_bot_token") or "").strip()
    token = (req.bot_token or "").strip() or saved_token
    if token and token == saved_token and telegram_bot.recent_chats:
        return {"items": list(telegram_bot.recent_chats.values())}
    try:
        chats = await detect_recent_chat_ids(token)
        return {"items": chats}
    except Exception as exc:
        if telegram_bot.recent_chats:
            return {"items": list(telegram_bot.recent_chats.values())}
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class TestNaverCalendarRequest(BaseModel):
    url: str = NAVER_CALDAV_DEFAULT_URL
    username: str
    password: str


@app.post("/api/calendar/test-naver", dependencies=[Depends(require_auth)])
async def api_test_naver_calendar(req: TestNaverCalendarRequest):
    try:
        cal_names = await test_naver_caldav(req.url, req.username, req.password)
        return {"ok": True, "calendars": cal_names}
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"네이버 캘린더 연결 실패: {exc} (2단계 인증 사용 시 반드시 '애플리케이션 비밀번호'를 입력해 주세요.)",
        ) from exc


@app.post("/api/briefing/preview", dependencies=[Depends(require_auth)])
async def preview_briefing():
    try:
        html_text, used_ai = await service.generate_morning_briefing()
        return {"ok": True, "used_ai": used_ai, "content_html": html_text}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"미리보기 생성 실패: {exc}") from exc


@app.post("/api/briefing/send-now", dependencies=[Depends(require_auth)])
async def send_briefing_now():
    try:
        return await service.run_and_send_morning_briefing(trigger_source="manual")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/umbrella/check-now", dependencies=[Depends(require_auth)])
async def check_umbrella_now(force: bool = Query(default=True)):
    try:
        return await service.check_and_send_umbrella_alert(
            trigger_source="manual", force_send=force
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/history", dependencies=[Depends(require_auth)])
def get_history(limit: int = Query(default=30, ge=1, le=100)):
    return {"items": store.list_history(limit=limit)}


@app.get("/api/health")
def health():
    return {"ok": True}


if os.path.isdir(config.static_dir):
    assets_dir = os.path.join(config.static_dir, "assets")
    if os.path.isdir(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        candidate = os.path.join(config.static_dir, full_path)
        if full_path and os.path.isfile(candidate):
            return FileResponse(candidate)
        return FileResponse(os.path.join(config.static_dir, "index.html"))
