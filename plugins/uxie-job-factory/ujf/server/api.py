"""State and edits for the command center page.

The page never changes ids, scores, calls or sent text, and Upwork status and money
only ever come from Upwork. Insight title rules are copied from the approved prototype.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from ujf import funnel, goal, ledger, settings, snapshot

_AP_MAX = 60
_MAX_TEXT = 2000
_STATE_SETTINGS = ("goal_currency", "goal_start_date")  # shown, not editable
_GOAL_KEYS = ("pace", "weeks_left", "projected", "weeks_to_target", "needed",
              "should_by_today", "short", "behind_weeks")
_STAGE_NAMES = {"sent": "Sent", "viewed": "Viewed", "replied": "Replied",
                "interview": "Interview", "hired": "Hired"}
_OJP_STATUSES = ("Sent", "Replied", "Interview", "Hired", "Dead")
_SAVED_CALLS = ("wait", "park", "submit_now")
_ROW_FIELDS = ("date", "site", "label", "link", "score", "call", "cost", "cost_unit", "status",
               "earned", "running_balance", "notes", "follow_up", "minutes_after_post")
_HEADLINES = {  # from the approved prototype
    "viewed": "Clients aren’t opening your proposals.",
    "replied": "Clients view you, then go quiet.",
    "interview": "Replies aren’t turning into calls.",
    "hired": "Interviews aren’t turning into hires.",
}
_SCORE_BANDS = (("Under 60", "Weak", None, 60), ("60 to 69", "Fair", 60, 70),
                ("70 to 79", "Good", 70, 80), ("80 and up", "Strong", 80, None))
_SPEED_BANDS = (("Under 15 min", None, None, 15), ("15 to 60 min", None, 15, 60),
                ("1 to 6 hours", None, 60, 360), ("6 hours+", None, 360, None))


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _local_day(at: Optional[str]) -> Optional[date]:
    try:
        t = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone().date()


def percent(part: float, whole: float) -> int:
    """Rounded half up, as the prototype's Math.round does. 0 when there is no base."""
    return int(math.floor(part * 100 / whole + 0.5)) if whole else 0


# -- insight titles (finding style, spec 6.5c) --------------------------------
def week_title(first: int, last: int) -> str:
    if last - first >= 3:
        return "Replies are climbing"
    if first - last >= 3:
        return "Replies are slipping"
    return "Replies are holding steady"


def score_title(lowest: int, highest: int) -> str:
    if highest <= lowest:
        return "Scores are not predicting replies yet"
    if highest - lowest >= 10:
        return "Higher scores get more replies"
    return "Higher scores get slightly more replies"


def speed_title(rates: List[int], average: int) -> str:
    if max(rates) - min(rates) < 8:
        return "Speed makes little difference yet"
    if rates[0] > average and all(r < average for r in rates[1:]):
        return "Apply within 15 minutes"
    if rates[0] > average and rates[1] > average and rates[2] < average and rates[3] < average:
        return "Apply within an hour"
    return "Faster applications get more replies"


def site_title(upwork: int, ojp: int) -> str:
    if abs(ojp - upwork) < 8:
        return "Both sites reply about the same"
    return ("OnlineJobs" if ojp > upwork else "Upwork") + " replies more often"


# -- rows ---------------------------------------------------------------------
def _status(state: str, call: Optional[str], stages: Dict[str, str], peak: Optional[str]) -> str:
    if "hired" in stages:
        return "Hired"
    if "dead" in stages:
        return "Dead"
    if peak:
        return peak
    if state == "sent":
        return "Sent"
    if state in ("approved", "unknown"):
        return "Unconfirmed"  # it may have gone out: never call it "Not sent"
    if state == "drafted" and call in _SAVED_CALLS:
        return "Saved"
    return "Not sent"


def _peak(stages: Dict[str, str]) -> Optional[str]:
    reached = [s for s in funnel.STAGES if s in stages]
    return _STAGE_NAMES[reached[-1]] if reached else None


def _web_link(link: Optional[str]) -> Optional[str]:
    return link if link and re.match(r"https?://", link, re.IGNORECASE) else None


def _contract_money(app: sqlite3.Row, contracts: list, key: str) -> Optional[float]:
    amounts, seen = [], set()
    for c in contracts:
        mine = (app["contract_id"] is not None and c.get("contract_id") == app["contract_id"]) \
            or c.get("application_id") == app["id"]
        if mine and c.get("contract_id") not in seen and c.get(key) is not None:
            seen.add(c.get("contract_id"))
            amounts.append(c[key])
    return sum(amounts) if amounts else None


