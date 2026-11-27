"""python3 -m ujf <command>. Every command prints JSON.

Inputs come from --json-file, so nothing has to be quoted on a command line.
No command here moves an item out of "awaiting": only the user's own typed yes does that.
"""
from __future__ import annotations

import argparse
import inspect
import json
import sqlite3
import sys
import webbrowser
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from ujf import (actions, db, export, facts, funnel, gate, goal, ledger, migrate, paths,
                 retention, settings, snapshot)

_MAX_LABEL = 200

# name -> (func, help, configure). func(args: argparse.Namespace) -> int
_REGISTRY: Dict[str, Tuple[Callable, str, Optional[Callable]]] = {}


def register(name: str, func: Callable, help: str = "", configure: Optional[Callable] = None) -> None:
    """Add a subcommand. `configure(subparser)` may add arguments."""
    _REGISTRY[name] = (func, help, configure)


def unregister(name: str) -> None:
    _REGISTRY.pop(name, None)


def _build() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ujf", description="uxie-job-factory")
    sub = parser.add_subparsers(dest="command", metavar="<command>")
    for name in sorted(_REGISTRY):
        func, help_text, configure = _REGISTRY[name]
        sp = sub.add_parser(name, help=help_text, description=help_text)
        if configure:
            configure(sp)
        sp.set_defaults(_func=func)
    return parser


def main(argv: List[str]) -> int:
    parser = _build()
    if not argv:
        parser.print_help()
        return 0
    try:
        args = parser.parse_args(argv)
    except SystemExit as e:  # argparse exits 2 on bad usage, 0 on --help
        return e.code if isinstance(e.code, int) else 2
    func = getattr(args, "_func", None)
    if func is None:
        parser.print_help()
        return 0
    return int(func(args) or 0)


class _Failed(Exception):
    pass


def _emit(value: object) -> None:
    print(json.dumps(value))


def _load(path: str) -> object:
    return json.loads(Path(path).expanduser().read_text(encoding="utf-8"))


def _object(path: str, required: tuple = (), allowed: Optional[tuple] = None) -> dict:
    value = _load(path)
    if not isinstance(value, dict):
        raise _Failed("the input file must hold a JSON object")
    missing = [k for k in required if k not in value]
    if missing:
        raise _Failed("missing: %s" % ", ".join(missing))
    if allowed is not None:
        unknown = sorted(k for k in value if k not in allowed)
        if unknown:
            raise _Failed("unknown keys: %s" % ", ".join(unknown))
    return value


def _command(body: Callable, create: bool = False) -> Callable:
    """Run body(args, conn), print what it returns, and turn failures into {"error": ...}."""
    def run(args: argparse.Namespace) -> int:
        conn = None
        try:
            if not create and not paths.db_location().exists():
                raise _Failed("Run /job-setup first")
            conn = db.connect()
            _emit(body(args, conn))
            return 0
        except KeyError as error:
            _emit({"error": "unknown key: %s" % error.args[0]})
        except (_Failed, ValueError, TypeError, OSError, RuntimeError, sqlite3.Error) as error:
            _emit({"error": str(error)})
        finally:
            if conn is not None:
                conn.close()
        return 1
    return run


def _init(args, conn):
    return {"home": str(paths.home()), "database": str(paths.db_location())}


def _settings(args, conn):
    if args.verb == "set":
        settings.set(conn, args.key, _load(args.json_file))
    return {"key": args.key, "value": settings.get(conn, args.key)}


def _prune(args, conn):
    return retention.prune(conn)


def _stuck(args, conn):
    out = []
    for row in ledger.stuck(conn):
        job = conn.execute("SELECT site, job_id, link, label FROM jobs WHERE id = ?",
                           (row["job_pk"],)).fetchone()
        out.append(dict(dict(row), **(dict(job) if job else {})))
    return {"stuck": out}


