from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PKG))
sys.path.insert(0, str(PKG / "tests"))

from test_gate import MIN, OJP, T0, USER_UP, Base, confirm, message, up  # noqa: E402
from ujf import actions, capture, ledger  # noqa: E402

FIXTURES = PKG / "tests" / "fixtures" / "tool_responses"


def fixture(name):
    return json.loads((FIXTURES / name).read_text())


def blocks(obj):
    return [{"type": "text", "text": json.dumps(obj)}]


APPLY = {"job_id": 1, "subject": "S", "message": "M", "confirm": True}


class CaptureBase(Base):
    def app(self, state="approved"):
        n = self.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        with self.conn:
            job = self.conn.execute("INSERT INTO jobs (site, job_id) VALUES ('upwork', ?)",
                                    ("demo-%d" % n,)).lastrowid
        app_id = ledger.create_draft(self.conn, job, "S", "M")
        if state == "approved":
            ledger.mark_approved(self.conn, app_id)
        return app_id

    def state(self, app_id):
        return self.conn.execute("SELECT state FROM applications WHERE id = ?",
                                 (app_id,)).fetchone()[0]

    def linked(self, tool, inp, app_id):
        n = self.approve(tool, inp)
        with self.conn:
            self.conn.execute("UPDATE actions SET application_id = ? WHERE id = ?", (app_id, n))
        return n

    def row(self, n):
        return self.conn.execute("SELECT * FROM actions WHERE id = ?", (n,)).fetchone()

    def all(self):
        return self.conn.execute("SELECT * FROM actions ORDER BY id").fetchall()

    def handle(self, name, inp, response, **kw):
        return capture.handle(self.conn, name, inp, response, **kw)


class PayloadTest(unittest.TestCase):
    def test_text_block_wrapped_json_parsed(self):
        self.assertEqual(capture.payload({"a": 1}), {"a": 1})
        self.assertEqual(capture.payload(blocks({"a": 1})), {"a": 1})
        self.assertEqual(capture.payload(json.dumps({"a": 1})), {"a": 1})
        self.assertEqual(capture.payload(json.dumps(blocks({"a": 1}))), {"a": 1})
        self.assertEqual(capture.payload({"content": blocks({"a": 1}), "isError": False}), {"a": 1})
        self.assertEqual(capture.payload([{"type": "text", "text": "note"}] + blocks({"a": 1})),
                         {"a": 1})

    def test_error_strings_and_junk_are_none(self):
        for value in ("Error: boom", "", "[1]", "7", None, 7, [], [1], blocks([1]),
                      [{"type": "text", "text": 5}]):
            self.assertIsNone(capture.payload(value), value)


