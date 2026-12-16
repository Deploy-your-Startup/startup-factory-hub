"""Windmill owns the clock. Only a current, enabled revision may dispatch an order."""
import json
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field

from . import budgets, core, factories, model_registry, store
from .portfolio_storage import read, save


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    line: Literal["standard", "portfolio", "discovery"]
    target: str = Field(max_length=200)
    enabled: bool
    time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    timezone: str = Field(min_length=1, max_length=80)
    days: list[int] = Field(min_length=1, max_length=7)
    title: str = Field(default="", max_length=160)
    brief: str = Field(default="", max_length=16000)
    provider: str = Field(default="", max_length=100)
    model: str = Field(default="", max_length=150)
    budget: dict = Field(default_factory=dict)

    def validate_fields(self):
        if len(set(self.days)) != len(self.days) or not set(self.days) <= set(range(7)):
            raise ValueError("Please choose valid weekdays.")
        try:
            ZoneInfo(self.timezone)
        except (ValueError, ZoneInfoNotFoundError):
            raise ValueError("Invalid time zone.") from None
        if self.model and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/+-]*", self.model):
            raise ValueError("Invalid model name.")
        if set(self.budget) - {"max_tokens", "max_cost"}:
            raise ValueError("Invalid limit.")
        budgets.validate(self.budget)
        if self.line != "discovery" and not self.brief:
            raise ValueError("Please enter an order.")
        if self.line == "portfolio" and (not self.target or not self.title or len(self.brief) > 8000):
            raise ValueError("Please check the project, title and order.")
        if self.line == "discovery" and len(self.brief) > 2000:
            raise ValueError("Research request too long.")

    def check(self):
        self.validate_fields()
        if self.line == "standard":
            factory = factories.require(self.target)
            if not factory.get("project_id") or not core.get("projects", factory["project_id"]):
                raise ValueError("Please connect a repository first.")
            if self.provider:
                model_registry.require(self.provider)
            if not core.get("settings", "provider"):
                raise ValueError("Please connect a model provider first.")
            return factory["project_id"]
        if self.provider not in {"", "codex", "claude", "opencode", "copilot"}:
            raise ValueError("Unknown Sprowi engine.")
        catalog = read(core.DATA / "portfolio.json") or {}
        hall = next((h for h in catalog.get("halls", []) if h["name"] == self.target), None)
        if not catalog or (self.target and not hall):
            raise ValueError("The project is not in the portfolio.")
        if self.line == "discovery" and not (hall or catalog).get("research", {}).get("enabled", True):
            raise ValueError("Research disabled.")
        return None

    def cron(self):
        hour, minute = map(int, self.time.split(":"))
        days = ",".join("MON TUE WED THU FRI SAT SUN".split()[i] for i in sorted(self.days))
        return f"0 {minute} {hour} * * " + ("*" if len(self.days) == 7 else days)


class Change(BaseModel, extra="forbid"):
    op: Literal["list", "save", "delete"]
    id: str = Field(default="", pattern=r"^([0-9a-f]{32})?$")
    revision: str = Field(default="", pattern=r"^([0-9a-f]{32})?$")
    plan: Plan | None = None