def _sheet_for(conn, job: object) -> dict:
    if not isinstance(job, dict):
        raise _Failed("job must be an object")
    snap = snapshot.latest(conn)
    user = {key: settings.get(conn, key)
            for key in ("rate", "rate_floor", "connects_budget_week", "weights")}
    # With no snapshot and no answer from the user, the phase is not known.
    known = snap or settings.get(conn, "phase_two_since")
    user["phase"] = goal.current_phase(conn) if known else None
    return facts.sheet(job, user)


def _judge(args, conn):
    if args.verb == "sheet":
        return _sheet_for(conn, _object(args.json_file, ("job",), ("job",))["job"])
    names = tuple(inspect.signature(facts.record).parameters)[1:]
    record = _object(args.json_file, ("site", "job_id", "label", "call"), names)
    return {"job_pk": facts.record(conn, **{name: record.get(name) for name in names})}


def _draft(args, conn):
    keys = ("job_pk", "subject", "text")
    data = _object(args.json_file, keys, keys)
    return {"application_id": ledger.create_draft(conn, data["job_pk"], data["subject"],
                                                  data["text"])}


def _await(args, conn):
    data = _object(args.json_file, ("tool", "input", "label"),
                   ("tool", "action", "input", "label", "application_id"))
    tool, tool_input, label = data["tool"], data["input"], data["label"]
    if not isinstance(tool, str) or not isinstance(tool_input, dict):
        raise _Failed("tool must be a name and input an object")
    base = tool.rsplit("__", 1)[-1]
    # Only calls the gate guards by content. Preview items come from the preview itself.
    server = "ojp" if base in ("apply_to_job", "raw_request") else "upwork"
    probe = dict(tool_input, confirm=True) if base == "apply_to_job" else tool_input
    level = gate.classify("mcp__%s__%s" % (server, base), probe)[2]
    if base == "confirm_preview" or level != "guarded":
        raise _Failed("%s with this input does not take a waiting item" % base)
    label = " ".join(label.split())[:_MAX_LABEL] if isinstance(label, str) else ""
    if not label:
        raise _Failed("label must say what will be sent")
    app_id = data.get("application_id")
    if app_id is not None and not conn.execute(
            "SELECT 1 FROM applications WHERE id = ?", (app_id,)).fetchone():
        raise _Failed("no application %s" % app_id)
    if app_id is None and base == "apply_to_job":
        job_id = tool_input.get("job_id")
        reference = str(job_id) if isinstance(job_id, str) or type(job_id) is int else None
        app_id = ledger.newest_draft(conn, "ojp", reference)
    digest = actions.content_hash(base, tool_input)
    row = actions.find_awaiting(conn, base, digest)
    if row is None:
        number = actions.add_awaiting(conn, base, tool_input.get("action"), label,
                                      content_hash=digest, application_id=app_id)
    else:
        # The same content is already waiting: keep its number and the label shown with it.
        number, label = row["id"], row["label"]
        if app_id is None:
            app_id = row["application_id"]
        else:
            actions.link(conn, number, app_id)
    out = {"number": number, "label": label}
    if app_id is None and base == "apply_to_job":
        out["note"] = ledger.NO_DRAFT
    return out


def _readback(args, conn):
    return {"application_id": args.app,
            "state": ledger.on_readback(conn, args.app, args.found == "true")}


def _event(args, conn):
    ledger.add_event(conn, args.app, args.stage, args.source)
    return {"application_id": args.app, "stage": args.stage}


def _snapshot(args, conn):
    return {"snapshot_id": snapshot.write(conn, _object(args.json_file))}


def _summary(args, conn):
    from ujf import summary
    return {"text": summary.text(conn, date.today())}


def _export(args, conn):
    return {"path": args.out, "rows": export.write_csv(conn, Path(args.out))}