class PreviewTest(CaptureBase):
    def test_create_preview_adds_awaiting_with_number(self):
        inp = up("create", job_reference="~demo1", cover_letter="hi")
        context = self.handle(USER_UP + "manage_proposals", inp, fixture("preview_dict.json"))
        (row,) = self.all()
        self.assertEqual((row["tool"], row["action"], row["preview_id"], row["status"],
                          row["content_hash"]),
                         ("confirm_preview", "create", "pv-demo-1", "awaiting", None))
        self.assertEqual(row["label"], "create for job_reference ~demo1")
        self.assertIn("item %d" % row["id"], context)
        self.assertIn("pv-demo-1", context)
        self.assertIn("Show this as item %d and wait for the user's yes." % row["id"], context)

    def test_terms_required_says_nothing_was_sent(self):
        said = ("Upwork needs more terms (estimated duration and payment mode); nothing was "
                "sent.")
        inp = up("create", job_reference="~demo1")
        for response in ({"status": "terms_required", "message": "more"},
                         {"data": {"status": "TERMS_REQUIRED"}},
                         [{"type": "text", "text": '{"status": "terms_required"}'}]):
            context = self.handle(USER_UP + "manage_proposals", inp, response)
            self.assertEqual(context, said, response)
        self.assertEqual(self.all(), [])
        # A failed call, another tool or another status keeps the careful wording.
        for tool, call, response, failed in (
                ("manage_proposals", inp, {"status": "terms_required"}, True),
                ("manage_proposals", inp, {"status": "terms_required", "error": "x"}, False),
                ("manage_proposals", inp, {"status": "pending"}, False),
                ("manage_proposals", inp, {"note": "terms_required"}, False),
                ("submit_milestones", up("submit"), {"status": "terms_required"}, False)):
            context = self.handle(USER_UP + tool, call, response, failed=failed)
            self.assertNotIn("nothing was sent", context, (tool, response))
        self.assertEqual(self.all(), [])
        # With a preview id the preview is captured as usual.
        context = self.handle(USER_UP + "manage_proposals", inp,
                              {"status": "terms_required", "preview_id": "pv-t"})
        self.assertIn("saved as item", context)

    def draft_for(self, job_id, site="upwork"):
        with self.conn:
            found = self.conn.execute("SELECT id FROM jobs WHERE site = ? AND job_id = ?",
                                      (site, job_id)).fetchone()
            job = found[0] if found else self.conn.execute(
                "INSERT INTO jobs (site, job_id) VALUES (?, ?)", (site, job_id)).lastrowid
            return self.conn.execute("INSERT INTO applications (job_pk, state) "
                                     "VALUES (?, 'drafted')", (job,)).lastrowid

    def test_preview_links_application_by_job_reference(self):
        self.draft_for("~demo1")
        newest = self.draft_for("~demo1")
        later_but_sent = self.draft_for("~demo1")
        with self.conn:
            self.conn.execute("UPDATE applications SET state = 'sent' WHERE id = ?",
                              (later_but_sent,))
        self.draft_for("~demo1", site="ojp")
        self.draft_for("~other")
        cases = [up("create", job_reference="~demo1"),
                 up("accept_invitation", job_reference="~demo1", invitation_id="i"),
                 up("create", job_id="~demo1")]
        for i, inp in enumerate(cases):
            context = self.handle(USER_UP + "manage_proposals", inp, {"preview_id": "pv-%d" % i})
            self.assertEqual(self.all()[-1]["application_id"], newest, inp)
            self.assertNotIn("No drafted application", context)

    def test_preview_with_no_matching_job_is_unlinked_and_says_so(self):
        app_id = self.draft_for("~demo1")
        cases = [up("create", job_reference="~nope"), up("create"),
                 up("create", job_reference=["~demo1"]), up("create", job_reference=True),
                 dict(up("create"), job_reference="~demo1"),
                 dict(up("create"), _ujf_app=app_id), up("create", _ujf_app=app_id)]
        for i, inp in enumerate(cases):
            context = self.handle(USER_UP + "manage_proposals", inp, {"preview_id": "pv-%d" % i})
            self.assertIsNone(self.all()[-1]["application_id"], inp)
            self.assertIn("No drafted application matches", context)
        self.assertEqual(len(self.all()), len(cases))

    def test_only_a_new_proposal_is_linked(self):
        # A withdraw or edit that succeeds must never mark a newer draft as sent.
        self.draft_for("~demo1")
        cases = [("manage_proposals", up(a, job_reference="~demo1")) for a in
                 ("edit", "withdraw", "decline_invitation", "send_proposal",
                  "acknowledge_policy")]
        cases += [("manage_meetings", up("request", job_reference="~demo1")),
                  ("respond_to_offer", up("decline", job_reference="~demo1"))]
        for i, (tool, inp) in enumerate(cases):
            context = self.handle(USER_UP + tool, inp, {"preview_id": "pv-%d" % i})
            self.assertIsNone(self.all()[-1]["application_id"], inp)
            self.assertNotIn("No drafted application", context)

    def test_echoed_preview_id_captures_nothing(self):
        for inp in (up("edit", preview_id="pv-old"), dict(up("edit"), preview_id="pv-old"),
                    up("edit", cover_letter="see pv-old please"),
                    up("edit", nested=[{"x": "pv-old"}]), up("edit", **{"pv-old": 1})):
            context = self.handle(USER_UP + "manage_proposals", inp, {"preview_id": "pv-old"})
            self.assertIn("nothing is waiting", context, inp)
        self.assertEqual(self.all(), [])

    def test_known_preview_id_reuses_only_matching_row(self):
        first = up("create", job_reference="~demo1")
        self.handle(USER_UP + "manage_proposals", first, {"preview_id": "pv-1"})
        item = self.all()[0]["id"]
        again = self.handle(USER_UP + "manage_proposals", first, {"preview_id": "pv-1"})
        self.assertIn("item %d: create for job_reference ~demo1" % item, again)
        for other in (up("create", job_reference="~demo2"), up("edit", job_reference="~demo1")):
            context = self.handle(USER_UP + "manage_proposals", other, {"preview_id": "pv-1"})
            self.assertIn("nothing new is waiting", context)
            self.assertNotIn("~demo2", context)
            self.assertNotIn("item %d" % item, context)
        for status in ("approved", "used", "expired"):
            with self.conn:
                self.conn.execute("UPDATE actions SET status = ?", (status,))
            context = self.handle(USER_UP + "manage_proposals", first, {"preview_id": "pv-1"})
            self.assertIn("nothing new is waiting", context, status)
        self.assertEqual(len(self.all()), 1)

    def test_a_waiting_row_with_the_same_label_but_another_action_is_not_reused(self):
        actions.add_awaiting(self.conn, "confirm_preview", "edit",
                             "create for job_reference ~demo1", preview_id="pv-1")
        context = self.handle(USER_UP + "manage_proposals",
                              up("create", job_reference="~demo1"), {"preview_id": "pv-1"})
        self.assertIn("nothing new is waiting", context)

    def test_context_quotes_the_stored_label(self):
        actions.add_awaiting(self.conn, "confirm_preview", "create",
                             "create for job_reference ~demo1", preview_id="pv-1")
        context = self.handle(USER_UP + "manage_proposals",
                              up("create", job_reference="~demo1"), {"preview_id": "pv-1"})
        self.assertIn(": %s (preview pv-1)" % self.all()[0]["label"], context)

    def test_every_preview_write_is_captured_with_a_safe_action(self):
        cases = [("manage_proposals", up(a, proposal_id="p"), a) for a in
                 ("create", "accept_invitation", "edit", "withdraw", "decline_invitation",
                  "send_proposal", "acknowledge_policy")]
        cases += [
            ("respond_to_offer", up("decline", offer_id="o1"), "respond_to_offer:decline"),
            ("update_profile", up("edit", title="x"), "update_profile:edit"),
            ("manage_meetings", up("cancel", meeting_id="m1"), "manage_meetings:cancel"),
            ("submit_milestones", up("submit", milestone_id="m1"), "submit_milestones:submit"),
            ("boost_profile", up("create_profile_boost"), "boost_profile:create_profile_boost")]
        for i, (tool, inp, action) in enumerate(cases):
            self.handle(USER_UP + tool, inp, {"preview_id": "pv-%d" % i})
            row = self.all()[-1]
            self.assertEqual((row["tool"], row["action"], row["preview_id"]),
                             ("confirm_preview", action, "pv-%d" % i), tool)
        self.assertEqual(len(self.all()), len(cases))

    def test_profile_label_names_the_fields_not_the_values(self):
        self.handle(USER_UP + "update_profile", up("update_title", title="SECRET", overview="o"),
                    {"preview_id": "pv-1"})
        self.assertEqual(self.all()[0]["label"], "update_profile update_title: overview, title")

    def test_nested_and_wrapped_preview_ids(self):
        for name, want in (("preview_blocks.json", "pv-demo-2"),
                           ("preview_wrapped.json", "pv-demo-3")):
            self.handle(USER_UP + "manage_proposals", up("create"), fixture(name))
            self.assertEqual(self.all()[-1]["preview_id"], want)

    def test_two_different_preview_ids_capture_nothing(self):
        response = {"a": {"preview_id": "x"}, "b": {"preview_id": "y"}}
        context = self.handle(USER_UP + "manage_proposals", up("create"), response)
        self.assertEqual(self.all(), [])
        self.assertIn("nothing is waiting", context)

    def test_same_preview_is_not_added_twice(self):
        for _ in range(2):
            context = self.handle(USER_UP + "manage_proposals", up("create"),
                                  {"preview_id": "pv-1"})
        (row,) = self.all()
        self.assertIn("item %d" % row["id"], context)

    def test_failed_preview_adds_nothing(self):
        for response, kw in (("Error: boom", {}), ({"preview_id": "x", "error": "no"}, {}),
                             ({"content": blocks({"preview_id": "x"}), "isError": True}, {}),
                             ({"preview_id": "x"}, {"failed": True}),
                             ({"preview_id": ""}, {}), ({"preview_id": 5}, {}), ({}, {})):
            self.handle(USER_UP + "manage_proposals", up("create"), response, **kw)
        self.assertEqual(self.all(), [])

    def test_reads_and_other_servers_capture_nothing(self):
        for name, inp in ((USER_UP + "get_preview", up("get", preview_id="pv-1")),
                          (USER_UP + "manage_proposals", up("start_ai_interview")),
                          (USER_UP + "manage_meetings", up("list")),
                          (USER_UP + "boost_profile", up("get_status")),
                          (OJP + "get_job", {"job_id": 1}),
                          ("mcp__other__update_profile", up("x")),
                          ("Bash", {"command": "ls"})):
            self.assertIsNone(self.handle(name, inp, {"preview_id": "pv-1"}), name)
        self.assertEqual(self.all(), [])

    def test_preview_row_matches_gate_lookup(self):
        inp = up("create", job_reference="~demo1")
        capture.handle(self.conn, USER_UP + "manage_proposals", inp,
                       fixture("preview_dict.json"))
        n = self.all()[0]["id"]
        actions.approve_numbers(self.conn, [n])
        verdict, reason = self.decide(USER_UP + "confirm_preview", confirm("pv-demo-1"), now=None)
        self.assertEqual(verdict, "ask", reason)
        self.assertTrue(reason.startswith("Item %d: " % n), reason)
        self.assertEqual(
            [r[0] for r in self.conn.execute("SELECT grp FROM rate_calls")], ["proposals"])


