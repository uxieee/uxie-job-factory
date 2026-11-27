"""Made-up demo data with the approved prototype's numbers. Nothing here is real.

Usage: UJF_HOME=<empty folder> python3 seed_demo.py
The rows are dated relative to today, so the page shows the same figures on any day.
"""
from __future__ import annotations

import math
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ujf import db, ledger, settings, snapshot  # noqa: E402

_BASE = date(2026, 11, 26)  # the prototype's "today"
# (posted, site, job, score, call, cost, status, earned, note, follow up, minutes after post, furthest stage)
_ROWS = [
    ("11-26", "upwork", "GHL automation for dental clinic", 84, "submit_now", 16, "viewed", 0, "Asked about Twilio", "11-28", 14, None),
    ("11-26", "ojp", "GoHighLevel VA, 20 hrs/week", 78, "submit_now", 3, "replied", 0, "Wants a Loom by Friday", "11-29", 38, None),
    ("11-25", "upwork", "n8n and CRM cleanup for a roofing company", 71, "wait", None, None, 0, "Client likely asleep (New York)", "11-26", None, None),
    ("11-25", "upwork", "Zapier to Make migration", 66, "submit_now", 12, "sent", 0, "", "11-27", 120, None),
    ("11-24", "ojp", "Funnel and email automation specialist", 73, "submit_now", 3, "viewed", 0, "Subject line had a code word", "11-27", 25, None),
    ("11-24", "upwork", "Calendly and HubSpot sync", 62, "park", None, None, 0, "Needs HubSpot admin access", "11-30", None, None),
    ("11-23", "upwork", "Claude Code agent for lead intake", 81, "submit_now", 20, "sent", 0, "", None, 9, None),
    ("11-23", "upwork", "Shopify store VA", 40, "skip", None, None, 0, "Not your work", None, None, None),
    ("11-22", "upwork", "Funnel build for a coaching program", 74, "submit_now", 14, "hired", 400, "Delivered, awaiting review", None, 18, None),
    ("11-21", "ojp", "Funnel builder, $400/mo for 40 hrs", 52, "skip", 0, None, 0, "Pay too low for the hours", None, None, None),
    ("11-21", "upwork", "\"Easy $500 a day, WhatsApp me\"", None, "scam", None, None, 0, "Asks to move off Upwork", None, None, None),
    ("11-20", "upwork", "Make.com scenario repair", 69, "submit_now", 10, "viewed", 0, "", None, 260, None),
    ("11-19", "upwork", "GoHighLevel snapshot setup", 70, "submit_now", 12, "dead", 0, "Client hired someone else", None, 75, "replied"),
    ("11-18", "upwork", "Make.com automations, ongoing", 69, "submit_now", 10, "hired", 840, "Ongoing, 6 hrs a week", None, 22, None),
    ("11-15", "ojp", "CRM VA for a real estate team", 64, "submit_now", 3, "dead", 0, "Post closed", None, 400, "sent"),
    ("11-15", "upwork", "Airtable base cleanup", 58, "submit_now", 8, "dead", 0, "No reply after 10 days", None, 600, "viewed"),
]
_TITLES = [
    "GoHighLevel workflow fixes", "Make.com lead routing", "n8n webhook integration", "CRM data cleanup",
    "Zapier automation audit", "Funnel page in GoHighLevel", "Email nurture sequence setup",
    "Calendly and CRM sync", "Airtable to HubSpot migration", "Chatbot for a med spa",
    "Appointment reminders via SMS", "Pipeline setup for a real estate team",
    "Google Sheets reporting automation", "AI receptionist setup", "Stripe to CRM payments sync",
]
_WHY = {
    "submit_now": "Client was active minutes ago and nobody is interviewing yet.\nYour proof matches what the post asks for.\nClient hire rate and spend look healthy.",
    "wait": "The job fits, but the client is likely asleep.\nRe-check \"last viewed\" in the morning before sending.",
    "park": "Possibly good, but one requirement is unclear.\nLook again after you check the access they need.",
    "skip": "Not worth your Connects or Points for this one.",
    "scam": "Asks to move the conversation off the platform.",
}
_NOTES = {"sent": "Never opened", "viewed": "Viewed, no reply", "replied": "Replied, then went quiet",
          "interview": "Interviewed, hired someone else"}
_STAGES = ["sent", "viewed", "replied", "interview", "hired"]


def _rng(seed: int):
    """The prototype's mulberry32 generator, so the older rows match it exactly."""
    mask = 0xFFFFFFFF
    state = [seed & mask]

    def next_value() -> float:
        state[0] = (state[0] + 0x6D2B79F5) & mask
        s = state[0]
        t = ((s ^ (s >> 15)) * (1 | s)) & mask
        t = ((t + (((t ^ (t >> 7)) * (61 | t)) & mask)) & mask) ^ t
        return ((t ^ (t >> 14)) & mask) / 4294967296

    return next_value


