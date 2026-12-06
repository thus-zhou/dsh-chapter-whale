"""Time-zone aware slots with unique keys, leases and misfire policy."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from ..errors import Conflict, Invalid, NotFound
from ..ids import new_id
from ..timeutil import iso_utc, parse_iso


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
        if self.mode == "once" and not self.instant_utc:
            raise Invalid("once schedule needs instantUtc")
        if self.mode == "interval" and not self.interval_minutes:
            raise Invalid("interval schedule needs intervalMinutes")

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
        step = timedelta(minutes=int(self.interval_minutes))
        cursor = start.astimezone(zone).replace(second=0, microsecond=0)
        while cursor.astimezone(timezone.utc) < end:
            instant = cursor.astimezone(timezone.utc)
            if instant >= start:
                out.append((cursor.strftime("%Y-%m-%dT%H:%M"), instant))
            cursor += step
        return out


def _local_key(moment: datetime, zone: ZoneInfo) -> str:
    return moment.astimezone(zone).strftime("%Y-%m-%dT%H:%M")


class JobStore:
    def __init__(self, db, clock) -> None:
        self.db = db
        self.clock = clock

    def create(self, spec: Dict[str, Any]) -> Dict[str, Any]:
        job_id = spec.get("jobId") or new_id("jb")
        Schedule(spec["schedule"])
        with self.db.tx():
            self.db.execute(
                "INSERT INTO jobs (job_id, book_id, principal_id, kind, schedule_json, tz, misfire_policy,"
                " grants_json, budget_group, enabled, revision, created_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (job_id, spec["bookId"], spec.get("principalId") or f"job:{job_id}", spec["kind"],
                 json.dumps(spec["schedule"], ensure_ascii=False), spec["tz"],
                 spec.get("misfirePolicy", "coalesce"), json.dumps(spec.get("grants") or []),
                 spec.get("budgetGroup", "default"), 1 if spec.get("enabled", True) else 0,
                 int(spec.get("revision") or 1), iso_utc(self.clock.now())),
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
            "revision": int(row["revision"]),
        }

    def set_enabled(self, job_id: str, enabled: bool) -> Dict[str, Any]:
        with self.db.tx():
            self.db.execute("UPDATE jobs SET enabled=?, revision=revision+1 WHERE job_id=?",
                            (1 if enabled else 0, job_id))
        return self.job(job_id)

    def materialize(self, job_id: str, *, lookback_minutes: int = 120,
                    lookahead_minutes: int = 60) -> List[Dict[str, Any]]:
        job = self.job(job_id)
        if not job["enabled"]:
            return []
        now = self.clock.now()
        start = now - timedelta(minutes=lookback_minutes)
        end = now + timedelta(minutes=lookahead_minutes)
        schedule = Schedule(job["schedule"])
        created = []
        for local_occurrence, instant in schedule.occurrences(job["tz"], start, end):
            slot_key = f"{job['jobId']}|{local_occurrence}|{job['tz']}|fold=0"
            existing = self.db.one("SELECT slot_id FROM job_slots WHERE slot_key=?", (slot_key,))
            if existing:
                continue
            slot_id = new_id("slot")
            with self.db.tx():
                self.db.execute(
                    "INSERT INTO job_slots (slot_id, job_id, slot_key, book_id, local_occurrence, tz, instant_utc,"
                    " job_revision, state, fence, attempts, updated_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (slot_id, job_id, slot_key, job["bookId"], local_occurrence, job["tz"], iso_utc(instant),
                     job["revision"], "queued", 0, 0, iso_utc(now)),
                )
            created.append(self.slot(slot_id))
        return created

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

    def claim(self, owner: str, *, lease_seconds: int = 120) -> Optional[Dict[str, Any]]:
        now = self.clock.now()
        row = self.db.one(
            "SELECT * FROM job_slots WHERE state='queued' AND instant_utc<=?"
            " ORDER BY instant_utc LIMIT 1", (iso_utc(now),),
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

    def complete(self, slot_id: str, state: str, *, fence: int) -> Dict[str, Any]:
        if state not in ("done", "failed", "skipped", "needs_reconciliation"):
            raise Invalid("invalid slot completion state")
        with self.db.tx():
            cursor = self.db.execute(
                "UPDATE job_slots SET state=?, lease_owner=NULL, lease_until_utc=NULL, updated_utc=?"
                " WHERE slot_id=? AND fence=?",
                (state, iso_utc(self.clock.now()), slot_id, int(fence)),
            )
            if cursor.rowcount == 0:
                raise Conflict("slot fence is stale")
        return self.slot(slot_id)

    def release_expired(self) -> int:
        now = iso_utc(self.clock.now())
        with self.db.tx():
            cursor = self.db.execute(
                "UPDATE job_slots SET state='queued', lease_owner=NULL, lease_until_utc=NULL, updated_utc=?"
                " WHERE state='leased' AND lease_until_utc<?", (now, now),
            )
        return cursor.rowcount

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
