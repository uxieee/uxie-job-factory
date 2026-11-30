"""Job fact sheet and helper score (spec 6.2).

The helper score and its weights are ours, not Molongski's. It only sorts jobs; it never
rejects one. A missing input stays unknown: it is dropped and the weights renormalized.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any, Optional, Union

from ujf import settings

_MIN_KNOWN = 3
_TIERS = {"Less than 5": 1.0, "5 to 10": 0.8, "10 to 15": 0.6, "15 to 20": 0.4,
          "20 to 50": 0.2, "50+": 0.05}
_FRESHNESS = ((60, 1.0), (360, 0.8), (1440, 0.5), (4320, 0.2))  # (under N minutes, value)


# Money and counts as Upwork writes them: "$1,198.34", "400.00", "$30K+".
_MONEY = re.compile(r"\$? ?(?P<number>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?P<k>[Kk])?\+?",
                    re.ASCII)


def _money(text: str) -> Optional[str]:
    """The string as something float() reads, or None."""
    found = _MONEY.fullmatch(text.strip())
    if not found:
        return None
    number = found.group("number").replace(",", "")
    return number + "e3" if found.group("k") else number


def _num(value: Any) -> Optional[float]:
    """A finite number of 0 or more, or None. Numeric and money strings are accepted."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    if isinstance(value, str) and ("$" in value or "," in value or "+" in value
                                   or "k" in value.lower()):
        value = _money(value)
        if value is None:
            return None
    try:
        n = float(value)
    except (ValueError, OverflowError):
        return None
    return n if math.isfinite(n) and n >= 0 else None


def _positive(value: Any) -> Optional[float]:
    n = _num(value)
    return n if n else None


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def _hire_rate(job: dict, user: dict) -> Optional[float]:
    percent = _num(job.get("hire_rate_percent"))
    if percent is None:
        return None
    value = _clamp(percent / 100)
    open_jobs = _num(job.get("open_jobs"))
    return value * 0.8 if open_jobs is not None and open_jobs >= 3 else value


def _spend_per_hire(job: dict, user: dict) -> Optional[float]:
    spent = _num(job.get("total_spent"))
    if spent == 0:
        return 0.5  # new clients are not penalized
    hires = _positive(job.get("total_hires"))
    if spent is None or hires is None:
        return None
    return min(1.0, spent / hires / 1000)


def _avg_rate_paid(job: dict, user: dict) -> Optional[float]:
    paid = _positive(job.get("avg_hourly_paid"))  # 0 means no history, not a low payer
    rate = _positive(user.get("rate"))
    return None if paid is None or rate is None else min(1.0, paid / rate)


def _freshness(job: dict, user: dict) -> Optional[float]:
    minutes = _num(job.get("posted_minutes_ago"))
    if minutes is None:
        return None
    return next((value for under, value in _FRESHNESS if minutes < under), 0.0)


def _competition(job: dict, user: dict) -> Optional[float]:
    tier = job.get("proposals_tier")
    if not isinstance(tier, str) or tier not in _TIERS:
        return None
    interviewing = _num(job.get("interviewing")) or 0
    return max(0.0, _TIERS[tier] - 0.1 * min(interviewing, 3))


def _connects_cost(job: dict, user: dict) -> Optional[float]:
    cost = _num(job.get("connects_cost"))
    budget = _positive(user.get("connects_budget_week"))
    return None if cost is None or budget is None else _clamp(1 - cost / budget)


def _rate_fit(job: dict, user: dict) -> Optional[float]:
    if job.get("budget_type") == "fixed":
        return None  # a fixed price cannot be compared with an hourly rate
    top = _positive(job.get("budget_max"))
    if top is None:
        return None
    if user.get("phase") == 2:
        rate = _positive(user.get("rate"))
        return None if rate is None else min(1.0, top / rate)
    floor = _positive(user.get("rate_floor"))
    if floor is None:
        return None
    return 1.0 if top >= floor else 0.6


