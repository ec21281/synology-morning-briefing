from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import logging
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from icalendar import Calendar
import recurring_ical_events

logger = logging.getLogger(__name__)


@dataclass
class CalendarEvent:
    calendar_name: str
    summary: str
    is_all_day: bool
    start_label: str
    sort_key: str
    location: str = ""


def _parse_ics_for_date(
    raw_ics: bytes,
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
    """
    Fetches events from one or more Google Calendar private .ics URLs.
    Returns (sorted_events, error_messages).
    """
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
            name = str(cal_cfg.get("name") or "캘린더").strip()
            url = str(cal_cfg.get("url") or "").strip()
            try:
                resp = await client.get(url)
                resp.raise_for_status()
                events = _parse_ics_for_date(resp.content, name, target_date, tz)
                all_events.extend(events)
            except Exception as exc:
                logger.warning("Calendar fetch failed (%s): %s", name, exc)
                errors.append(f"{name}: 불러오기 실패 ({exc})")

    all_events.sort(key=lambda ev: ev.sort_key)
    return all_events, errors