class ResultTest(CaptureBase):
    def test_result_marks_row_used(self):
        inp = confirm("p-1")
        n = self.approve("confirm_preview", inp)
        self.assertEqual(self.decide(USER_UP + "confirm_preview", inp)[0], "ask")
        self.handle(USER_UP + "confirm_preview", inp, fixture("confirm_success.json"))
        row = self.row(n)
        self.assertEqual((row["status"], row["result_ok"], row["result_text"]), ("used", 1, "ok"))
        self.assertIsNotNone(row["used_at"])
        self.assertEqual(self.decide(USER_UP + "confirm_preview", inp)[0], "deny")

    def test_confirm_success_marks_application_sent(self):
        app_id = self.app()
        inp = confirm("p-1")
        self.linked("confirm_preview", inp, app_id)
        self.handle(USER_UP + "confirm_preview", inp, fixture("confirm_success.json"))
        self.assertEqual(self.state(app_id), "sent")

    def test_error_string_response_records_failure_no_awaiting(self):
        app_id = self.app()
        inp = confirm("p-1")
        n = self.linked("confirm_preview", inp, app_id)
        self.handle(USER_UP + "confirm_preview", inp, "Error: request timed out SECRETBODY")
        self.assertEqual(len(self.all()), 1)
        row = self.row(n)
        self.assertEqual((row["status"], row["result_ok"], row["result_text"]),
                         ("used", 0, "error"))
        self.assertEqual(self.state(app_id), "unknown")

    def test_every_kind_of_failure_is_unknown_never_sent(self):
        good = {"status": "success"}
        for response in ({"error": "x"}, {"ok": False}, {"success": False}, {"status": "failed"},
                         {"status": "Error"}, {"content": blocks(good), "isError": True},
                         None, {}, "timeout"):
            app_id = self.app()
            inp = confirm("p-%d" % app_id)
            n = self.linked("confirm_preview", inp, app_id)
            self.handle(USER_UP + "confirm_preview", inp, response)
            self.assertEqual((self.row(n)["status"], self.row(n)["result_ok"],
                              self.state(app_id)), ("used", 0, "unknown"), response)

    def test_ojp_partial_send_marks_unknown(self):
        app_id = self.app()
        n = self.linked("apply_to_job", APPLY, app_id)
        context = self.handle(OJP + "apply_to_job", APPLY, fixture("ojp_partial_send.json"))
        self.assertEqual(self.state(app_id), "unknown")
        self.assertEqual((self.row(n)["status"], self.row(n)["result_text"]),
                         ("used", "PARTIAL_SEND"))
        self.assertIn("Do not send it again", context)

    def test_ojp_success_marks_sent(self):
        app_id = self.app()
        self.linked("apply_to_job", APPLY, app_id)
        self.handle(OJP + "apply_to_job", APPLY, fixture("ojp_success.json"))
        self.assertEqual(self.state(app_id), "sent")

    def test_an_error_code_from_the_server_is_not_copied_unless_it_is_a_code(self):
        n = self.approve("apply_to_job", APPLY)
        self.handle(OJP + "apply_to_job", APPLY, {"ok": False, "code": "free text SECRET"})
        self.assertEqual(self.row(n)["result_text"], "error")

    def test_failure_event_marks_used_and_unknown(self):
        app_id = self.app()
        inp = message("hello")
        n = self.linked("send_message", inp, app_id)
        self.handle(USER_UP + "send_message", inp, "connection reset", failed=True)
        self.assertEqual((self.row(n)["status"], self.row(n)["result_ok"], self.state(app_id)),
                         ("used", 0, "unknown"))
        self.assertEqual(self.decide(USER_UP + "send_message", inp)[0], "deny")

    def test_late_result_still_marks_row_used(self):
        # The approval was given on a fixed past date, far outside the 15 minute window.
        n = self.approve("confirm_preview", confirm("p-1"))
        with self.conn:
            self.conn.execute("UPDATE actions SET approved_at = '2020-01-01T00:00:00Z'")
        self.handle(USER_UP + "confirm_preview", confirm("p-1"), {"status": "success"})
        self.assertEqual(self.row(n)["status"], "used")

    def test_every_identical_approval_is_spent_and_others_are_not(self):
        same = [self.approve("send_message", message("hi")) for _ in range(2)]
        other = self.approve("send_message", message("bye"))
        waiting = actions.add_awaiting(self.conn, "send_message", "send", "x",
                                       content_hash=actions.content_hash("send_message",
                                                                         message("hi")))
        self.handle(USER_UP + "send_message", message("hi"), {"status": "success"})
        self.assertEqual([self.row(n)["status"] for n in same + [other, waiting]],
                         ["used", "used", "approved", "awaiting"])
        self.assertEqual(self.decide(USER_UP + "send_message", message("hi"))[0], "deny")

    def test_confirm_ignores_a_top_level_preview_id(self):
        one = self.approve("confirm_preview", confirm("p-1"))
        two = self.approve("confirm_preview", confirm("p-2"))
        inp = dict(confirm("p-2"), preview_id="p-1")
        self.handle(USER_UP + "confirm_preview", inp, {"status": "success"})
        self.assertEqual([self.row(one)["status"], self.row(two)["status"]], ["approved", "used"])

    def test_a_sent_application_keeps_its_state(self):
        app_id = self.app()
        ledger.on_send_result(self.conn, app_id, True)
        n = self.linked("confirm_preview", confirm("p-1"), app_id)
        self.handle(USER_UP + "confirm_preview", confirm("p-1"), "boom")
        self.assertEqual((self.row(n)["status"], self.state(app_id)), ("used", "sent"))

    def test_a_result_for_an_item_still_waiting_changes_nothing(self):
        app_id = self.app()
        actions.add_awaiting(self.conn, "confirm_preview", "create", "L", preview_id="p-1",
                             application_id=app_id)
        self.assertIsNone(self.handle(USER_UP + "confirm_preview", confirm("p-1"), {"ok": True}))
        self.assertEqual((self.all()[0]["status"], self.state(app_id)), ("awaiting", "approved"))

    def test_open_or_unapproved_calls_change_nothing(self):
        n = self.approve("apply_to_job", APPLY)
        preview_only = {k: v for k, v in APPLY.items() if k != "confirm"}
        self.assertIsNone(self.handle(OJP + "apply_to_job", preview_only, {"ok": True}))
        self.assertIsNone(self.handle(USER_UP + "confirm_preview", confirm("zz"), {"ok": True}))
        self.assertEqual(self.row(n)["status"], "approved")