_FEATURES = {
    "hire_rate": _hire_rate, "spend_per_hire": _spend_per_hire, "avg_rate_paid": _avg_rate_paid,
    "freshness": _freshness, "competition": _competition, "connects_cost": _connects_cost,
    "rate_fit": _rate_fit,
}


def _n(value: float) -> str:
    return "{:,}".format(int(value)) if value == int(value) else "{:,.2f}".format(value)


def _show(value: Any, prefix: str = "", suffix: str = "") -> str:
    n = _num(value)
    return "unknown" if n is None else prefix + _n(n) + suffix


def _lines(job: dict, user: dict, score: Optional[int], known: int) -> list:
    spent, hires = _num(job.get("total_spent")), _positive(job.get("total_hires"))
    per_hire = _n(round(spent / hires)) if spent is not None and hires else None
    if _num(job.get("total_spent")) == 0:
        per_hire_text = "new client, no spend yet"
    else:
        per_hire_text = "$" + per_hire if per_hire else "unknown"
    tier = job.get("proposals_tier")
    tier = tier if isinstance(tier, str) and tier in _TIERS else "unknown"
    phase = user.get("phase")
    lines = [
        "Client hire rate: %s. Open jobs: %s." % (
            _show(job.get("hire_rate_percent"), suffix="%"), _show(job.get("open_jobs"))),
        "Client spend: %s. Hires: %s. Spend per hire: %s." % (
            _show(job.get("total_spent"), "$"), _show(job.get("total_hires")),
            per_hire_text),
        "Average hourly rate this client paid: %s." % (
            "unknown" if _positive(job.get("avg_hourly_paid")) is None
            else _show(job.get("avg_hourly_paid"), "$")),
        "Posted: %s." % _show(job.get("posted_minutes_ago"), suffix=" minutes ago"),
        "Proposals: %s. Interviewing: %s. Invites sent: %s." % (
            tier, _show(job.get("interviewing")), _show(job.get("invites_sent"))),
        "Cost: %s. Weekly Connects budget: %s." % (
            _show(job.get("connects_cost"), suffix=" Connects"),
            "no cap" if user.get("connects_budget_week") is None
            else _show(user.get("connects_budget_week"))),
        "Client budget: %s to %s. Your floor: %s. Your rate: %s.%s" % (
            _show(job.get("budget_min"), "$"), _show(job.get("budget_max"), "$"),
            _show(user.get("rate_floor"), "$"), _show(user.get("rate"), "$"),
            " Phase %d." % phase if phase in (1, 2) else ""),
    ]
    if score is None:
        lines.append("Helper score: not shown, only %d of %d inputs are known." % (known, len(_FEATURES)))
    else:
        lines.append("Helper score: %d of 100 from %d of %d inputs. The weights are ours, and the "
                     "score never rejects a job." % (score, known, len(_FEATURES)))
    return lines


def sheet(job: dict, user: dict) -> dict:
    """user: {rate, rate_floor, connects_budget_week, phase}, optionally weights (the setting)."""
    weights = user.get("weights") or settings.DEFAULTS["weights"]
    features = {name: func(job, user) for name, func in _FEATURES.items()}
    present = {name: value for name, value in features.items() if value is not None}
    total = sum(weights.get(name, 0) for name in present)
    score = None
    if len(present) >= _MIN_KNOWN and total > 0:
        score = int(round(100 * sum(weights.get(n, 0) * v for n, v in present.items()) / total))
    return {"features": features, "score": score, "known": len(present),
            "lines": _lines(job, user, score, len(present))}