def _history() -> list:
    r, out = _rng(42), []
    start = date(2026, 10, 6)
    for week in range(6):
        for _ in range(5 + int(r() * 4)):
            # The prototype's weeks sit 5 days later than 7-day blocks ending today.
            day = start + timedelta(days=week * 7 + int(r() * 6) - 5)
            site = "upwork" if r() < .72 else "ojp"
            score = int(math.floor(48 + r() * 42 + .5))
            minutes = [6, 11, 24, 48, 95, 180, 420, 900][int(r() * 8)]
            viewed = min(.95, .42 + (score - 55) * .012)
            speed = .16 if minutes < 15 else .08 if minutes < 60 else .01 if minutes < 360 else -.02
            reply = max(.02, .03 + (score - 55) * .006 + speed + (.03 if site == "ojp" else 0))
            peak = "sent"
            if r() < viewed:
                peak = "viewed"
                if r() < reply / viewed * 1.6:
                    peak = "replied"
                    if r() < .35:
                        peak = "interview"
            cost = 8 + int(r() * 4) * 2 if site == "upwork" else 3
            title = _TITLES[int(r() * len(_TITLES))]
            out.append((day, site, title, score, "submit_now", cost, "dead", 0, _NOTES[peak], None, minutes, peak))
    return out


def _utc(day: date, minute: int) -> str:
    local = datetime(day.year, day.month, day.day, 9) + timedelta(minutes=minute)
    return local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def seed(conn, today: date) -> None:
    if conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]:
        raise SystemExit("this database already has jobs: the demo only goes into an empty one")
    shift = today - _BASE

    def moved(text: str) -> date:
        return date.fromisoformat("2026-" + text) + shift

    for key, value in {
        "goal_start_date": (date(2026, 10, 6) + shift).isoformat(),
        "goal_target_date": (date(2027, 6, 30) + shift).isoformat(),
        "rate": 20, "rate_ladder": [15, 20, 25, 30], "hours_per_week": 30,
        "search_terms": ["GoHighLevel", "n8n automation", "Make.com", "CRM setup", "Zapier to Make",
                         "AI receptionist", "Claude Code agent"],
    }.items():
        settings.set(conn, key, value)

    rows = [(moved(r[0]),) + r[1:] for r in _ROWS]
    rows += [(r[0] + shift,) + r[1:] for r in _history()]
    for number, (day, site, label, score, call, cost, status, _earned, note, follow, minutes, peak) in enumerate(rows):
        at = _utc(day, number)
        job_id = "demo-%d" % number
        with conn:
            job = conn.execute(
                "INSERT INTO jobs (site, job_id, link, label, call, reasons, score, cost, cost_unit, "
                "minutes_after_post, judged_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (site, job_id, "https://example.test/%s" % job_id, label, call, _WHY.get(call), score, cost,
                 None if cost is None else "connects" if site == "upwork" else "ap", minutes, at)).lastrowid
            if status is None:
                continue
            app = conn.execute(
                "INSERT INTO applications (job_pk, state, subject, text_sent, notes, follow_up, sent_at) "
                "VALUES (?, 'sent', ?, ?, ?, ?, ?)",
                (job, label if site == "ojp" else None,
                 "Hi there,\n\nYou posted \"%s\". I build these automations every week.\n\nLet's talk." % label,
                 note, moved(follow).isoformat() if follow else None, at)).lastrowid
        furthest = peak if status == "dead" else status
        for stage in _STAGES[:_STAGES.index(furthest) + 1]:
            ledger.add_event(conn, app, stage, site, at)
        if status == "dead":
            ledger.add_event(conn, app, "dead", site, at)
        if site == "ojp" and status == "hired":
            with conn:
                conn.execute("UPDATE applications SET earned = ? WHERE id = ?", (_earned, app))

    contracts = [{"contract_id": "demo-contract-%d" % n, "job_id": "demo-%d" % n, "earned_gross": gross,
                  "earned_net": gross * 0.9, "started_at": _utc(moved(_ROWS[n][0]), n)}
                 for n, gross in ((8, 400), (13, 840))]
    weeks = [("10-27", 0), ("11-03", 0), ("11-10", 0), ("11-17", 1240), ("11-24", 0)]
    snapshot.write(conn, {
        "taken_at": datetime.combine(today, datetime.now().time()).astimezone()
        .astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "earnings_total_gross": 1240, "earnings_total_net": 1116,
        "earnings_by_week": [{"week_start": moved(w).isoformat(), "gross": g, "net": g * 0.9} for w, g in weeks],
        "earnings_last_28d_gross": 1240, "earnings_last_28d_net": 1116,
        "connects_balance": 80, "connects_spent_week": 126, "review_ratings": [], "jss": None,
        "ap_balance": 18, "contracts": contracts,
    })


def main() -> int:
    if not os.environ.get("UJF_HOME"):
        print("Set UJF_HOME to an empty folder first, so real data is never touched.")
        return 2
    conn = db.connect()
    try:
        seed(conn, date.today())
    finally:
        conn.close()
    print("demo data written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