def _job_fields(job: sqlite3.Row) -> dict:
    return {"site": job["site"], "label": job["label"], "link": _web_link(job["link"]),
            "score": job["score"], "call": job["call"], "reasons": job["reasons"],
            "cost": job["cost"], "cost_unit": job["cost_unit"],
            "minutes_after_post": job["minutes_after_post"]}


def _rows(conn: sqlite3.Connection, snap: Optional[dict], basis: str) -> List[dict]:
    events: Dict[int, list] = {}
    for e in conn.execute("SELECT application_id, stage, source, at FROM events ORDER BY at, id"):
        events.setdefault(e["application_id"], []).append(e)

    rows = []
    apps = conn.execute(
        "SELECT a.id, a.state, a.subject, a.text_sent, a.notes, a.follow_up, a.earned, "
        "a.contract_id, a.approved_at, a.sent_at, j.site, j.label, j.link, j.score, j.call, "
        "j.reasons, j.cost, j.cost_unit, j.minutes_after_post, j.judged_at "
        "FROM applications a JOIN jobs j ON j.id = a.job_pk").fetchall()
    for a in apps:
        history = events.get(a["id"], [])
        stages = {e["stage"]: e["source"] for e in history}
        peak = _peak(stages)
        if a["site"] == "ojp":
            earned = a["earned"]
            editable = {"notes", "follow_up"} | ({"status", "earned"} if a["state"] == "sent" else set())
        else:
            earned = _contract_money(a, snap["contracts"], "earned_" + basis) if snap else None
            editable = {"notes", "follow_up"}
        day = _local_day(a["sent_at"] or a["judged_at"] or a["approved_at"])
        row = _job_fields(a)
        row.update({
            "id": a["id"], "order": (day or date.min, str(a["judged_at"] or ""), 1, a["id"]),
            "date": day.isoformat() if day else None,
            "status": _status(a["state"], a["call"], stages, peak), "peak": peak,
            "earned": earned, "notes": a["notes"], "follow_up": a["follow_up"],
            "subject": a["subject"], "text_sent": a["text_sent"] if a["state"] != "drafted" else None,
            "history": [{"stage": e["stage"], "source": e["source"], "at": e["at"]} for e in history],
            "readonly_fields": [f for f in _ROW_FIELDS if f not in editable],
        })
        rows.append(row)

    # Judged jobs that never became an application: shown, never editable.
    for j in conn.execute(
            "SELECT * FROM jobs j WHERE j.call IS NOT NULL AND NOT EXISTS "
            "(SELECT 1 FROM applications a WHERE a.job_pk = j.id)").fetchall():
        day = _local_day(j["judged_at"])
        row = _job_fields(j)
        row.update({
            "id": "job:%d" % j["id"], "order": (day or date.min, str(j["judged_at"] or ""), 0, j["id"]),
            "date": day.isoformat() if day else None,
            "status": "Saved" if j["call"] in _SAVED_CALLS else "Not sent", "peak": None,
            "earned": None, "notes": None, "follow_up": None, "subject": None, "text_sent": None,
            "history": [], "readonly_fields": list(_ROW_FIELDS),
        })
        rows.append(row)

    rows.sort(key=lambda r: r.pop("order"))
    running = 0.0
    for row in rows:
        running += row["earned"] or 0
        unknown = snap is None and row["site"] == "upwork"
        row["running_balance"] = None if unknown else round(running, 2)
        row["posted_stamp"] = row["status"] == "Hired" and bool(row["earned"])
    rows.reverse()  # newest first
    return rows


# -- goal ---------------------------------------------------------------------
def _ojp_typed_since(conn: sqlite3.Connection, first_day: date) -> float:
    """OJP money has no pay date, so recent pay is what was typed in since first_day."""
    total = 0.0
    for e in conn.execute("SELECT old, new, at FROM edits WHERE tbl = 'applications' AND field = 'earned'"):
        day = _local_day(e["at"])
        if day is not None and day >= first_day:
            total += float(e["new"] or 0) - float(e["old"] or 0)
    return max(0.0, total)


