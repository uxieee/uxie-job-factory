"""Goal math (spec 6.5, 6.5b). The ladder step, starting rates and targets are ours."""
from __future__ import annotations

import math
import sqlite3
from datetime import date, timedelta
from typing import List, Optional

from ujf import settings, snapshot

# [ours] Starting funnel guesses, used until the user has 20 applications.
# replied is a share of sent; interview of replied; hired of interviews.
GUESSES = {"viewed": 0.6, "replied": 0.15, "interview": 0.5, "hired": 0.3,
           "connects_per_proposal": 16}
_HOURS_PER_CLIENT = 100  # [ours] hours worked for a client before the next rate step
_PHASE_TWO_RATING = 4.5  # [ours]


def _day(value) -> Optional[date]:
    return date.fromisoformat(str(value)[:10]) if value else None


def summary(earned: float, earnings_last_28d: float, s: dict, today: date) -> dict:
    """Where the goal stands. Dates in s are ISO strings; projected is returned as one."""
    amount = s["goal_amount"]
    start, target = _day(s.get("goal_start_date")), _day(s.get("goal_target_date"))
    remaining = max(0, amount - earned)
    pace = earnings_last_28d / 4

    if remaining == 0:
        weeks_left = 0
    else:
        weeks_left = math.ceil(remaining / pace) if pace > 0 else None
    projected = None
    if weeks_left is not None:
        try:
            projected = today + timedelta(weeks=weeks_left)
        except OverflowError:
            pass

    weeks_to_target = needed = should = short = behind = None
    if target is not None:
        weeks_to_target = max(0, math.ceil((target - today).days / 7))
        if remaining == 0:
            needed = 0
        elif weeks_to_target:
            needed = math.ceil(remaining / weeks_to_target)
        if projected is not None:
            behind = int(round((projected - target).days / 7))
        if start is not None:
            span = (target - start).days
            share = (today - start).days / span if span > 0 else 1.0
            should = int(round(amount * min(1.0, max(0.0, share)), -2))
            short = max(0, should - earned)

    return {"pace": pace, "weeks_left": weeks_left,
            "projected": projected.isoformat() if projected else None,
            "weeks_to_target": weeks_to_target, "needed": needed,
            "should_by_today": should, "short": short, "behind_weeks": behind}


def phase(review_ratings: List[float]) -> int:
    """2 if any of these client reviews is 4.5 or more, else 1."""
    return 2 if any(r is not None and r >= _PHASE_TWO_RATING for r in review_ratings) else 1


def current_phase(conn: sqlite3.Connection) -> int:
    """2 once the user has said so (D6), else from the latest snapshot's review ratings."""
    if settings.get(conn, "phase_two_since"):
        return 2
    snap = snapshot.latest(conn)
    return phase((snap or {}).get("review_ratings") or [])


def _hours_needed(amount: float, rate: float, ladder: List[float]) -> int:
    rates = [rate] + sorted(r for r in ladder if r > rate)
    hours, remaining = 0.0, float(amount)
    for step in rates[:-1]:
        if remaining <= step * _HOURS_PER_CLIENT:
            return math.ceil(hours + remaining / step)
        remaining -= step * _HOURS_PER_CLIENT
        hours += _HOURS_PER_CLIENT
    return math.ceil(hours + remaining / rates[-1])


def plan(goal_amount: float, rate: Optional[float], rate_ladder: List[float],
         hours_per_week: Optional[float], rates: Optional[dict]) -> dict:
    """Weekly targets. rates (fractions, same keys as GUESSES) are the user's real ones."""
    used, labeled_guess = {}, False
    for key, guess in GUESSES.items():
        real = (rates or {}).get(key)
        if real and real > 0:
            used[key] = real
        else:
            used[key] = guess
            # viewed is not part of the target chain, so it alone does not make a guess.
            labeled_guess = labeled_guess or key != "viewed" or rates is None

    hours = _hours_needed(goal_amount, rate, rate_ladder or []) if rate and rate > 0 else None
    hires = proposals = connects = None
    if hours and hours_per_week and hours_per_week > 0:
        weekly_hires = hours_per_week / _HOURS_PER_CLIENT  # [ours] one client per 100 hours
        sent_per_hire = 1 / (used["replied"] * used["interview"] * used["hired"])
        hires = round(weekly_hires, 2)
        proposals = math.ceil(round(weekly_hires * sent_per_hire, 6))
        connects = math.ceil(round(proposals * used["connects_per_proposal"], 6))
    return {"hours_needed": hours, "weekly_hires_target": hires,
            "weekly_proposals_target": proposals, "weekly_connects_target": connects,
            "labeled_guess": labeled_guess}
