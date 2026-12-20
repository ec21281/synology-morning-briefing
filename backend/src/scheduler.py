import logging
from typing import Any, Optional
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from .briefing_service import BriefingService

logger = logging.getLogger(__name__)

VALID_DAYS = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}


def _parse_hhmm(raw: str, default_h: int, default_m: int) -> tuple[int, int]:
    try:
        h_s, m_s = str(raw).strip().split(":", 1)
        h = max(0, min(23, int(h_s)))
        m = max(0, min(59, int(m_s)))
        return h, m
    except Exception:
        return default_h, default_m


class BriefingScheduler:
    def __init__(self, service: BriefingService, timezone_name: str = "Asia/Seoul") -> None:
        self.service = service
        self.tz = ZoneInfo(timezone_name)
        self.scheduler = AsyncIOScheduler(timezone=self.tz)

    def start(self, settings: dict[str, Any]) -> None:
        self.scheduler.start()
        self.sync_jobs(settings)

    def shutdown(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)

    async def _run_morning_job(self) -> None:
        try:
            logger.info("Running scheduled morning briefing...")
            await self.service.run_and_send_morning_briefing(trigger_source="schedule")
        except Exception as exc:
            logger.exception("Scheduled morning briefing failed: %s", exc)

    async def _run_umbrella_job(self) -> None:
        try:
            logger.info("Running scheduled evening umbrella check...")
            res = await self.service.check_and_send_umbrella_alert(
                trigger_source="schedule", force_send=False
            )
            logger.info("Umbrella check result: %s", res)
        except Exception as exc:
            logger.exception("Scheduled umbrella check failed: %s", exc)

    def sync_jobs(self, settings: dict[str, Any]) -> None:
        for job_id in ("morning_briefing", "umbrella_alert"):
            if self.scheduler.get_job(job_id):
                self.scheduler.remove_job(job_id)

        if settings.get("schedule_enabled", True):
            days = [
                d.lower()
                for d in (settings.get("schedule_days") or [])
                if str(d).lower() in VALID_DAYS
            ]
            if days:
                h, m = _parse_hhmm(str(settings.get("schedule_time") or "07:00"), 7, 0)
                self.scheduler.add_job(
                    self._run_morning_job,
                    CronTrigger(
                        day_of_week=",".join(days),
                        hour=h,
                        minute=m,
                        timezone=self.tz,
                    ),
                    id="morning_briefing",
                    replace_existing=True,
                )
                logger.info("Scheduled morning_briefing at %02d:%02d (%s)", h, m, ",".join(days))

        if settings.get("umbrella_enabled", True):
            uh, um = _parse_hhmm(str(settings.get("umbrella_time") or "21:00"), 21, 0)
            self.scheduler.add_job(
                self._run_umbrella_job,
                CronTrigger(hour=uh, minute=um, timezone=self.tz),
                id="umbrella_alert",
                replace_existing=True,
            )
            logger.info("Scheduled umbrella_alert at %02d:%02d daily", uh, um)

    def get_next_runs(self) -> dict[str, Optional[str]]:
        morning_job = self.scheduler.get_job("morning_briefing")
        umbrella_job = self.scheduler.get_job("umbrella_alert")
        return {
            "next_morning_run": morning_job.next_run_time.isoformat(timespec="seconds")
            if morning_job and morning_job.next_run_time
            else None,
            "next_umbrella_run": umbrella_job.next_run_time.isoformat(timespec="seconds")
            if umbrella_job and umbrella_job.next_run_time
            else None,
        }