def _goal(conn: sqlite3.Connection, today: date, snap: Optional[dict], s: dict) -> dict:
    basis, sites = s["goal_basis"], s["sites_counted"]
    earned, recent = 0.0, 0.0
    if "upwork" in sites:
        total = snap.get("earnings_total_" + basis) if snap else None
        if total is None:
            earned = None  # unknown, never shown as zero
        else:
            earned += total
            recent += snap.get("earnings_last_28d_" + basis) or 0
    if earned is not None and "ojp" in sites:
        earned += conn.execute(
            "SELECT COALESCE(SUM(a.earned), 0) FROM applications a JOIN jobs j ON j.id = a.job_pk "
            "WHERE j.site = 'ojp'").fetchone()[0]
        recent += _ojp_typed_since(conn, today - timedelta(days=27))
    if earned is None:
        result: dict = {key: None for key in _GOAL_KEYS}
    else:
        result = goal.summary(earned, recent, s, today)
    result.update({"earned": earned, "basis": basis, "amount": s["goal_amount"]})
    return result


def _fix(counts: dict, stage: Optional[str], usual: Optional[int]) -> dict:
    advice = funnel.bottleneck(counts)
    rate = None
    if stage is not None:
        before = [counts[s] for s in funnel.STAGES[:funnel.STAGES.index(stage)] if counts.get(s) is not None]
        rate = percent(counts[stage], before[-1]) if before else None
    return {"headline": _HEADLINES.get(stage), "rate_week": rate, "usual": usual,
            "advice": advice["line"], "command": advice["fix_command"]}


# -- insights -----------------------------------------------------------------
def _reached(row: dict, stage: str) -> bool:
    peak = row["peak"]
    return peak is not None and funnel.STAGES.index(peak.lower()) >= funnel.STAGES.index(stage)


def _group(rows: List[dict]) -> dict:
    replied = sum(1 for r in rows if _reached(r, "replied"))
    return {"sent": len(rows), "replied": replied, "rate": percent(replied, len(rows))}


def _bands(sent: List[dict], key: str, bands) -> List[dict]:
    out = []
    for label, word, low, high in bands:
        members = [r for r in sent if r[key] is not None
                   and (low is None or r[key] >= low) and (high is None or r[key] < high)]
        out.append(dict(_group(members), label=label, word=word))
    return out


def _insights(rows: List[dict], today: date) -> dict:
    sent = [r for r in rows if r["peak"] is not None]
    overall = _group(sent)
    average = overall["rate"]

    upwork = [r for r in sent if r["site"] == "upwork"]
    connects = sum(r["cost"] or 0 for r in upwork if r["cost_unit"] == "connects")
    replies = sum(1 for r in upwork if _reached(r, "replied"))
    hires = sum(1 for r in upwork if r["status"] == "Hired")
    money = round(sum(r["earned"] or 0 for r in rows if r["site"] == "upwork"), 2)
    figures = {
        "reply_rate": average, "replied": overall["replied"], "sent": overall["sent"],
        "connects_spent": connects, "upwork_replies": replies, "upwork_hires": hires,
        "connects_per_reply": int(math.floor(connects / replies + 0.5)) if replies else None,
        "connects_per_hire": int(math.floor(connects / hires + 0.5)) if hires else None,
        "earned": money, "earned_per_connect": round(money / connects, 2) if connects else None,
    }

    # Eight 7-day blocks of local days, the last one ending today.
    weeks = []
    for back in range(7, -1, -1):
        start = today - timedelta(days=6 + 7 * back)
        first, last = start.isoformat(), (start + timedelta(days=6)).isoformat()
        members = [r for r in sent if r["date"] and first <= r["date"] <= last]
        weeks.append(dict(_group(members), week_start=first))

    def combined(part: List[dict]) -> Tuple[int, int]:
        n = sum(w["sent"] for w in part)
        return percent(sum(w["replied"] for w in part), n), n

    (first_rate, first_n), (last_rate, last_n) = combined(weeks[:3]), combined(weeks[-3:])
    comparable = first_n and last_n  # no trend out of an empty period
    week = {"rows": weeks, "first_rate": first_rate, "last_rate": last_rate,
            "title": week_title(first_rate, last_rate) if comparable else week_title(0, 0)}

    by_score = _bands(sent, "score", _SCORE_BANDS)
    by_speed = _bands(sent, "minutes_after_post", _SPEED_BANDS)

    sides = {site: [r for r in sent if r["site"] == site] for site in ("upwork", "ojp")}
    steps = []
    for step, stage in (("Viewed", "viewed"), ("Replied", "replied"), ("Interviewed", "interview")):
        entry: Dict[str, Any] = {"step": step}
        for site, members in sides.items():
            count = sum(1 for r in members if _reached(r, stage))
            if site == "ojp" and stage == "viewed":  # OnlineJobs does not report views
                entry[site] = {"sent": len(members), "count": None, "rate": None}
            else:
                entry[site] = {"sent": len(members), "count": count, "rate": percent(count, len(members))}
        steps.append(entry)

    return {
        "figures": figures,
        "week": week,
        "score_bands": {"rows": by_score, "average": average,
                        "title": score_title(by_score[0]["rate"], by_score[-1]["rate"])},
        "speed_bands": {"rows": by_speed, "average": average,
                        "title": speed_title([b["rate"] for b in by_speed], average)},
        "sites": {"rows": steps,
                  "title": site_title(steps[1]["upwork"]["rate"], steps[1]["ojp"]["rate"])},
        "early": {
            "week": funnel.early([w["sent"] for w in weeks]),
            "score_bands": funnel.early([b["sent"] for b in by_score]),
            "speed_bands": funnel.early([b["sent"] for b in by_speed]),
            "sites": funnel.early([len(m) for m in sides.values()]),
        },
    }