def _migrate(args, conn):
    if args.verb == "plan":
        if not args.upwork and not args.ojp:
            raise _Failed("give --upwork, --ojp or both")
        planned = migrate.plan(
            migrate.read_jsonl(args.upwork) if args.upwork else [],
            migrate.read_xlsx(args.ojp) if args.ojp else [])
        # Only rows that will be imported are written. Unmappable data is never saved.
        plan_file = paths.tmp_dir() / "migrate-plan.json"
        plan_file.write_text(json.dumps({"to_import": planned["to_import"]}), encoding="utf-8")
        return {"counts": planned["counts"], "plan_file": str(plan_file),
                "unmappable": [{k: row[k] for k in ("site", "row", "reason")}
                               for row in planned["unmappable"]]}
    done = migrate.apply(conn, _object(args.plan_file, ("to_import",)))
    plan_file = Path(args.plan_file).expanduser().resolve()
    if plan_file.parent == paths.tmp_dir().resolve():
        plan_file.unlink()  # it holds the user's old application text
    return done


def _profile_change(args, conn):
    if args.verb == "list":
        if args.field is not None:
            raise _Failed("list takes only --site")
        rows = conn.execute(
            "SELECT site, field, at FROM profile_changes WHERE ? IS NULL OR site = ? "
            "ORDER BY at DESC, id DESC", (args.site, args.site))
        return {"profile_changes": [dict(row) for row in rows]}
    if args.site is None or not (args.field or "").strip():
        raise _Failed("give --site and --field, or use: profile-change list")
    with conn:
        conn.execute("INSERT INTO profile_changes (site, field, at) VALUES (?, ?, ?)",
                     (args.site, args.field, _now()))
    return {"site": args.site, "field": args.field}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _paste_sent(args, conn):
    return {"application_id": args.app, "state": ledger.paste_sent(conn, args.app)}


def _worksheet(args, conn):
    if args.verb == "list":
        return {"worksheet": {row["key"]: json.loads(row["value"]) for row in
                              conn.execute("SELECT key, value FROM worksheet ORDER BY key")}}
    answers = _object(args.json_file)
    if not answers or not all(key.strip() for key in answers):
        raise _Failed("give at least one named answer")
    now = _now()
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO worksheet (key, value, updated_at) VALUES (?, ?, ?)",
            [(key, json.dumps(value), now) for key, value in answers.items()])
    return {"saved": sorted(answers)}


# command -> (table, text keys that must be filled, other keys)
_RECORDS = {
    "proof": ("proof", ("text",), ("start_date", "end_date", "link", "evidence_id")),
    "keywords": ("keywords", ("phrase",), ("count", "source", "note", "excerpt")),
    "qbank": ("question_bank", ("question", "answer"), ()),
}


def _records(args, conn):
    table, required, optional = _RECORDS[args.command]
    if args.verb == "list":
        return {args.command: [dict(row) for row in
                               conn.execute("SELECT * FROM %s ORDER BY id" % table)]}
    if args.verb == "remove":
        with conn:
            gone = conn.execute("DELETE FROM %s WHERE id = ?" % table, (args.id,)).rowcount
        if not gone:
            raise _Failed("no %s with id %d" % (args.command, args.id))
        return {"removed": args.id}
    data = _object(args.json_file, required, required + optional)
    for key in required:
        if not isinstance(data[key], str) or not data[key].strip():
            raise _Failed("%s must be text" % key)
    for key in optional:
        value = data.get(key)
        if key == "count":
            if value is not None and type(value) is not int:
                raise _Failed("count must be a whole number")
        elif value is not None and not isinstance(value, str):
            raise _Failed("%s must be text" % key)
    row = {key: data.get(key) for key in required + optional}
    # Times are set here, never taken from the file: pruning depends on them.
    if table == "keywords":
        row["excerpt_saved_at"] = _now() if row["excerpt"] is not None else None
    if table == "question_bank":
        row["approved_at"] = _now()
    with conn:
        new_id = conn.execute(
            "INSERT INTO %s (%s) VALUES (%s)" % (
                table, ", ".join(row), ", ".join("?" * len(row))), list(row.values())).lastrowid
    return {"id": new_id}


