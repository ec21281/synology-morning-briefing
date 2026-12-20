import asyncio
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import logging
from typing import Any
from zoneinfo import ZoneInfo

import caldav
import httpx
from icalendar import Calendar
import recurring_ical_events

logger = logging.getLogger(__name__)

NAVER_CALDAV_DEFAULT_URL = "https://caldav.calendar.naver.com"


@dataclass
class CalendarEvent:
    calendar_name: str
    summary: str
    is_all_day: bool
    start_label: str
    sort_key: str
    location: str = ""


def _parse_ics_for_date(
    raw_ics: bytes | str,
    calendar_name: str,
    target_date: date,
    tz: ZoneInfo,
) -> list[CalendarEvent]:
    cal = Calendar.from_ical(raw_ics)
    start_dt = datetime.combine(target_date, time.min, tzinfo=tz)
    end_dt = start_dt + timedelta(days=1)

    occurrences = recurring_ical_events.of(cal).between(start_dt, end_dt)
    results: list[CalendarEvent] = []

    for comp in occurrences:
        summary = str(comp.get("SUMMARY", "(제목 없음)")).strip()
        location = str(comp.get("LOCATION", "") or "").strip()
        dtstart_prop = comp.get("DTSTART")
        dtend_prop = comp.get("DTEND")
        if dtstart_prop is None:
            continue
        dtstart = dtstart_prop.dt

        # All-day event (datetime.date, not datetime.datetime)
        if isinstance(dtstart, date) and not isinstance(dtstart, datetime):
            results.append(
                CalendarEvent(
                    calendar_name=calendar_name,
                    summary=summary,
                    is_all_day=True,
                    start_label="종일",
                    sort_key=f"00:00:{summary}",
                    location=location,
                )
            )
            continue

        # Timed event
        if isinstance(dtstart, datetime):
            if dtstart.tzinfo is None:
                local_start = dtstart.replace(tzinfo=tz)
            else:
                local_start = dtstart.astimezone(tz)

            label = local_start.strftime("%H:%M")
            if dtend_prop is not None and isinstance(dtend_prop.dt, datetime):
                dtend = dtend_prop.dt
                local_end = (
                    dtend.replace(tzinfo=tz)
                    if dtend.tzinfo is None
                    else dtend.astimezone(tz)
                )
                if local_end.date() == local_start.date():
                    label = f"{local_start.strftime('%H:%M')}~{local_end.strftime('%H:%M')}"

            results.append(
                CalendarEvent(
                    calendar_name=calendar_name,
                    summary=summary,
                    is_all_day=False,
                    start_label=label,
                    sort_key=f"1:{local_start.strftime('%H:%M')}:{summary}",
                    location=location,
                )
            )

    return results


async def fetch_calendar_events(
    calendars: list[dict[str, Any]],
    target_date: date,
    timezone_name: str = "Asia/Seoul",
) -> tuple[list[CalendarEvent], list[str]]:
    """Fetches events from one or more Google Calendar private .ics URLs."""
    tz = ZoneInfo(timezone_name)
    all_events: list[CalendarEvent] = []
    errors: list[str] = []

    valid_cals = [
        c for c in calendars if isinstance(c, dict) and str(c.get("url", "")).strip()
    ]
    if not valid_cals:
        return [], []

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        for cal_cfg in valid_cals:
            name = str(cal_cfg.get("name") or "구글").strip()
            url = str(cal_cfg.get("url") or "").strip()
            try:
                resp = await client.get(url)
                resp.raise_for_status()
                events = _parse_ics_for_date(resp.content, name, target_date, tz)
                all_events.extend(events)
            except Exception as exc:
                logger.warning("Google ICS calendar fetch failed (%s): %s", name, exc)
                errors.append(f"{name}: 불러오기 실패 ({exc})")

    return all_events, errors