def state(conn: sqlite3.Connection, today: date) -> dict:
    keys = sorted(settings.EDITABLE_FROM_PAGE) + list(_STATE_SETTINGS)
    s = {key: settings.get(conn, key) for key in keys}
    snap = snapshot.latest(conn)  # None: nothing pulled yet, or it aged out
    basis = s["goal_basis"]

    counts = funnel.week_counts(conn, today)
    stage = funnel.weakest(counts)
    usual = funnel.usual_rate(conn, stage) if stage else None

    meters = {
        "connects_used": snap.get("connects_spent_week") if snap else None,
        "connects_budget": s["connects_budget_week"],
        "ap_balance": snap.get("ap_balance") if snap else None,
        "ap_max": _AP_MAX,
        # None until there is something to go on: a snapshot, or the user's own answer (D6).
        "phase": goal.current_phase(conn) if snap or s.get("phase_two_since") else None,
        "rate": s["rate"],
        "rate_ladder": s["rate_ladder"],
    }
    rows = _rows(conn, snap, basis)
    return {
        "settings": s,
        "snapshot_taken_at": snap["taken_at"] if snap else None,
        "goal": _goal(conn, today, snap, s),
        "plan": goal.plan(s["goal_amount"], s["rate"], s["rate_ladder"], s["hours_per_week"],
                          funnel.real_rates(conn)),
        "funnel_week": counts,
        "weakest": stage,
        "usual_rate": usual,
        "fix": _fix(counts, stage, usual),
        "meters": meters,
        "rows": rows,
        "earnings_by_week": [dict(w, earned=w.get(basis)) for w in snap["earnings_by_week"]] if snap else [],
        "unlinked_contracts": [
            {"contract_id": c["contract_id"], "earned": c.get("earned_" + basis)}
            for c in snapshot.unlinked_contracts(snap)] if snap else [],
        "insights": _insights(rows, today),
        "styles": funnel.style_stats(conn),
    }


# -- edits --------------------------------------------------------------------
class _Rejected(ValueError):
    pass


