"""One-time import of past applications (spec section 8).

read_* only read files, plan() writes nothing, apply() writes one all-or-nothing batch.
Every input row ends up in "to_import" or "unmappable".
"""
from __future__ import annotations

import json
import posixpath
import re
import sqlite3
import zipfile
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit
from xml.etree import ElementTree

_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_PKG_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"

_UNREADABLE = "_unreadable"
_NOT_SENT = {"skipped", "not sent", "not applied", "draft", "drafted"}
_PLAIN = {"applied", "sent", "submitted", "pending", "no response yet"}
# Whole values only: matching inside text would read "not hired" as hired.
_STAGE_WORDS = {
    "viewed": "viewed", "seen": "viewed",
    "replied": "replied", "reply": "replied", "responded": "replied",
    "interview": "interview", "interviewing": "interview",
    "hired": "hired",
    "rejected": "dead", "declined": "dead", "closed": "dead", "dead": "dead",
}


def read_jsonl(path) -> List[dict]:
    rows = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                row = None
            rows.append(row if isinstance(row, dict) else {_UNREADABLE: line.strip()})
    return rows


def _xml(archive: zipfile.ZipFile, name: str):
    return ElementTree.fromstring(archive.read(name))


def _rels(archive: zipfile.ZipFile, part: str) -> Dict[str, str]:
    folder, base = posixpath.split(part)
    name = posixpath.join(folder, "_rels", base + ".rels")
    if name not in archive.namelist():
        return {}
    return {r.get("Id"): r.get("Target") for r in _xml(archive, name).iter(_PKG_REL)}


def _text(node) -> str:
    # Plain or rich text; phonetic hints (rPh) are not part of the value.
    parts = [t.text or "" for t in node.findall(_MAIN + "t")]
    parts += [t.text or "" for t in node.findall(_MAIN + "r/" + _MAIN + "t")]
    return "".join(parts)


def _column(ref: str) -> int:
    number = 0
    for char in re.match(r"[A-Z]+", ref).group(0):
        number = number * 26 + ord(char) - ord("A") + 1
    return number


def _value(cell, shared: List[str]) -> Any:
    kind = cell.get("t", "n")
    if kind == "inlineStr":
        node = cell.find(_MAIN + "is")
        return _text(node) if node is not None else None
    raw = cell.findtext(_MAIN + "v")
    if raw is None or kind == "e":
        return None
    if kind == "s":
        return shared[int(raw)]
    if kind == "str":
        return raw
    if kind == "b":
        return raw == "1"
    number = float(raw)
    return int(number) if number.is_integer() else number


def read_xlsx(path, sheet: Optional[str] = None) -> List[dict]:
    """Rows of one sheet (the first by default) as dicts keyed by the first row.

    A web address attached to a cell replaces its text when the text is not itself an address.
    """
    with zipfile.ZipFile(path) as archive:
        book = _xml(archive, "xl/workbook.xml")
        sheets = book.findall(_MAIN + "sheets/" + _MAIN + "sheet")
        chosen = next((s for s in sheets if sheet is None or s.get("name") == sheet), None)
        if chosen is None:
            raise ValueError("no sheet named %r" % sheet)
        target = _rels(archive, "xl/workbook.xml")[chosen.get(_REL_ID)]
        part = target.lstrip("/") if target.startswith("/") else posixpath.join("xl", target)
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            shared = [_text(si) for si in _xml(archive, "xl/sharedStrings.xml").findall(_MAIN + "si")]
        root = _xml(archive, part)
        links = _rels(archive, part)
        addresses = {h.get("ref"): links.get(h.get(_REL_ID))
                     for h in root.iter(_MAIN + "hyperlink")}

    table = []
    for row in root.iter(_MAIN + "row"):
        cells = {}
        for cell in row.findall(_MAIN + "c"):
            ref = cell.get("r")
            if not ref:
                raise ValueError("a cell has no reference; re-save the file in a spreadsheet app")
            value = _value(cell, shared)
            if value is None or value == "":
                continue
            address = addresses.get(ref)
            if address and not str(value).lower().startswith("http"):
                value = address
            cells[_column(ref)] = value
        if cells:
            table.append(cells)
    if not table:
        return []
    headers = {column: str(name).strip() for column, name in table[0].items()}
    return [{name: cells.get(column) for column, name in sorted(headers.items())}
            for cells in table[1:]]


