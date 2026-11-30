"""The terminal scoreboard (spec 6.5b).

The numbers come from the same function as the command center page, so the two always agree.
"""
from __future__ import annotations

import sqlite3
from datetime import date
from typing import List, Optional

from ujf import funnel, settings
from ujf.server import api

_SITES = {"upwork": "Upwork", "ojp": "OnlineJobs"}
_BASIS = {"gross": "gross", "net": "after fees"}


def _money(value: float, currency: str) -> str:
    amount = "{:,}".format(int(round(value)))
    return "$" + amount if currency == "USD" else "%s %s" % (currency, amount)


def _month(iso: Optional[str]) -> str:
    return date.fromisoformat(iso[:10]).strftime("%b %Y") if iso else "unknown"


def _row(label: str, text: str) -> str:
    return "%-12s%s" % (label, text)


def _pace(goal: dict, target: Optional[str], currency: str) -> List[str]:
    if goal["earned"] is None:
        return [_row("Pace", "unknown")]
    if goal["weeks_left"] == 0:
        return [_row("Pace", "goal reached")]
    lines = [_row("Pace", "%s/week   ->  at this pace: %s" % (
        _money(goal["pace"], currency), _month(goal["projected"])))]
    if target and goal["needed"] is not None:
        lines.append(_row("", "Need %s/week to hit %s" % (
            _money(goal["needed"], currency), _month(target))))
    elif target:
        lines.append(_row("", "The target date %s has passed" % _month(target)))
    return lines


def _rate(rate: Optional[float], ladder: list, currency: str) -> str:
    if not rate:
        return "not set"
    text = "%s/hr" % _money(rate, currency) if rate == int(rate) else "%s %s/hr" % (currency, rate)
    higher = sorted(step for step in ladder if step > rate)
    if higher:
        text += " -> next step %s after next new client" % _money(higher[0], currency)
    return text


def _styles(rows: List[dict]) -> List[str]:
    lines = []
    for number, row in enumerate(rows):
        counts = ["%d sent" % row["sent"]]
        if row["opened"] is not None:
            counts.append("%d opened" % row["opened"])
        counts.append("%d replied" % row["replied"])
        lines.append(_row("" if number else "Styles", "%s %s: %s" % (
            _SITES[row["site"]], row["style"], ", ".join(counts))))
    return lines


def _bottleneck(state: dict) -> List[str]:
    stage, fix, counts = state["weakest"], state["fix"], state["funnel_week"]
    if stage is None:
        return [_row("BOTTLENECK", fix["advice"])]
    before = [counts[s] for s in funnel.STAGES[:funnel.STAGES.index(stage)]
              if counts.get(s) is not None]
    return [_row("BOTTLENECK", "%s (%d -> %d)" % (
        fix["headline"].replace("’", "'").rstrip("."), before[-1], counts[stage])),
        _row("FIX", "%s Run %s." % (fix["advice"], fix["command"]))]


def text(conn: sqlite3.Connection, today: date) -> str:
    state = api.state(conn, today)
    s, goal, meters = state["settings"], state["goal"], state["meters"]
    currency = settings.get(conn, "goal_currency")
    sites = " and ".join(_SITES.get(site, site) for site in s["sites_counted"])
    earned = goal["earned"]
    if earned is None:
        have = "unknown (no recent Upwork numbers)"
    else:
        have = _money(earned, currency)
        if goal["amount"]:
            have += "   (%d%%)" % int(100 * earned / goal["amount"])
    lines = [_row("GOAL", "%s on %s (%s)   Earned: %s" % (
        _money(goal["amount"], currency), sites, _BASIS.get(goal["basis"], goal["basis"]), have))]
    lines += _pace(goal, s["goal_target_date"], currency)
    lines.append(_row("This week", " · ".join(
        "%s %s" % (stage, "n/a" if count is None else count)
        for stage, count in ((st, state["funnel_week"].get(st)) for st in funnel.STAGES))))
    plan = state["plan"]
    if plan["weekly_proposals_target"] is not None:
        lines.append(_row("Targets", "%d proposals · %d Connects a week%s" % (
            plan["weekly_proposals_target"], plan["weekly_connects_target"],
            " (starting guess)" if plan["labeled_guess"] else "")))
    used = meters["connects_used"]
    budget = meters["connects_budget"]
    if budget is None:  # the user set no weekly cap
        connects = "unknown (no cap)" if used is None else "%g spent this week (no cap)" % used
    else:
        connects = "unknown" if used is None else "%g of %s budget" % (used, budget)
    lines.append(_row("Connects", connects))
    phase = {1: "1 (first reviews): 0 of 1 done", 2: "2"}.get(meters["phase"], "unknown")
    lines.append(_row("Phase", phase))
    lines.append(_row("Rate", _rate(s["rate"], s["rate_ladder"] or [], currency)))
    lines += _styles(funnel.style_stats(conn))
    lines += _bottleneck(state)
    threshold = settings.get(conn, "freelancer_plus_reminder_at")
    if threshold is not None and earned is not None and earned >= threshold:
        lines.append(_row("REMINDER", "Earned reached %s: reconsider Freelancer Plus."
                          % _money(threshold, currency)))
    return "\n".join(lines)
