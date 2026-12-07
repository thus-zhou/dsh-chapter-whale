"""Time-zone aware slots with unique keys, leases and misfire policy."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from ..errors import Conflict, Invalid, NotFound
from ..ids import new_id
from ..timeutil import iso_utc, parse_iso

MAX_MATERIALIZE_SLOTS = 5000
DEFAULT_MAX_CATCHUP_MINUTES = 24 * 60
ACTIVE_RUN_STATES = ("running", "awaiting_approval", "waiting_dependency", "paused")


class Schedule:
    def __init__(self, payload: Dict[str, Any]) -> None:
        self.mode = payload.get("mode")
        if self.mode not in ("once", "daily", "interval"):
            raise Invalid("schedule.mode must be once|daily|interval")
        self.local_time = payload.get("localTime")
        self.instant_utc = payload.get("instantUtc")
        self.interval_minutes = payload.get("intervalMinutes")
        if self.mode == "daily" and not self.local_time:
            raise Invalid("daily schedule needs localTime")
        if self.mode == "daily":
            try:
                hour, minute = (int(part) for part in str(self.local_time).split(":"))
            except (TypeError, ValueError) as exc:
                raise Invalid("localTime must be HH:MM") from exc
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                raise Invalid("localTime must be HH:MM")
        if self.mode == "once" and not self.instant_utc:
            raise Invalid("once schedule needs instantUtc")
        if self.mode == "once":
            parse_iso(self.instant_utc)
        if self.mode == "interval" and not self.interval_minutes:
            raise Invalid("interval schedule needs intervalMinutes")
        if self.mode == "interval":
            try:
                interval = int(self.interval_minutes)
            except (TypeError, ValueError) as exc:
                raise Invalid("intervalMinutes must be an integer") from exc
            if interval <= 0:
                raise Invalid("intervalMinutes must be positive")

    def occurrences(self, tz: str, start: datetime, end: datetime) -> List[Tuple[str, datetime]]:
        zone = ZoneInfo(tz)
        out: List[Tuple[str, datetime]] = []
        if self.mode == "once":
            moment = parse_iso(self.instant_utc)
            if start <= moment < end:
                out.append((_local_key(moment, zone), moment))
            return out
        if self.mode == "daily":
            hour, minute = (int(part) for part in self.local_time.split(":"))
            cursor = start.astimezone(zone).date()
            last = end.astimezone(zone).date()
            while cursor <= last:
                local = datetime(cursor.year, cursor.month, cursor.day, hour, minute, tzinfo=zone)
                # DST fold: pick the first occurrence (fold=0); skipped time -> next valid instant
                instant = local.astimezone(timezone.utc)
                if start <= instant < end:
                    out.append((local.strftime("%Y-%m-%dT%H:%M"), instant))
                cursor += timedelta(days=1)
            return out
        # Interval occurrences are anchored to a fixed UTC grid, never to the
        # materialization instant, so repeated ticks derive identical keys.
        step_seconds = int(self.interval_minutes) * 60
        start_utc = start.astimezone(timezone.utc)
        end_utc = end.astimezone(timezone.utc)
        epoch_seconds = int(start_utc.timestamp())
        aligned = epoch_seconds - (epoch_seconds % step_seconds)
        cursor = datetime.fromtimestamp(aligned, timezone.utc)
        while cursor < end_utc:
            if cursor >= start_utc:
                out.append((_local_key(cursor, zone), cursor))
            cursor += timedelta(seconds=step_seconds)
        return out


def _local_key(moment: datetime, zone: ZoneInfo) -> str:
    return moment.astimezone(zone).strftime("%Y-%m-%dT%H:%M")


class JobStore:
    def __init__(self, db, clock) -> None:
        self.db = db
        self.clock = clock
        # A persistent materialization cursor lets misfire policies see
        # occurrences that are older than a fixed lookback window.
        with self.db.tx():
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS job_cursors (job_id TEXT PRIMARY KEY,"
                " last_instant_utc TEXT NOT NULL)"
            )

    def create(self, spec: Dict[str, Any]) -> Dict[str, Any]:
        job_id = spec.get("jobId") or new_id("jb")
        Schedule(spec["schedule"])
        try:
            ZoneInfo(str(spec["tz"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise Invalid("tz must be an IANA time zone") from exc
        grants = spec.get("grants") or []
        if not isinstance(grants, list):
            raise Invalid("job grants must be a list")
        for grant in grants:
            if not isinstance(grant, dict) or not (grant.get("toolPattern") or grant.get("tool")):
                raise Invalid("each job grant needs a toolPattern")
            pattern = str(grant.get("toolPattern") or grant.get("tool"))
            risk = int(grant.get("riskCeiling", grant.get("risk", 1)))
            # A model-authored job must never mint the very grant that would
            # suppress its own author approval.  Only book-domain R0-R2 tools
            # can be pre-authorised by a job; shell/publish/* need the author
            # channel (or an approval on every background run).
            if risk > 2:
                raise Invalid("job grants may not exceed R2")
            if pattern == "*" or pattern.startswith(("os.", "publish.")):
                raise Invalid("job grants may not cover shell or publication tools")
            allowed_prefixes = ("chapter.", "outline.", "memory.", "quality.", "book.", "reader.")
            if not pattern.startswith(allowed_prefixes):
                raise Invalid("job grants must stay inside the book workflow")
        now = iso_utc(self.clock.now())
        principal = spec.get("principalId") or f"job:{job_id}"
        budget_group = spec.get("budgetGroup")
        if budget_group is None:
            budget_group = f"job:{job_id}"
        if not isinstance(budget_group, str) or not budget_group.strip():
            raise Invalid("budgetGroup must be a non-empty author-configured name")
        budget_group = budget_group.strip()
        if len(budget_group) > 128 or budget_group.startswith(("{", "[")):
            raise Invalid("budgetGroup must be a name, not a budget object")
        if not str(principal).startswith("job:"):
            raise Invalid("job principalId must be a job-scoped principal")
        with self.db.tx():
            self.db.execute(
                "INSERT INTO jobs (job_id, book_id, principal_id, kind, schedule_json, tz, misfire_policy,"
                " grants_json, budget_group, enabled, revision, created_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (job_id, spec["bookId"], principal, spec["kind"],
                 json.dumps(spec["schedule"], ensure_ascii=False), spec["tz"],
                 spec.get("misfirePolicy", "coalesce"), json.dumps(grants),
                 budget_group, 1 if spec.get("enabled", True) else 0,
                 int(spec.get("revision") or 1), now),
            )
            self.db.execute(
                "INSERT INTO job_cursors (job_id, last_instant_utc) VALUES (?,?)"
                " ON CONFLICT(job_id) DO UPDATE SET last_instant_utc=excluded.last_instant_utc",
                (job_id, now),
            )
        return self.job(job_id)

    def job(self, job_id: str) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM jobs WHERE job_id=?", (job_id,))
        if row is None:
            raise NotFound(f"job {job_id} not found")
        return {
            "jobId": row["job_id"], "bookId": row["book_id"], "principalId": row["principal_id"],
            "kind": row["kind"], "schedule": json.loads(row["schedule_json"]), "tz": row["tz"],
            "misfirePolicy": row["misfire_policy"], "grants": json.loads(row["grants_json"]),
            "budgetGroup": row["budget_group"], "enabled": bool(row["enabled"]),
            "revision": int(row["revision"]), "createdUtc": row["created_utc"],
        }

    def set_enabled(self, job_id: str, enabled: bool) -> Dict[str, Any]:
        job = self.job(job_id)
        with self.db.tx():
            self.db.execute("UPDATE jobs SET enabled=?, revision=revision+1 WHERE job_id=?",
                            (1 if enabled else 0, job_id))
            if not enabled:
                self.db.execute(
                    "UPDATE grants SET revoked_at=COALESCE(revoked_at, ?)"
                    " WHERE subject=? AND family='job'",
                    (iso_utc(self.clock.now()), job["principalId"]),
                )
        return self.job(job_id)

    def materialize(self, job_id: str, *, lookback_minutes: int = 120,
                    lookahead_minutes: int = 60,
                    max_catchup_minutes: int = DEFAULT_MAX_CATCHUP_MINUTES) -> List[Dict[str, Any]]:
        job = self.job(job_id)
        if not job["enabled"]:
            return []
        now = self.clock.now()
        end = now + timedelta(minutes=lookahead_minutes)
        schedule = Schedule(job["schedule"])
        created: List[str] = []
        with self.db.tx():
            row = self.db.one("SELECT last_instant_utc FROM job_cursors WHERE job_id=?", (job_id,))
            if row:
                cursor = parse_iso(row["last_instant_utc"])
            else:
                cursor = now - timedelta(minutes=lookback_minutes)
            if schedule.mode == "interval":
                # Interval schedules only walk the cursor; deriving them from a
                # moving lookback is what made slot keys drift.  Bound the
                # catch-up so a long outage cannot explode the slot table.
                span = timedelta(minutes=int(schedule.interval_minutes) * MAX_MATERIALIZE_SLOTS)
                interval_floor = end - span
                if cursor < interval_floor:
                    cursor = interval_floor
            else:
                # Daily/once keep the caller's lookback union so a worker that
                # starts after the occurrence still materializes today's slot;
                # the persistent cursor covers anything older than that.
                lookback_start = now - timedelta(minutes=lookback_minutes)
                if lookback_start < cursor:
                    cursor = lookback_start
                catchup_floor = now - timedelta(minutes=max_catchup_minutes)
                if cursor < catchup_floor:
                    cursor = catchup_floor
            occurrences = schedule.occurrences(job["tz"], cursor, end)
            if len(occurrences) > MAX_MATERIALIZE_SLOTS:
                occurrences = occurrences[-MAX_MATERIALIZE_SLOTS:]
            for local_occurrence, instant in occurrences:
                slot_key = f"{job['jobId']}|{local_occurrence}|{job['tz']}|fold=0"
                slot_id = new_id("slot")
                cursor_row = self.db.execute(
                    "INSERT INTO job_slots (slot_id, job_id, slot_key, book_id, local_occurrence, tz,"
                    " instant_utc, job_revision, state, fence, attempts, updated_utc)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(slot_key) DO NOTHING",
                    (slot_id, job_id, slot_key, job["bookId"], local_occurrence, job["tz"], iso_utc(instant),
                     job["revision"], "queued", 0, 0, iso_utc(now)),
                )
                if cursor_row.rowcount == 1:
                    created.append(slot_id)
            self.db.execute(
                "INSERT INTO job_cursors (job_id, last_instant_utc) VALUES (?,?)"
                " ON CONFLICT(job_id) DO UPDATE SET last_instant_utc=excluded.last_instant_utc",
                (job_id, iso_utc(end)),
            )
        return [self.slot(slot_id) for slot_id in created]

    def slot(self, slot_id: str) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM job_slots WHERE slot_id=?", (slot_id,))
        if row is None:
            raise NotFound(f"slot {slot_id} not found")
        return {
            "slotId": row["slot_id"], "jobId": row["job_id"], "slotKey": row["slot_key"],
            "bookId": row["book_id"], "localOccurrence": row["local_occurrence"], "tz": row["tz"],
            "instantUtc": row["instant_utc"], "jobRevision": int(row["job_revision"]),
            "state": row["state"], "leaseOwner": row["lease_owner"], "leaseUntilUtc": row["lease_until_utc"],
            "fence": int(row["fence"]), "attempts": int(row["attempts"]),
        }

    def run_state_for_slot(self, slot_id: str) -> Optional[str]:
        """Return the state of the run a slot launched, if any."""
        message = self.db.one("SELECT response_json FROM messages WHERE client_message_id=?",
                              (f"job-{slot_id}",))
        if message is None or not message["response_json"]:
            return None
        try:
            payload = json.loads(message["response_json"])
        except ValueError:
            return None
        run_id = payload.get("runId") if isinstance(payload, dict) else None
        if not run_id:
            return None
        run = self.db.one("SELECT state FROM runs WHERE run_id=?", (run_id,))
        return run["state"] if run else None

    def claim(self, owner: str, *, lease_seconds: int = 120) -> Optional[Dict[str, Any]]:
        now = self.clock.now()
        row = self.db.one(
            "SELECT s.* FROM job_slots s JOIN jobs j ON j.job_id=s.job_id"
            " WHERE s.state='queued' AND s.instant_utc<=? AND j.enabled=1"
            " ORDER BY s.instant_utc LIMIT 1", (iso_utc(now),),
        )
        if row is None:
            return None
        with self.db.tx():
            cursor = self.db.execute(
                "UPDATE job_slots SET state='leased', lease_owner=?, lease_until_utc=?, fence=fence+1,"
                " attempts=attempts+1, updated_utc=? WHERE slot_id=? AND state='queued'",
                (owner, iso_utc(now + timedelta(seconds=lease_seconds)), iso_utc(now), row["slot_id"]),
            )
            if cursor.rowcount == 0:
                return None
        return self.slot(row["slot_id"])

    def extend_lease(self, slot_id: str, fence: int, *, seconds: int = 300) -> bool:
        now = self.clock.now()
        with self.db.tx():
            cursor = self.db.execute(
                "UPDATE job_slots SET lease_until_utc=?, updated_utc=?"
                " WHERE slot_id=? AND fence=? AND state='leased'",
                (iso_utc(now + timedelta(seconds=seconds)), iso_utc(now), slot_id, int(fence)),
            )
        return cursor.rowcount == 1

    def requeue(self, slot_id: str, *, fence: int) -> Dict[str, Any]:
        """Give a leased slot back for another attempt (same owner)."""
        with self.db.tx():
            cursor = self.db.execute(
                "UPDATE job_slots SET state='queued', lease_owner=NULL, lease_until_utc=NULL, updated_utc=?"
                " WHERE slot_id=? AND fence=? AND state='leased'",
                (iso_utc(self.clock.now()), slot_id, int(fence)),
            )
            if cursor.rowcount != 1:
                raise Conflict("slot fence is stale")
        return self.slot(slot_id)

    def complete(self, slot_id: str, state: str, *, fence: int) -> Dict[str, Any]:
        if state not in ("done", "failed", "skipped", "needs_reconciliation", "needs_author_grant"):
            raise Invalid("invalid slot completion state")
        with self.db.tx():
            cursor = self.db.execute(
                "UPDATE job_slots SET state=?, lease_owner=NULL, lease_until_utc=NULL, updated_utc=?"
                " WHERE slot_id=? AND fence=?",
                (state, iso_utc(self.clock.now()), slot_id, int(fence)),
            )
            if cursor.rowcount == 0:
                current = self.db.one("SELECT state, fence FROM job_slots WHERE slot_id=?", (slot_id,))
                if current is None:
                    raise NotFound(f"slot {slot_id} not found")
                if current["state"] in ("done", "failed", "skipped", "needs_reconciliation",
                                        "needs_author_grant") and int(current["fence"]) == int(fence):
                    return self.slot(slot_id)
                raise Conflict("slot fence is stale")
        return self.slot(slot_id)

    def release_expired(self) -> int:
        now = self.clock.now()
        rows = self.db.query(
            "SELECT * FROM job_slots WHERE state='leased' AND lease_until_utc<?", (iso_utc(now),),
        )
        released = 0
        with self.db.tx():
            for row in rows:
                run_state = self.run_state_for_slot(row["slot_id"])
                if run_state in ACTIVE_RUN_STATES:
                    # The run is still alive; extend instead of handing the
                    # slot to a second worker.
                    self.db.execute(
                        "UPDATE job_slots SET lease_until_utc=?, updated_utc=?"
                        " WHERE slot_id=? AND state='leased'",
                        (iso_utc(now + timedelta(seconds=120)), iso_utc(now), row["slot_id"]),
                    )
                    continue
                cursor = self.db.execute(
                    "UPDATE job_slots SET state='queued', lease_owner=NULL, lease_until_utc=NULL,"
                    " fence=fence+1, updated_utc=? WHERE slot_id=? AND state='leased'",
                    (iso_utc(now), row["slot_id"]),
                )
                released += cursor.rowcount
        return released

    def apply_misfire(self, job_id: str) -> Dict[str, Any]:
        job = self.job(job_id)
        now = self.clock.now()
        rows = self.db.query(
            "SELECT * FROM job_slots WHERE job_id=? AND state='queued' AND instant_utc<? ORDER BY instant_utc",
            (job_id, iso_utc(now - timedelta(minutes=30))),
        )
        policy = job["misfirePolicy"]
        acted = []
        if policy == "coalesce" and len(rows) > 1:
            keep = rows[-1]
            for row in rows[:-1]:
                with self.db.tx():
                    self.db.execute("UPDATE job_slots SET state='skipped', updated_utc=? WHERE slot_id=?",
                                    (iso_utc(now), row["slot_id"]))
                acted.append({"slotId": row["slot_id"], "action": "coalesced"})
        elif policy == "skip":
            for row in rows:
                with self.db.tx():
                    self.db.execute("UPDATE job_slots SET state='skipped', updated_utc=? WHERE slot_id=?",
                                    (iso_utc(now), row["slot_id"]))
                acted.append({"slotId": row["slot_id"], "action": "skipped"})
        elif policy == "next_window":
            for row in rows:
                with self.db.tx():
                    self.db.execute("UPDATE job_slots SET state='skipped', updated_utc=? WHERE slot_id=?",
                                    (iso_utc(now), row["slot_id"]))
                acted.append({"slotId": row["slot_id"], "action": "moved_to_next_window"})
        return {"policy": policy, "acted": acted}