def _is_amount(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return 0 <= value <= 1e12  # also rejects nan and inf


def _is_date(value: Any) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _log(conn: sqlite3.Connection, table: str, row_id: Optional[int], field: str,
         old: Any, new: Any) -> None:
    def text(v: Any) -> Optional[str]:
        return None if v is None else v if isinstance(v, str) else json.dumps(v)

    conn.execute("INSERT INTO edits (tbl, row_id, field, old, new, at) VALUES (?,?,?,?,?,?)",
                 (table, row_id, field, text(old), text(new), _now()))


def _set_ojp_status(conn: sqlite3.Connection, app_id: int, status: str) -> str:
    """Manual entry wins on OnlineJobs, so a correction may also move the status back."""
    stages = {r["stage"]: r["source"] for r in conn.execute(
        "SELECT stage, source FROM events WHERE application_id = ?", (app_id,))}
    old = _status("sent", None, stages, _peak(stages))
    new = status.lower()
    if new != "dead":
        drop = funnel.STAGES[funnel.STAGES.index(new) + 1:] + ["dead"]
        conn.execute("DELETE FROM events WHERE application_id = ? AND stage IN (%s)"
                     % ",".join("?" * len(drop)), [app_id] + drop)
    elif "hired" in stages:  # a hire that ended is no longer shown as hired
        conn.execute("DELETE FROM events WHERE application_id = ? AND stage = 'hired'", (app_id,))
    ledger._insert_event(conn, app_id, new, "user", _now())  # stays inside this transaction
    return old


def _apply_edit(conn: sqlite3.Connection, app_id: int, field: str, value: Any) -> None:
    app = conn.execute(
        "SELECT a.state, a.notes, a.follow_up, a.earned, j.site FROM applications a "
        "JOIN jobs j ON j.id = a.job_pk WHERE a.id = ?", (app_id,)).fetchone()
    if app is None:
        raise _Rejected("no such application")

    if field == "notes":
        if not isinstance(value, str) or len(value) > _MAX_TEXT:
            raise _Rejected("notes must be text up to %d characters" % _MAX_TEXT)
        conn.execute("UPDATE applications SET notes = ? WHERE id = ?", (value, app_id))
        _log(conn, "applications", app_id, field, app["notes"], value)
    elif field == "follow_up":
        if value not in (None, "") and not _is_date(value):
            raise _Rejected("follow_up must be a date")
        value = value or None
        conn.execute("UPDATE applications SET follow_up = ? WHERE id = ?", (value, app_id))
        _log(conn, "applications", app_id, field, app["follow_up"], value)
    elif app["site"] == "upwork" and field == "interview_mark":
        if value is not True or app["state"] != "sent":
            raise _Rejected("only a sent Upwork application can be marked as interviewed")
        ledger._insert_event(conn, app_id, "interview", "user", _now())
        _log(conn, "applications", app_id, field, None, True)
    elif app["site"] == "ojp" and field in ("status", "earned"):
        if app["state"] != "sent":
            raise _Rejected("only a sent application has a status or earnings")
        if field == "status":
            if not isinstance(value, str) or value not in _OJP_STATUSES:
                raise _Rejected("unknown status")
            _log(conn, "applications", app_id, field, _set_ojp_status(conn, app_id, value), value)
        else:
            if value not in (None, "") and not _is_amount(value):
                raise _Rejected("earned must be a number of zero or more")
            value = None if value == "" else value
            conn.execute("UPDATE applications SET earned = ? WHERE id = ?", (value, app_id))
            _log(conn, "applications", app_id, field, app["earned"], value)
    else:
        raise _Rejected("that field cannot be edited here")


def edit(conn: sqlite3.Connection, body: dict) -> Tuple[int, dict]:
    """Body: {"id": application id, "field": name, "value": new value}."""
    if not isinstance(body, dict) or set(body) != {"id", "field", "value"}:
        return 400, {"error": "expected id, field and value"}
    app_id, field = body["id"], body["field"]
    if type(app_id) is not int or not 0 < app_id < 2 ** 63 or not isinstance(field, str):
        return 400, {"error": "this row cannot be edited"}
    try:
        with conn:
            # Take the write lock first, so the read below cannot go stale under a CLI write.
            conn.execute("BEGIN IMMEDIATE")
            _apply_edit(conn, app_id, field, body["value"])
    except _Rejected as e:
        return 400, {"error": str(e)}
    return 200, {"ok": True}


def _number_over_zero(value: Any) -> bool:
    return _is_amount(value) and value > 0


_SETTING_CHECKS = {
    "goal_amount": _number_over_zero,
    "goal_target_date": lambda v: v is None or _is_date(v),
    "phase_two_since": lambda v: v is None or _is_date(v),
    "goal_basis": lambda v: v in ("gross", "net"),
    "sites_counted": lambda v: isinstance(v, list) and bool(v) and all(x in ("upwork", "ojp") for x in v),
    "rate": lambda v: v is None or _number_over_zero(v),
    "rate_ladder": lambda v: isinstance(v, list) and len(v) <= 20 and all(map(_number_over_zero, v)),
    "hours_per_week": lambda v: v is None or (_number_over_zero(v) and v <= 168),
    "connects_budget_week": lambda v: v is None or (type(v) is int and 0 <= v <= 100000),  # None: no cap
    "ap_policy": lambda v: type(v) is int and 1 <= v <= _AP_MAX,
    "search_terms": lambda v: isinstance(v, list) and len(v) <= 100
    and all(isinstance(x, str) and x.strip() and len(x) <= 100 for x in v),
}


def save_setting(conn: sqlite3.Connection, body: dict) -> Tuple[int, dict]:
    """Body: {"key": name, "value": new value}. Only the Settings page's keys."""
    if not isinstance(body, dict) or set(body) != {"key", "value"}:
        return 400, {"error": "expected key and value"}
    key, value = body["key"], body["value"]
    if not isinstance(key, str) or key not in settings.EDITABLE_FROM_PAGE:
        return 400, {"error": "that setting cannot be changed here"}
    if not _SETTING_CHECKS[key](value):
        return 400, {"error": "that value is not valid"}
    old = settings.get(conn, key)
    settings.set(conn, key, value)
    with conn:
        _log(conn, "settings", None, key, old, value)
    return 200, {"ok": True}
