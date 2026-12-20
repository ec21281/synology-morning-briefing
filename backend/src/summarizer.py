from datetime import date
import html
import logging
from typing import Optional

import httpx

from .calendar_ics import CalendarEvent
from .news import NewsArticle
from .weather import DayForecast, WeatherReport

logger = logging.getLogger(__name__)

WEEKDAYS_KO = ["월", "화", "수", "목", "금", "토", "일"]


def format_date_ko(d: date) -> str:
    return f"{d.year}년 {d.month}월 {d.day}일 ({WEEKDAYS_KO[d.weekday()]})"


async def _call_gemini_summary(
    api_key: str,
    model_name: str,
    today_label: str,
    weather: Optional[WeatherReport],
    events: list[CalendarEvent],
    news_by_kw: dict[str, list[NewsArticle]],
) -> Optional[str]:
    """Calls Gemini REST API directly (zero heavy SDK). Returns plain Korean summary or None."""
    if not api_key.strip():
        return None

    context_lines = [f"오늘 날짜: {today_label}"]
    if weather:
        context_lines.append(
            f"날씨({weather.location_name}): 현재 {weather.current_temp:.1f}°C (체감 {weather.apparent_temp:.1f}°C), "
            f"최저 {weather.today.temp_min:.0f}°C / 최고 {weather.today.temp_max:.0f}°C, "
            f"상태 {weather.today.condition_ko}, 강수확률 {weather.today.precip_prob_max}%, "
            f"미세먼지 PM10 {weather.pm10_grade}, 초미세먼지 PM2.5 {weather.pm25_grade}"
        )
    if events:
        ev_str = "; ".join(f"[{e.start_label}] {e.summary}" for e in events[:12])
        context_lines.append(f"오늘 일정: {ev_str}")
    else:
        context_lines.append("오늘 일정: 등록된 일정 없음")

    for kw, articles in news_by_kw.items():
        if articles:
            titles = " / ".join(a.title for a in articles)
            context_lines.append(f"뉴스({kw}): {titles}")

    prompt = (
        "당신은 친근하고 유능한 한국어 개인 비서입니다. 아래 오늘의 데이터를 바탕으로 "
        "아침 출근 전에 15초 만에 읽을 수 있는 핵심 요약을 작성해 주세요.\n"
        "- HTML/마크다운 기호(*, #, ** 등)는 쓰지 말고 깔끔한 일반 텍스트와 이모지만 사용하세요.\n"
        "- 첫 줄은 짧고 기분 좋은 아침 인사 + 오늘 날씨/일정 핵심 1~2문장.\n"
        "- 그 다음 뉴스가 있다면 키워드별 핵심 흐름을 총 3~4줄 이내로 간결하게 요약하세요.\n"
        "- 전체 길이는 450자 이내로 유지하세요.\n\n"
        + "\n".join(context_lines)
    )

    model = model_name.strip() or "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 500},
    }

    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(url, params={"key": api_key.strip()}, json=payload)
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                return None
            parts = candidates[0].get("content", {}).get("parts") or []
            text = "".join(str(p.get("text", "")) for p in parts).strip()
            return text or None
    except Exception as exc:
        logger.warning("Gemini summary fallback triggered: %s", exc)
        return None


def format_weather_section(weather: WeatherReport) -> str:
    pm10_s = f"{weather.pm10:.0f}㎍/㎥ ({weather.pm10_grade})" if weather.pm10 is not None else weather.pm10_grade
    pm25_s = f"{weather.pm25:.0f}㎍/㎥ ({weather.pm25_grade})" if weather.pm25 is not None else weather.pm25_grade

    lines = [
        f"<b>{weather.current_emoji} 날씨 — {html.escape(weather.location_name)}</b>",
        f"• 현재 <b>{weather.current_temp:.1f}°C</b> (체감 {weather.apparent_temp:.1f}°C) · {html.escape(weather.current_condition_ko)}",
        f"• 오늘 최저 <b>{weather.today.temp_min:.0f}°C</b> / 최고 <b>{weather.today.temp_max:.0f}°C</b> · 강수확률 <b>{weather.today.precip_prob_max}%</b>",
        f"• 미세먼지 {pm10_s} · 초미세먼지 {pm25_s}",
    ]
    for tip in weather.tips:
        lines.append(f"  {html.escape(tip)}")
    return "\n".join(lines)


