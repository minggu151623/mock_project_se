"""Daily MAA-02 scheduler. Core reads use the configured service account."""

from __future__ import annotations

import logging
import re
import threading
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from .. import jobs, store
from ..batch import ServiceSession
from ..db import connect
from ..timeutil import system_now
from . import bulletin

log = logging.getLogger("ai_service.maa02")
VN = ZoneInfo("Asia/Ho_Chi_Minh")


class BulletinWorker:
    def __init__(self, settings, core, *, clock=system_now, poll_seconds: int = 20):
        self.settings = settings
        self.core = core
        self.clock = clock
        self.poll_seconds = poll_seconds
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", settings.maa02_run_at):
            raise ValueError("AI_MAA02_RUN_AT phải có dạng HH:MM theo giờ 24 tiếng")
        try:
            self.run_at = time.fromisoformat(settings.maa02_run_at)
        except ValueError as exc:
            raise ValueError("AI_MAA02_RUN_AT phải có dạng HH:MM") from exc
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._session = (
            ServiceSession(core, settings.svc_username, settings.svc_password)
            if settings.svc_username and settings.svc_password else None
        )

    def start(self) -> bool:
        if not self.settings.svc_username or not self.settings.svc_password:
            return False
        if self._thread and self._thread.is_alive():
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="maa02-bulletin", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=self.poll_seconds + 1)

    def status(self) -> dict:
        configured = bool(self.settings.svc_username and self.settings.svc_password)
        running = bool(self._thread and self._thread.is_alive())
        return {
            "enabled": configured and running,
            "running": running,
            "run_at": self.run_at.strftime("%H:%M"),
            "timezone": "Asia/Ho_Chi_Minh",
            "reason": (None if running else
                       "Chưa cấu hình tài khoản dịch vụ AI_SVC_USERNAME/AI_SVC_PASSWORD."
                       if not configured else "Tác vụ nền chưa khởi động."),
        }

    def _loop(self) -> None:
        while not self._stop.is_set():
            now = self.clock()
            local = now.astimezone(VN)
            if local.time().replace(tzinfo=None) >= self.run_at:
                try:
                    self._run_for_date(local.date(), now)
                except Exception:
                    log.exception("MAA-02 scheduler iteration failed for %s", local.date().isoformat())
            self._stop.wait(self.poll_seconds)

    def _run_for_date(self, bulletin_date: date, now: datetime) -> None:
        conn = connect(self.settings.db_path)
        try:
            if not store.feature_enabled(conn, bulletin.FEATURE):
                return
            day_key = bulletin_date.isoformat()
            existing = conn.execute(
                "SELECT code, status, updated_at FROM ai_jobs WHERE kind=? AND job_key=? ORDER BY id DESC LIMIT 1",
                (bulletin.JOB_KIND, day_key),
            ).fetchone()
            if existing is None:
                jobs.enqueue(
                    conn, kind=bulletin.JOB_KIND, job_key=day_key, payload={"date": day_key},
                    created_by=self.settings.svc_username, now=now,
                )
                existing = conn.execute(
                    "SELECT code, status, updated_at FROM ai_jobs WHERE kind=? AND job_key=? ORDER BY id DESC LIMIT 1",
                    (bulletin.JOB_KIND, day_key),
                ).fetchone()
            if existing["status"] != "QUEUED":
                return

            def create(payload):
                generated_at = self.clock()
                target_date = date.fromisoformat(payload["date"])
                return self._session.call(
                    lambda service_user: {
                        "date": bulletin.generate_for_date(
                            conn, core=self.core, user=service_user, now=generated_at,
                            bulletin_date=target_date,
                        )["date"],
                    }
                )

            jobs.run_next(conn, {bulletin.JOB_KIND: create}, now=now)
        finally:
            conn.close()