def _scoreboard(args: argparse.Namespace) -> int:
    try:
        from ujf.server import app  # lazy: only these two commands need the page
    except ImportError:
        _emit({"error": "The command center is not installed in this version."})
        return 1
    try:
        if args.verb == "stop":
            _emit({"stopped": app.stop()})
            return 0
        info = app.run_detached()
        url = "http://127.0.0.1:%d/?t=%s" % (info["port"], info["token"])
        _emit({"url": url, "opened": bool(webbrowser.open(url))})
        return 0
    except (OSError, RuntimeError, webbrowser.Error) as error:
        _emit({"error": str(error)})
        return 1


def _file_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json-file", required=True)


def _verbs(parser: argparse.ArgumentParser) -> Callable:
    sub = parser.add_subparsers(dest="verb", metavar="<verb>", required=True)
    return lambda name: sub.add_parser(name)


def _settings_args(parser):
    verb = _verbs(parser)
    verb("get").add_argument("key")
    setter = verb("set")
    setter.add_argument("key")
    _file_argument(setter)


def _judge_args(parser):
    verb = _verbs(parser)
    for name in ("record", "sheet"):
        _file_argument(verb(name))


def _readback_args(parser):
    parser.add_argument("--app", type=int, required=True)
    parser.add_argument("--found", choices=("true", "false"), required=True)


def _event_args(parser):
    parser.add_argument("--app", type=int, required=True)
    parser.add_argument("--stage", choices=funnel.STAGES + ["dead"], required=True)
    parser.add_argument("--source", choices=("upwork", "ojp", "user"), required=True)


def _export_args(parser):
    parser.add_argument("--out", required=True)


def _migrate_args(parser):
    verb = _verbs(parser)
    planner = verb("plan")
    planner.add_argument("--upwork")
    planner.add_argument("--ojp")
    verb("apply").add_argument("--plan-file", required=True)


def _profile_args(parser):
    parser.add_argument("verb", nargs="?", choices=("list",))
    parser.add_argument("--site", choices=("upwork", "ojp"))
    parser.add_argument("--field")


def _app_args(parser):
    parser.add_argument("--app", type=int, required=True)


def _worksheet_args(parser):
    verb = _verbs(parser)
    _file_argument(verb("set"))
    verb("list")


def _record_args(parser):
    verb = _verbs(parser)
    _file_argument(verb("add"))
    verb("list")


def _proof_args(parser):
    verb = _verbs(parser)
    _file_argument(verb("add"))
    verb("list")
    verb("remove").add_argument("--id", type=int, required=True)


def _scoreboard_args(parser):
    parser.add_argument("verb", choices=("start", "stop"))


register("init", _command(_init, create=True), "create the database")
register("settings", _command(_settings), "get or set a setting", _settings_args)
register("prune", _command(_prune), "delete Upwork values older than 30 days")
register("stuck", _command(_stuck), "applications whose send is unconfirmed")
register("judge", _command(_judge), "show a job fact sheet or record a call", _judge_args)
register("draft", _command(_draft), "save a drafted application", _file_argument)
register("await", _command(_await), "add an item that waits for the user's yes", _file_argument)
register("readback", _command(_readback), "record whether a send shows on the site", _readback_args)
register("event", _command(_event), "record a stage for an application", _event_args)
register("snapshot", _command(_snapshot), "store freshly pulled numbers", _file_argument)
register("summary", _command(_summary), "the terminal scoreboard")
register("export", _command(_export), "write jobs and applications to a CSV file", _export_args)
register("migrate", _command(_migrate), "import old application logs", _migrate_args)
register("profile-change", _command(_profile_change), "note a profile change, or list them", _profile_args)
register("paste-sent", _command(_paste_sent),
         "record an OnlineJobs draft the user sent by hand", _app_args)
register("worksheet", _command(_worksheet), "save or list worksheet answers", _worksheet_args)
register("proof", _command(_records), "add, list or remove proof points", _proof_args)
register("keywords", _command(_records), "add or list the word bank", _record_args)
register("qbank", _command(_records), "add or list screening answers", _record_args)
register("scoreboard", _scoreboard, "start or stop the command center page", _scoreboard_args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