def _strict_number(name: str, value: Any) -> Optional[float]:
    """None or a finite int/float. Strings and bools are refused: the command center shows these
    fields without escaping, so only numbers may be stored."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("%s must be a number or null" % name)
    return value


# What judging notes about a post before any prose. "entry" is the client's own words, quoted,
# so retention removes it after 30 days. "why" (why they care) is in our words and stays.
_READING_KEYS = ("client", "sees_first", "entry", "crowd", "fact", "register")
_READING_OPTIONAL = ("why",)


def _reading_json(value: Any) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("reading must be an object")
    missing = [k for k in _READING_KEYS if k not in value]
    if missing:
        raise ValueError("reading is missing: %s" % ", ".join(missing))
    unknown = sorted(k for k in value if k not in _READING_KEYS + _READING_OPTIONAL)
    if unknown:
        raise ValueError("reading has unknown keys: %s" % ", ".join(unknown))
    blank = sorted(k for k, v in value.items() if not isinstance(v, str) or not v.strip())
    if blank:
        raise ValueError("reading needs text for: %s" % ", ".join(blank))
    return json.dumps(value)


def reading(conn: sqlite3.Connection, job_pk: int) -> Optional[dict]:
    """The stored reading of a job. Its entry is None once the quote has aged out."""
    row = conn.execute("SELECT reading FROM jobs WHERE id = ?", (job_pk,)).fetchone()
    return json.loads(row[0]) if row and row[0] else None


def record(conn: sqlite3.Connection, site: str, job_id: str, link: Optional[str], label: str,
           call: str, reasons: Union[str, list, None], sheet: Optional[dict], bid: Optional[float],
           cost: Optional[int], cost_unit: Optional[str], minutes_after_post: Optional[int],
           upwork_title: Optional[str] = None, upwork_posted_at: Optional[str] = None,
           reading: Optional[dict] = None) -> int:
    """Insert or update the job (site, job_id). Returns jobs.id.

    Missing link, bid, cost, minutes and reading keep the stored values. The two raw Upwork fields are
    replaced together, so raw_saved_at is never newer than a value it covers.
    """
    if isinstance(reasons, (list, tuple)):
        reasons = "\n".join(str(r) for r in reasons)
    elif reasons is not None and not isinstance(reasons, str):
        reasons = json.dumps(reasons)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    has_raw = upwork_title is not None or upwork_posted_at is not None
    score = _strict_number("score", sheet.get("score") if sheet else None)
    known = _strict_number("known", sheet.get("known") if sheet else None)
    bid = _strict_number("bid", bid)
    cost = _strict_number("cost", cost)
    minutes_after_post = _strict_number("minutes_after_post", minutes_after_post)
    noted = _reading_json(reading)
    with conn:
        conn.execute(
            "INSERT INTO jobs (site, job_id) SELECT ?, ? WHERE NOT EXISTS "
            "(SELECT 1 FROM jobs WHERE site = ? AND job_id = ?)", (site, job_id, site, job_id))
        conn.execute(
            "UPDATE jobs SET link = COALESCE(?, link), label = ?, call = ?, reasons = ?, "
            "score = ?, score_inputs_known = ?, bid = COALESCE(?, bid), cost = COALESCE(?, cost), "
            "cost_unit = COALESCE(?, cost_unit), "
            "minutes_after_post = COALESCE(?, minutes_after_post), judged_at = ? "
            "WHERE site = ? AND job_id = ?",
            (link, label, call, reasons, score, known, bid, cost, cost_unit, minutes_after_post,
             now, site, job_id))
        if has_raw:
            conn.execute(
                "UPDATE jobs SET upwork_title = ?, upwork_posted_at = ?, raw_saved_at = ? "
                "WHERE site = ? AND job_id = ?", (upwork_title, upwork_posted_at, now, site, job_id))
        if noted is not None:
            conn.execute(
                "UPDATE jobs SET reading = ?, reading_saved_at = ? "
                "WHERE site = ? AND job_id = ?", (noted, now, site, job_id))
        return conn.execute(
            "SELECT id FROM jobs WHERE site = ? AND job_id = ?", (site, job_id)).fetchone()["id"]
