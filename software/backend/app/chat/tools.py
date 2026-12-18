"""Chatbot tools. Every tool reads ONLY the logged-in user's data: the user id is bound when the
toolbox is created, never taken from the model's arguments, and tank_group_id arguments are checked
against the user's own groups."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Alert, Device, Household, TankGroup
from ..services import queries as q
from . import knowledge

GROUP_ARG = {"tank_group_id": {"type": "integer",
                               "description": "Optional. Only needed when the user has several tank groups "
                                              "and asks about one of them; omit to get all."}}

TOOL_SPECS: list[dict] = [
    {"name": "get_current_level",
     "description": "Current water level of the user's tanks: fill percentage, litres now, total capacity, "
                    "and the time of the last reading.",
     "parameters": {"type": "object", "properties": dict(GROUP_ARG), "required": []}},
    {"name": "get_forecast",
     "description": "Forecast of how many hours the water will last (hours_to_empty, empty_at), the next "
                    "expected water supply day, and whether the water runs out before that supply.",
     "parameters": {"type": "object", "properties": dict(GROUP_ARG), "required": []}},
    {"name": "get_alerts",
     "description": "The user's alerts (low water, possible leak, overflow / float valve, device offline, "
                    "low battery) with time and message.",
     "parameters": {"type": "object", "properties": {
         "status": {"type": "string", "enum": ["open", "all"], "description": "open (default) or all recent"},
         **GROUP_ARG}, "required": []}},
    {"name": "get_usage_summary",
     "description": "Water used over a period (from level drops; refills ignored): total litres, litres per "
                    "day and per person per day.",
     "parameters": {"type": "object", "properties": {
         "period": {"type": "string", "enum": ["day", "week", "month"],
                    "description": "day = last 24 h, week = last 7 days, month = last 30 days"},
         **GROUP_ARG}, "required": ["period"]}},
    {"name": "get_supply_schedule",
     "description": "Water supply history (detected water days in the last 30 days), whether water is "
                    "arriving now, and the estimated next supply day.",
     "parameters": {"type": "object", "properties": dict(GROUP_ARG), "required": []}},
    {"name": "get_device_status",
     "description": "Status of the Khazzan sensor devices: online (just sent), sleeping (deep sleep between "
                    "sends, next contact due by next_contact_due_by) or offline (overdue), last seen, Wi-Fi signal (RSSI), "
                    "battery voltage.",
     "parameters": {"type": "object", "properties": dict(GROUP_ARG), "required": []}},
    {"name": "search_knowledge_base",
     "description": "Search Khazzan's Arabic guides: tank cleaning and disinfection, float valve problems, "
                    "finding leaks at home, saving water during the week, what each alert means, how the "
                    "forecast works. Use it for any how-to or explanation question.",
     "parameters": {"type": "object", "properties": {
         "query": {"type": "string", "description": "What to look for, in the user's words"}},
         "required": ["query"]}},
]
TOOL_NAMES = {t["name"] for t in TOOL_SPECS}

AR_DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
EN_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class ToolError(Exception):
    pass


class Toolbox:
    def __init__(self, db: Session, user_id: int, lang: str = "ar"):
        self.db, self.user_id, self.lang = db, user_id, lang
        self.tz = ZoneInfo(get_settings().app_timezone)

    # ---------------------------------------------------------------- helpers
    def _groups(self, tank_group_id: int | None = None) -> list[TankGroup]:
        stmt = (select(TankGroup).join(Household).where(Household.owner_user_id == self.user_id)
                .order_by(TankGroup.id))
        groups = list(self.db.execute(stmt).scalars())
        if tank_group_id is not None:
            groups = [g for g in groups if g.id == tank_group_id]
            if not groups:
                raise ToolError("tank_group_id not found among this user's tanks")
        return groups

    def _t(self, dt: datetime | None) -> dict | None:
        """A time as local ISO + weekday names, so the model never has to convert zones itself."""
        if dt is None:
            return None
        loc = dt.astimezone(self.tz)
        return {"local_time": loc.strftime("%Y-%m-%d %H:%M"), "weekday_ar": AR_DAYS[loc.weekday()],
                "weekday_en": EN_DAYS[loc.weekday()]}

    def _label(self, g: TankGroup) -> dict:
        return {"tank_group_id": g.id, "household": g.household.name, "tank_group": g.name}

    def run(self, name: str, args: dict) -> dict:
        if name not in TOOL_NAMES:
            raise ToolError(f"unknown tool {name}")
        args = args or {}
        gid = args.get("tank_group_id")
        if gid is not None and not isinstance(gid, int):
            raise ToolError("tank_group_id must be an integer")
        fn = getattr(self, name)
        return fn(**{k: v for k, v in args.items() if v is not None})

    def _no_tanks(self):
        return {"tanks": [], "note": "The user has no tank groups set up yet."}

    # ---------------------------------------------------------------- tools
    def get_current_level(self, tank_group_id: int | None = None) -> dict:
        out = []
        now = q.utcnow()
        for g in self._groups(tank_group_id):
            r = q.latest_reading(self.db, g, now)
            item = {**self._label(g), "capacity_l": round(g.total_capacity_l)}
            if r is None:
                item["note"] = "no readings yet"
            else:
                item.update(fill_pct=round(r["fill_pct"]), volume_l=round(r["volume_l"]),
                            level_mm=round(r["level_mm"]), last_reading=self._t(r["ts"]),
                            minutes_since_reading=int((now - r["ts"]).total_seconds() // 60))
            out.append(item)
        return {"tanks": out} if out else self._no_tanks()

    def get_forecast(self, tank_group_id: int | None = None) -> dict:
        out = []
        now = q.utcnow()
        for g in self._groups(tank_group_id):
            p = q.latest_prediction(self.db, g.id)
            item = {**self._label(g), "supply_ongoing": q.supply_ongoing(self.db, g.id, now),
                    "next_supply": self._t(q.next_supply_estimate(self.db, g.id, now))}
            if p is None or p.hours_to_empty is None:
                item["note"] = "no forecast yet"
            else:
                left = max(0.0, p.hours_to_empty - (now - p.created_at).total_seconds() / 3600)
                item.update(hours_to_empty=round(left), days_to_empty=round(left / 24, 1),
                            empty_at=self._t(p.created_at + timedelta(hours=p.hours_to_empty)),
                            runs_out_before_supply=p.runs_out_before_supply, model=p.model_name,
                            forecast_made=self._t(p.created_at))
            if item["next_supply"] is None:
                item["next_supply_note"] = "unknown: needs about a week of readings with a water day"
            out.append(item)
        return {"tanks": out} if out else self._no_tanks()

    def get_alerts(self, status: str = "open", tank_group_id: int | None = None) -> dict:
        groups = {g.id: g for g in self._groups(tank_group_id)}
        if not groups:
            return {"alerts": [], "note": "no tanks"}
        stmt = select(Alert).where(Alert.tank_group_id.in_(groups))
        if status != "all":
            stmt = stmt.where(Alert.resolved_at.is_(None))
        else:
            stmt = stmt.where(Alert.created_at >= q.utcnow() - timedelta(days=30))
        rows = self.db.execute(stmt.order_by(Alert.created_at.desc()).limit(15)).scalars().all()
        return {"status": status, "count": len(rows), "alerts": [
            {"type": a.type, "severity": a.severity, "household": groups[a.tank_group_id].household.name,
             "created": self._t(a.created_at), "resolved": self._t(a.resolved_at),
             "message": a.message_en if self.lang == "en" else a.message_ar} for a in rows]}

    def get_usage_summary(self, period: str = "week", tank_group_id: int | None = None) -> dict:
        days = {"day": 1, "week": 7, "month": 30}.get(period)
        if days is None:
            raise ToolError("period must be day, week or month")
        out = []
        for g in self._groups(tank_group_id):
            u = q.usage_summary(self.db, g, days, people=g.household.people_count)
            out.append({**self._label(g), "period": period, "people": g.household.people_count,
                        "used_l": None if u["used_l"] is None else round(u["used_l"]),
                        "per_day_l": None if u["per_day_l"] is None else round(u["per_day_l"]),
                        "per_person_day_l": None if u["per_person_day_l"] is None else round(u["per_person_day_l"]),
                        "hours_with_data": u["hours_with_data"]})
        return {"tanks": out} if out else self._no_tanks()

    def get_supply_schedule(self, tank_group_id: int | None = None) -> dict:
        out = []
        now = q.utcnow()
        for g in self._groups(tank_group_id):
            evs = q.supply_events(self.db, g.id, since=now - timedelta(days=30))
            out.append({**self._label(g), "supply_ongoing": q.supply_ongoing(self.db, g.id, now),
                        "next_supply_estimate": self._t(q.next_supply_estimate(self.db, g.id, now)),
                        "past_supplies_30d": [{"start": self._t(e.start_ts), "end": self._t(e.end_ts),
                                               "source": e.source} for e in evs[-8:]]})
        return {"tanks": out} if out else self._no_tanks()

    def get_device_status(self, tank_group_id: int | None = None) -> dict:
        ids = [g.id for g in self._groups(tank_group_id)]
        devs = self.db.execute(select(Device).where(Device.tank_group_id.in_(ids))).scalars().all() if ids else []
        now = q.utcnow()
        return {"devices": [
            {"device_uid": d.device_uid, "household": d.tank_group.household.name, "link": d.link_type,
             "status": q.device_status(d, now), "online": q.device_online(d, now),
             "next_contact_due_by": self._t(q.device_expected_by(d)), "last_seen": self._t(d.last_seen_at),
             "minutes_since_seen": None if d.last_seen_at is None else int((now - d.last_seen_at).total_seconds() // 60),
             "wifi_rssi_dbm": d.last_rssi, "battery_mv": d.last_battery_mv,
             "battery_low": None if d.last_battery_mv is None else d.last_battery_mv < 3400} for d in devs]}

    def search_knowledge_base(self, query: str = "") -> dict:
        if not isinstance(query, str) or not query.strip():
            raise ToolError("query must be a non-empty string")
        return {"results": knowledge.search(self.db, query[:500], k=3)}
