"""The funnel per spec 6.5. The bottleneck order and advice are ours, not Molongski's."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

STAGES = ["sent", "viewed", "replied", "interview", "hired"]
_EARLY_UNDER = 20
_REAL_RATES_FROM = 20
_VIEW_STAGES = ("viewed", "replied")  # rates that involve views, which OJP does not report

# [ours] stage -> (command, one line of advice, as in the approved prototype)
_FIXES = {
    "viewed": ("/fix-profile", "Check your search words and title."),
    "replied": ("/audit-profile", "Tighten your opener and profile."),
    "interview": ("/check-messages", "Ask their budget, then offer a call."),
    "hired": ("/check-messages", "Confirm the scope before you quote."),
}


def _local_day(at: Optional[str]) -> Optional[date]:
    """The local calendar day of a stored UTC time."""
    try:
        t = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone().date()


def _furthest(conn: sqlite3.Connection, site: Optional[str], first_day: Optional[date] = None,
              last_day: Optional[date] = None) -> List[tuple]:
    """[(site, index of the furthest stage)] per application, optionally within local days."""
    sql = ("SELECT e.application_id AS app, e.stage, e.at, j.site FROM events e "
           "JOIN applications a ON a.id = e.application_id LEFT JOIN jobs j ON j.id = a.job_pk")
    rows = (conn.execute(sql + " WHERE j.site = ?", (site,)) if site else conn.execute(sql))
    best: Dict[int, tuple] = {}
    for row in rows.fetchall():
        if row["stage"] not in STAGES:
            continue
        if first_day is not None:
            day = _local_day(row["at"])
            if day is None or not first_day <= day <= last_day:
                continue
        index = STAGES.index(row["stage"])
        if row["app"] not in best or index > best[row["app"]][1]:
            best[row["app"]] = (row["site"], index)
    return list(best.values())


def _reached(apps: List[tuple], stage: str) -> int:
    return sum(1 for _, index in apps if index >= STAGES.index(stage))


def style_stats(conn: sqlite3.Connection) -> List[dict]:
    """All-time results of sent applications by site and writing style, always four rows.

    A reply counts as opened too. OnlineJobs reports no opens, so there it is None.
    Letters with no recorded style (imported history) are left out.
    """
    furthest: Dict[int, int] = {}
    keys: Dict[int, tuple] = {}
    for row in conn.execute(
            "SELECT a.id, j.site, a.style, e.stage FROM applications a "
            "JOIN jobs j ON j.id = a.job_pk LEFT JOIN events e ON e.application_id = a.id "
            "WHERE a.state = 'sent' AND a.style IS NOT NULL"):
        keys[row["id"]] = (row["site"], row["style"])
        index = STAGES.index(row["stage"]) if row["stage"] in STAGES else 0
        furthest[row["id"]] = max(index, furthest.get(row["id"], 0))
    out = []
    for site in ("upwork", "ojp"):
        for style in ("A", "B"):
            reached = [furthest[i] for i, key in keys.items() if key == (site, style)]
            count = lambda stage: sum(1 for index in reached if index >= STAGES.index(stage))
            out.append({"site": site, "style": style, "sent": len(reached),
                        "opened": None if site == "ojp" else count("viewed"),
                        "replied": count("replied")})
    return out


def week_counts(conn: sqlite3.Connection, today: date, site: Optional[str] = None) -> dict:
    """Cumulative counts over the 7 local days ending today. OJP has no viewed (None)."""
    apps = _furthest(conn, site, today - timedelta(days=6), today)
    counts = {stage: _reached(apps, stage) for stage in STAGES}
    if site == "ojp":
        counts["viewed"] = None
    return counts


def weakest(counts: dict) -> Optional[str]:
    """The stage converting worst from the one before it. Zero bases are skipped."""
    worst, worst_rate, base = None, None, None
    for stage in STAGES:
        count = counts.get(stage)
        if count is None:
            continue
        if base:
            rate = count / base
            if worst_rate is None or rate < worst_rate:
                worst, worst_rate = stage, rate
        base = count
    return worst


def _conversion(conn: sqlite3.Connection, stage: str, site: Optional[str]) -> Optional[float]:
    index = STAGES.index(stage)
    if index == 0 or (site == "ojp" and stage == "viewed"):
        return None
    apps = _furthest(conn, site)
    previous = STAGES[index - 1]
    if site == "ojp" and previous == "viewed":
        previous = "sent"
    elif site is None and stage in _VIEW_STAGES:
        apps = [a for a in apps if a[0] != "ojp"]
    base = _reached(apps, previous)
    return _reached(apps, stage) / base if base else None


def usual_rate(conn: sqlite3.Connection, stage: str, site: Optional[str] = None) -> Optional[int]:
    """All-time percentage reaching stage from the one before it, or None with no base."""
    rate = _conversion(conn, stage, site)
    return None if rate is None else int(round(rate * 100))


def real_rates(conn: sqlite3.Connection) -> Optional[dict]:
    """The user's own rates for goal.plan, once 20 applications exist. Otherwise None."""
    apps = _furthest(conn, None)
    sent = _reached(apps, "sent")
    if sent < _REAL_RATES_FROM:
        return None
    cost = conn.execute(
        "SELECT AVG(j.cost) AS c FROM applications a JOIN jobs j ON j.id = a.job_pk "
        "WHERE j.cost_unit = 'connects' AND a.state = 'sent'").fetchone()["c"]
    return {
        "viewed": _conversion(conn, "viewed", None),
        "replied": _reached(apps, "replied") / sent,  # of sent, like the starting guess
        "interview": _conversion(conn, "interview", None),
        "hired": _conversion(conn, "hired", None),
        "connects_per_proposal": cost,
    }


def bottleneck(counts: dict) -> dict:
    stage = weakest(counts)
    if stage is None:
        return {"stage": None, "fix_command": None,
                "line": "Not enough applications this week to name a weak step."}
    command, line = _FIXES[stage]
    return {"stage": stage, "fix_command": command, "line": line}


def early(groups: List[int]) -> bool:
    """True while any group has fewer than 20 applications (or there are none)."""
    return not groups or any(n < _EARLY_UNDER for n in groups)