def _clean(value: Any) -> Optional[str]:
    if value is None:
        return None
    return str(value).strip() or None


def _utc(moment: datetime) -> str:
    # A naive time is this computer's local time.
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _day(value: Any) -> Optional[date]:
    """An Excel day number or an unambiguous written date. 03/04/2026 style is not guessed."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if 40000 <= value < 80000:
            return date(1899, 12, 30) + timedelta(days=int(value))
        return None
    text = _clean(value)
    if text is None:
        return None
    for pattern in ("%Y-%m-%d", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            pass
    return None


def _when(value: Any) -> Optional[str]:
    day = _day(value)
    if day is not None:
        # Noon, so the local day survives the conversion to UTC.
        return _utc(datetime.combine(day, time(12)))
    text = _clean(value)
    if text is None:
        return None
    try:
        return _utc(datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text))
    except ValueError:
        return None


def _on_host(link: str, domain: str) -> bool:
    try:
        host = (urlsplit(link).hostname or "").lower()
    except ValueError:
        return False
    return host == domain or host.endswith("." + domain)


def _number(value: Any) -> Optional[int]:
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return None


def _statuses(values: List[Any]):
    """(not_sent, extra stages, wording we do not know)."""
    not_sent, stages, unknown = False, [], []
    for value in values:
        text = _clean(value)
        if text is None:
            continue
        word = text.lower()
        if word in _NOT_SENT:
            not_sent = True
        elif word in _STAGE_WORDS:
            if _STAGE_WORDS[word] not in stages:
                stages.append(_STAGE_WORDS[word])
        elif word not in _PLAIN:
            unknown.append(text)
    return not_sent, stages, unknown


def _item(**fields) -> dict:
    item = dict.fromkeys(("site", "job_id", "link", "label", "cost", "cost_unit", "sent_at",
                          "text_sent", "notes", "follow_up"))
    item.update(fields)
    return item


def _upwork(row: dict):
    if _UNREADABLE in row:
        return None, "the line could not be read"
    link, sent_at = _clean(row.get("url")), _when(row.get("ts"))
    if link is None:
        return None, "no job link"
    if sent_at is None:
        return None, "no readable date"
    job_id = _clean(row.get("job_id"))
    if job_id is None:
        found = re.search(r"~\w+", link)
        job_id = found.group(0) if found else None
    if job_id is None:
        return None, "no job id in the row or its link"
    not_sent, stages, unknown = _statuses([row.get("outcome")])
    if not_sent:
        return None, "marked as not sent"
    cost = _number(row.get("connects_cost"))
    # The raw Upwork title is left behind: it may only be kept for 30 days (spec 8).
    return _item(
        site="upwork", job_id=job_id, link=link,
        label=_clean(row.get("job_thesis")) or "Imported Upwork application",
        cost=cost, cost_unit=None if cost is None else "connects", sent_at=sent_at,
        notes="Old status: " + "; ".join(unknown) if unknown else None,
        stages=stages, unknown_status=bool(unknown)), None


def _ojp(row: dict):
    link, sent_at = _clean(row.get("Link")), _when(row.get("Date Applied"))
    if link is None:
        return None, "no job link"
    if sent_at is None:
        return None, "no readable date"
    if not _on_host(link, "onlinejobs.ph"):
        return None, "the link is not an OnlineJobs job link"
    # The job number ends the address, with or without a title slug before it.
    found = re.search(r"(?:^|[-/])(\d+)/?$", urlsplit(link).path)
    if found is None:
        return None, "no job number in the OnlineJobs link"
    not_sent, stages, unknown = _statuses([row.get("Status"), row.get("Outcome")])
    if not_sent:
        return None, "marked as not sent"
    notes = []
    for name, value in (("", row.get("Notes")), ("Client: ", row.get("Company/Client")),
                        ("Rate or budget: ", row.get("Rate/Budget")),
                        ("Evidence used: ", row.get("Evidence Used"))):
        if _clean(value):
            notes.append(name + _clean(value))
    if unknown:
        notes.append("Old status: " + "; ".join(unknown))
    follow = _day(row.get("Follow-up Date"))
    if follow is None and _clean(row.get("Follow-up Date")):
        notes.append("Old follow-up: " + _clean(row.get("Follow-up Date")))
    cost = _number(row.get("AP Spent"))
    return _item(
        site="ojp", job_id=found.group(1), link=link,
        label=_clean(row.get("Job Title")) or "Imported OnlineJobs application",
        cost=cost, cost_unit=None if cost is None else "ap", sent_at=sent_at,
        text_sent=_clean(row.get("Application Text")), notes="\n".join(notes) or None,
        follow_up=follow.isoformat() if follow else None,
        stages=stages, unknown_status=bool(unknown)), None


def plan(rows_upwork: List[dict], rows_ojp: List[dict]) -> dict:
    """Sort every row into to_import or unmappable. "row" counts data rows from 1."""
    to_import, unmappable, seen = [], [], set()
    counts = {"upwork": 0, "ojp": 0}
    for site, convert, rows in (("upwork", _upwork, rows_upwork), ("ojp", _ojp, rows_ojp)):
        for number, row in enumerate(rows, 1):
            item, reason = convert(row)
            if item is not None and (site, item["job_id"]) in seen:
                item, reason = None, "same job as an earlier row"
            if item is None:
                unmappable.append({"site": site, "row": number, "reason": reason, "data": row})
                continue
            seen.add((site, item["job_id"]))
            to_import.append(item)
            counts[site] += 1
    counts.update(
        to_import=len(to_import), unmappable=len(unmappable),
        unrecognized_status=sum(1 for item in to_import if item["unknown_status"]))
    return {"to_import": to_import, "unmappable": unmappable, "counts": counts}


def apply(conn: sqlite3.Connection, plan: dict) -> dict:
    """Write the planned rows. A job that already has an application is left alone.

    Old files do not say when a later stage happened, so those events carry the sent time.
    """
    done = {"jobs": 0, "applications": 0, "events": 0, "skipped": 0}
    with conn:
        for item in plan["to_import"]:
            key = (item["site"], item["job_id"])
            job = conn.execute("SELECT id FROM jobs WHERE site = ? AND job_id = ?", key).fetchone()
            if job is None:
                job_pk = conn.execute(
                    "INSERT INTO jobs (site, job_id, link, label, cost, cost_unit) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    key + (item["link"], item["label"], item["cost"], item["cost_unit"])).lastrowid
                done["jobs"] += 1
            else:
                job_pk = job[0]
                if conn.execute("SELECT 1 FROM applications WHERE job_pk = ?",
                                (job_pk,)).fetchone():
                    done["skipped"] += 1
                    continue
                conn.execute(
                    "UPDATE jobs SET link = COALESCE(link, ?), cost = COALESCE(cost, ?), "
                    "cost_unit = COALESCE(cost_unit, ?) WHERE id = ?",
                    (item["link"], item["cost"], item["cost_unit"], job_pk))
            app_id = conn.execute(
                "INSERT INTO applications (job_pk, state, text_sent, notes, follow_up, sent_at) "
                "VALUES (?, 'sent', ?, ?, ?, ?)",
                (job_pk, item["text_sent"], item["notes"], item["follow_up"],
                 item["sent_at"])).lastrowid
            done["applications"] += 1
            events = [("sent", item["site"])] + [(stage, "user") for stage in item["stages"]]
            for stage, source in events:
                conn.execute(
                    "INSERT INTO events (application_id, stage, source, at) VALUES (?, ?, ?, ?)",
                    (app_id, stage, source, item["sent_at"]))
                done["events"] += 1
    return done