def _fetch_naver_caldav_sync(
    url: str,
    username: str,
    password: str,
    target_date: date,
    timezone_name: str,
) -> tuple[list[CalendarEvent], list[str]]:
    tz = ZoneInfo(timezone_name)
    # Pad search window slightly (-1d to +2d) to catch timezone-shifted all-day events,
    # then _parse_ics_for_date filters strictly to target_date in KST.
    search_start = datetime.combine(target_date - timedelta(days=1), time.min, tzinfo=tz)
    search_end = datetime.combine(target_date + timedelta(days=2), time.min, tzinfo=tz)

    events_out: list[CalendarEvent] = []
    errors: list[str] = []

    try:
        with caldav.DAVClient(
            url=url.strip() or NAVER_CALDAV_DEFAULT_URL,
            username=username.strip(),
            password=password.strip(),
            timeout=20,
        ) as client:
            principal = client.principal()
            cals = principal.calendars()
            for cal in cals:
                cal_name = f"네이버/{cal.name}" if getattr(cal, "name", None) else "네이버"
                try:
                    try:
                        found = cal.search(
                            start=search_start,
                            end=search_end,
                            event=True,
                            expand=True,
                        )
                    except Exception:
                        found = cal.search(
                            start=search_start,
                            end=search_end,
                            event=True,
                            expand=False,
                        )

                    for item in found:
                        raw = getattr(item, "data", None)
                        if not raw:
                            continue
                        parsed = _parse_ics_for_date(raw, cal_name, target_date, tz)
                        events_out.extend(parsed)
                except Exception as exc:
                    logger.warning("Naver sub-calendar read error (%s): %s", cal_name, exc)
    except Exception as exc:
        logger.warning("Naver CalDAV connection failed: %s", exc)
        errors.append(f"네이버 캘린더: 연결 실패 ({exc})")

    return events_out, errors


def _test_naver_caldav_sync(url: str, username: str, password: str) -> list[str]:
    if not username.strip() or not password.strip():
        raise ValueError("네이버 아이디와 애플리케이션 비밀번호를 모두 입력해 주세요.")
    with caldav.DAVClient(
        url=url.strip() or NAVER_CALDAV_DEFAULT_URL,
        username=username.strip(),
        password=password.strip(),
        timeout=20,
    ) as client:
        principal = client.principal()
        cals = principal.calendars()
        return [str(getattr(c, "name", None) or "기본 캘린더") for c in cals]


async def test_naver_caldav(url: str, username: str, password: str) -> list[str]:
    return await asyncio.to_thread(_test_naver_caldav_sync, url, username, password)


async def fetch_all_calendar_events(
    settings: dict[str, Any],
    target_date: date,
    timezone_name: str = "Asia/Seoul",
) -> tuple[list[CalendarEvent], list[str]]:
    """
    Fetches & merges events from BOTH Google (.ics) and Naver (CalDAV),
    deduplicating identical (start_label, summary) items and sorting chronologically.
    """
    g_events, g_errors = await fetch_calendar_events(
        calendars=list(settings.get("calendars") or []),
        target_date=target_date,
        timezone_name=timezone_name,
    )

    n_events: list[CalendarEvent] = []
    n_errors: list[str] = []
    if (
        settings.get("naver_caldav_enabled")
        and str(settings.get("naver_caldav_username") or "").strip()
        and str(settings.get("naver_caldav_password") or "").strip()
    ):
        n_events, n_errors = await asyncio.to_thread(
            _fetch_naver_caldav_sync,
            str(settings.get("naver_caldav_url") or NAVER_CALDAV_DEFAULT_URL),
            str(settings.get("naver_caldav_username") or ""),
            str(settings.get("naver_caldav_password") or ""),
            target_date,
            timezone_name,
        )

    merged: list[CalendarEvent] = []
    seen: set[tuple[str, str]] = set()
    for ev in [*g_events, *n_events]:
        key = (ev.start_label, ev.summary.strip().lower())
        if key in seen:
            continue
        seen.add(key)
        merged.append(ev)

    merged.sort(key=lambda ev: ev.sort_key)
    return merged, [*g_errors, *n_errors]