def format_schedule_section(
    events: list[CalendarEvent],
    title: str = "📅 오늘의 일정",
    errors: Optional[list[str]] = None,
) -> str:
    lines = [f"<b>{html.escape(title)}</b>"]
    if not events:
        lines.append("• 등록된 일정이 없습니다.")
    else:
        for ev in events:
            loc = f" ({html.escape(ev.location)})" if ev.location else ""
            cal_tag = f" [{html.escape(ev.calendar_name)}]" if ev.calendar_name else ""
            lines.append(
                f"• <b>{html.escape(ev.start_label)}</b> {html.escape(ev.summary)}{loc}{cal_tag}"
            )
    if errors:
        for err in errors:
            lines.append(f"<i>⚠️ {html.escape(err)}</i>")
    return "\n".join(lines)


def format_news_section(news_by_kw: dict[str, list[NewsArticle]]) -> str:
    lines = ["<b>📰 관심 키워드 뉴스</b>"]
    has_any = False
    for kw, articles in news_by_kw.items():
        if not articles:
            continue
        has_any = True
        lines.append(f"\n<b>#{html.escape(kw)}</b>")
        for art in articles:
            src = f" <i>({html.escape(art.source)})</i>" if art.source else ""
            safe_url = html.escape(art.link, quote=True)
            lines.append(f'• <a href="{safe_url}">{html.escape(art.title)}</a>{src}')
    if not has_any:
        lines.append("• 수집된 최신 뉴스가 없습니다.")
    return "\n".join(lines)


async def build_morning_briefing_html(
    target_date: date,
    weather: Optional[WeatherReport],
    events: list[CalendarEvent],
    cal_errors: list[str],
    news_by_kw: dict[str, list[NewsArticle]],
    use_ai: bool,
    gemini_api_key: str,
    gemini_model: str,
) -> tuple[str, bool]:
    """Builds full Telegram HTML briefing. Returns (html_text, used_ai)."""
    today_label = format_date_ko(target_date)
    ai_summary: Optional[str] = None
    if use_ai and gemini_api_key.strip():
        ai_summary = await _call_gemini_summary(
            api_key=gemini_api_key,
            model_name=gemini_model,
            today_label=today_label,
            weather=weather,
            events=events,
            news_by_kw=news_by_kw,
        )

    sections: list[str] = [f"☀️ <b>모닝 브리핑 — {html.escape(today_label)}</b>"]

    if ai_summary:
        sections.append(f"<b>✨ AI 한눈에 요약</b>\n{html.escape(ai_summary)}")

    if weather:
        sections.append(format_weather_section(weather))

    sections.append(format_schedule_section(events, title="📅 오늘의 일정", errors=cal_errors))

    if news_by_kw:
        sections.append(format_news_section(news_by_kw))

    return "\n\n".join(sections), bool(ai_summary)


def build_umbrella_alert_html(location_name: str, tomorrow: DayForecast) -> str:
    return "\n".join(
        [
            f"☔ <b>내일 우산 챙기세요! ({html.escape(location_name)})</b>",
            f"• 날짜: {html.escape(tomorrow.date_str)}",
            f"• 예상 날씨: {tomorrow.emoji} <b>{html.escape(tomorrow.condition_ko)}</b>",
            f"• 기온: 최저 <b>{tomorrow.temp_min:.0f}°C</b> / 최고 <b>{tomorrow.temp_max:.0f}°C</b>",
            f"• 최대 강수확률: <b>{tomorrow.precip_prob_max}%</b> (예상 강수량 {tomorrow.precip_sum_mm:.1f}mm)",
            "",
            "현관에 우산 미리 꺼내두시면 내일 아침 편해요! 🙂",
        ]
    )