class HookTest(CaptureBase):
    def run_hook(self, data):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        text = data if isinstance(data, str) else json.dumps(data)
        return subprocess.run([sys.executable, str(PKG / "hooks" / "post_tool.py")], input=text,
                              capture_output=True, text=True, env=env, timeout=30)

    def test_post_tool_use_prints_context(self):
        done = self.run_hook({"hook_event_name": "PostToolUse",
                              "tool_name": USER_UP + "manage_proposals",
                              "tool_input": up("create"),
                              "tool_response": fixture("preview_blocks.json")})
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PostToolUse")
        self.assertIn("item %d" % self.all()[0]["id"], out["additionalContext"])

    def test_failure_event_through_the_hook(self):
        app_id = self.app()
        n = self.linked("apply_to_job", APPLY, app_id)
        done = self.run_hook({"hook_event_name": "PostToolUseFailure",
                              "tool_name": OJP + "apply_to_job", "tool_input": APPLY,
                              "error": "made-up failure", "is_interrupt": False})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["hookSpecificOutput"]["hookEventName"],
                         "PostToolUseFailure")
        self.assertEqual((self.row(n)["status"], self.state(app_id)), ("used", "unknown"))

    def test_nothing_to_say_prints_nothing_and_no_database_is_created(self):
        os.environ["UJF_HOME"] = str(self.home / "none")
        done = self.run_hook({"hook_event_name": "PostToolUse",
                              "tool_name": USER_UP + "manage_proposals",
                              "tool_input": up("create"), "tool_response": {"preview_id": "p"}})
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        self.assertFalse((self.home / "none").exists())

    def test_unrelated_tool_works_with_a_broken_database(self):
        (self.home / "ujf.sqlite").write_text("not a database" * 100)
        for suffix in ("-wal", "-shm"):
            (self.home / ("ujf.sqlite" + suffix)).unlink(missing_ok=True)
        done = self.run_hook({"hook_event_name": "PostToolUse", "tool_name": "mcp__other__x",
                              "tool_input": {}, "tool_response": "y"})
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def test_a_failure_to_record_warns_and_never_echoes_the_response(self):
        (self.home / "ujf.sqlite").write_text("not a database" * 100)
        for suffix in ("-wal", "-shm"):
            (self.home / ("ujf.sqlite" + suffix)).unlink(missing_ok=True)
        done = self.run_hook({"hook_event_name": "PostToolUse",
                              "tool_name": USER_UP + "confirm_preview",
                              "tool_input": confirm("p-1"), "tool_response": "SECRETBODY"})
        self.assertEqual(done.returncode, 2)
        self.assertIn("could not record", done.stderr)
        self.assertIn("Do not send it again", done.stderr)
        self.assertNotIn("SECRETBODY", done.stderr + done.stdout)


if __name__ == "__main__":
    unittest.main()
