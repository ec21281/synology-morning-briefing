from datetime import datetime, timedelta
import logging
from typing import Any
from zoneinfo import ZoneInfo

from .calendar_ics import fetch_calendar_events
from .news import fetch_keyword_news
from .store import BriefingStore
from .summarizer import (
    build_morning_briefing_html,
    build_umbrella_alert_html,
    format_date_ko,
    format_news_section,
    format_schedule_section,
    format_weather_section,
)
from .telegram_bot import send_telegram_message
from .weather import fetch_weather, is_rain_or_snow_expected

logger = logging.getLogger(__name__)


class BriefingService:
    def __init__(self, store: BriefingStore, timezone_name: str = "Asia/Seoul") -> None:
        self.store = store
        self.timezone_name = timezone_name
        self.tz = ZoneInfo(timezone_name)

    async def generate_morning_briefing(self) -> tuple[str, bool]:
        cfg = self.store.get_settings()
        today = datetime.now(self.tz).date()

        weather = None
        try:
            weather = await fetch_weather(
                location_name=str(cfg["location_name"]),
                latitude=float(cfg["latitude"]),
                longitude=float(cfg["longitude"]),
                timezone_name=self.timezone_name,
            )
        except Exception as exc:
            logger.warning("Weather fetch failed: %s", exc)

        events, cal_errors = await fetch_calendar_events(
            calendars=list(cfg.get("calendars") or []),
            target_date=today,
            timezone_name=self.timezone_name,
        )

        news_by_kw = await fetch_keyword_news(
            keywords=list(cfg.get("news_keywords") or []),
            max_per_keyword=int(cfg.get("news_per_keyword") or 3),
        )

        return await build_morning_briefing_html(
            target_date=today,
            weather=weather,
            events=events,
            cal_errors=cal_errors,
            news_by_kw=news_by_kw,
            use_ai=bool(cfg.get("use_ai_summary", True)),
            gemini_api_key=str(cfg.get("gemini_api_key") or ""),
            gemini_model=str(cfg.get("gemini_model") or "gemini-2.5-flash"),
        )

    async def run_and_send_morning_briefing(
        self, trigger_source: str = "schedule"
    ) -> dict[str, Any]:
        cfg = self.store.get_settings()
        html_text, used_ai = await self.generate_morning_briefing()

        try:
            await send_telegram_message(
                bot_token=str(cfg.get("telegram_bot_token") or ""),
                chat_id_raw=str(cfg.get("telegram_chat_id") or ""),
                html_text=html_text,
            )
            hist_id = self.store.add_history(
                kind="morning",
                trigger_source=trigger_source,
                status="sent",
                used_ai=used_ai,
                content_html=html_text,
            )
            return {
                "ok": True,
                "history_id": hist_id,
                "used_ai": used_ai,
                "content_html": html_text,
            }
        except Exception as exc:
            self.store.add_history(
                kind="morning",
                trigger_source=trigger_source,
                status="failed",
                used_ai=used_ai,
                content_html=html_text,
                error_message=str(exc)[:500],
            )
            raise

    async def check_and_send_umbrella_alert(
        self,
        trigger_source: str = "schedule",
        force_send: bool = False,
    ) -> dict[str, Any]:
        cfg = self.store.get_settings()
        threshold = int(cfg.get("umbrella_threshold") or 50)
        weather = await fetch_weather(
            location_name=str(cfg["location_name"]),
            latitude=float(cfg["latitude"]),
            longitude=float(cfg["longitude"]),
            timezone_name=self.timezone_name,
        )
        tomorrow = weather.tomorrow
        if not tomorrow:
            return {"ok": True, "sent": False, "reason": "내일 예보 데이터가 없습니다."}

        needs_umbrella = is_rain_or_snow_expected(tomorrow, threshold_pct=threshold)
        if not needs_umbrella and not force_send:
            return {
                "ok": True,
                "sent": False,
                "reason": f"내일({tomorrow.date_str}) 강수확률 {tomorrow.precip_prob_max}% ({tomorrow.condition_ko}) — 우산 불필요",
            }

        html_text = build_umbrella_alert_html(weather.location_name, tomorrow)
        if not needs_umbrella and force_send:
            html_text = (
                f"🧪 <i>[테스트 발송 — 실제 강수확률 {tomorrow.precip_prob_max}%로 평소엔 발송되지 않음]</i>\n\n"
                + html_text
            )

        try:
            await send_telegram_message(
                bot_token=str(cfg.get("telegram_bot_token") or ""),
                chat_id_raw=str(cfg.get("telegram_chat_id") or ""),
                html_text=html_text,
            )
            self.store.add_history(
                kind="umbrella",
                trigger_source=trigger_source,
                status="sent",
                used_ai=False,
                content_html=html_text,
            )
            return {"ok": True, "sent": True, "content_html": html_text}
        except Exception as exc:
            self.store.add_history(
                kind="umbrella",
                trigger_source=trigger_source,
                status="failed",
                used_ai=False,
                content_html=html_text,
                error_message=str(exc)[:500],
            )
            raise

    async def handle_telegram_command(self, cmd: str, _chat_id: str) -> str:
        cfg = self.store.get_settings()
        today = datetime.now(self.tz).date()

        if cmd in ("/brief", "브리핑", "/morning"):
            html_text, used_ai = await self.generate_morning_briefing()
            self.store.add_history(
                kind="morning",
                trigger_source="telegram_cmd",
                status="sent",
                used_ai=used_ai,
                content_html=html_text,
            )
            return html_text

        if cmd in ("/weather", "날씨"):
            weather = await fetch_weather(
                location_name=str(cfg["location_name"]),
                latitude=float(cfg["latitude"]),
                longitude=float(cfg["longitude"]),
                timezone_name=self.timezone_name,
            )
            parts = [format_weather_section(weather)]
            if weather.tomorrow:
                tm = weather.tomorrow
                parts.append(
                    f"<b>📆 내일 예보 ({tm.date_str})</b>\n"
                    f"• {tm.emoji} {tm.condition_ko} · 최저 {tm.temp_min:.0f}°C / 최고 {tm.temp_max:.0f}°C · 강수확률 {tm.precip_prob_max}%"
                )
            return "\n\n".join(parts)

        if cmd in ("/schedule", "일정"):
            today_events, errs1 = await fetch_calendar_events(
                calendars=list(cfg.get("calendars") or []),
                target_date=today,
                timezone_name=self.timezone_name,
            )
            tomorrow = today + timedelta(days=1)
            tm_events, errs2 = await fetch_calendar_events(
                calendars=list(cfg.get("calendars") or []),
                target_date=tomorrow,
                timezone_name=self.timezone_name,
            )
            return "\n\n".join(
                [
                    format_schedule_section(
                        today_events, title=f"📅 오늘 일정 ({format_date_ko(today)})", errors=errs1
                    ),
                    format_schedule_section(
                        tm_events, title=f"📆 내일 일정 ({format_date_ko(tomorrow)})", errors=errs2
                    ),
                ]
            )

        if cmd in ("/news", "뉴스"):
            news_by_kw = await fetch_keyword_news(
                keywords=list(cfg.get("news_keywords") or []),
                max_per_keyword=int(cfg.get("news_per_keyword") or 3),
            )
            return format_news_section(news_by_kw)

        return (
            "🤖 <b>나만의 모닝 브리핑 봇 명령어</b>\n\n"
            "• <code>/brief</code> (또는 <b>브리핑</b>) — 지금 바로 전체 브리핑 받기\n"
            "• <code>/weather</code> (또는 <b>날씨</b>) — 오늘/내일 날씨·미세먼지 확인\n"
            "• <code>/schedule</code> (또는 <b>일정</b>) — 오늘/내일 구글 캘린더 일정 확인\n"
            "• <code>/news</code> (또는 <b>뉴스</b>) — 관심 키워드 최신 뉴스 확인"
        )