def upcoming(plan, now):
    zone = ZoneInfo(plan.timezone)
    local = now.astimezone(zone)
    hour, minute = map(int, plan.time.split(":"))
    for offset in range(9):
        slot = (local + timedelta(days=offset)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        utc = slot.astimezone(timezone.utc)
        if slot.weekday() in plan.days and utc > now and utc.astimezone(zone) == slot:
            return utc.isoformat()


def path(revision):
    return "f/factory/plan_" + revision


def listing():
    now = datetime.now(timezone.utc)
    rows = []
    for file in sorted((core.DATA / "schedules").glob("*.json")):
        row = read(file)
        if row:
            plan = Plan(**row["plan"])
            row["next"] = upcoming(plan, now) if plan.enabled else None
            rows.append(row)
    return rows


def manage(value):
    with core.LOCK:
        if value.op == "list":
            return listing()
        key = value.id or uuid4().hex
        file = core.DATA / "schedules" / (key + ".json")
        old = read(file)
        if (value.id and not old) or (old or {}).get("revision", "") != value.revision:
            raise ValueError("The schedule has changed. Please open it again.")
        if value.op == "delete" and not old:
            raise ValueError("The schedule is missing.")
        revision = uuid4().hex
        plan = value.plan
        if value.op == "save":
            if not plan:
                raise ValueError("The schedule is missing.")
            if not plan.enabled:
                plan.validate_fields()
                project = None
            else:
                project = plan.check()
                # The scheduler gets no credentials or user-authored text.
                store.request("POST", store.api("/schedules/create"), {
                    "path": path(revision), "schedule": plan.cron(), "timezone": plan.timezone,
                    "enabled": True, "script_path": "f/factory/scheduled_start", "is_flow": False,
                    "args": {"payload": json.dumps({"key": key, "revision": revision})},
                })
        try:
            if old and old["plan"]["enabled"]:
                store.request("DELETE", store.api("/schedules/delete/" + path(old["revision"])), missing=True)
        except RuntimeError:
            if value.op == "save" and plan.enabled:
                store.request("DELETE", store.api("/schedules/delete/" + path(revision)), missing=True)
            raise
        if value.op == "delete":
            file.unlink()
        else:
            save(file, dict(id=key, revision=revision, plan=plan.model_dump(),
                            project=project, last=(old or {}).get("last")))
        return listing()


def dispatch(key, revision):
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("Invalid schedule")
    file = core.DATA / "schedules" / (key + ".json")
    # Several projects can have the same minute. Serialize scheduled admissions
    # to the single host worker, then recheck the revision after any wait.
    row = read(file)
    if row and row["plan"]["line"] != "standard":
        with store.FileLock(core.DATA / "scheduled-sprowi.lock"):
            return _start(file, key, revision)
    return _start(file, key, revision)


def _start(file, key, revision):
    from . import actions

    with core.LOCK:
        row = read(file)
        if not row or row["revision"] != revision or not row["plan"]["enabled"]:
            return {"status": "inactive"}
        plan = Plan(**row["plan"])
        now = datetime.now(ZoneInfo(plan.timezone))
        day = now.date().isoformat()
        last = row.get("last") or {}
        if last.get("day") == day and last.get("revision") == revision:
            return {"status": "duplicate"}
        event = dict(job=os.environ["WM_JOB_ID"], day=day, revision=revision,
                     started=now.isoformat(), status="starting")
        save(file, dict(row, last=event))
    try:
        if plan.check() != row["project"]:
            raise ValueError("The repository has changed. Confirm the schedule again.")
        if plan.line == "standard":
            if any(r.get("schedule_id") == key and r["state"] not in ("stopped", "completed")
                   for r in core.all_items("runs")):
                event["status"] = "busy"
            else:
                run = core.start_run(row["project"], plan.brief, plan.target,
                                     budget_overrides={"run": plan.budget}, schedule_id=key,
                                     scheduled_model=plan.model, scheduled_provider=plan.provider)
                event.update(status="started", run=run["id"])
        else:
            if plan.line == "portfolio":
                order = actions.FeatureBrief(line="portfolio", project=plan.target, title=plan.title, brief=plan.brief)
            else:
                order = actions.ResearchBrief(line="discovery", project=plan.target, brief=plan.brief)
            result = actions.start_line(order, {"engine": plan.provider, "model": plan.model, "budget": plan.budget})
            event.update(status="completed" if plan.line == "discovery" else "started", run=result["job"])
    except Exception:
        event["status"] = "failed"
        raise
    finally:
        with core.LOCK:
            current = read(file)
            if current and (current.get("last") or {}).get("job") == event["job"]:
                save(file, dict(current, last=event))
    return event
