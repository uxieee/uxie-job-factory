from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from ujf import db, ledger, migrate  # noqa: E402

JSONL = HERE / "fixtures" / "ledger_sample.jsonl"
XLSX = HERE / "fixtures" / "tracker_sample.xlsx"
OJP = "https://www.onlinejobs.ph/jobseekers/job/Demo-Role-"


def ojp_row(**kw):
    row = {"Date Applied": "2026-10-01", "Job Title": "Demo", "Source": "OnlineJobs.ph",
           "Link": OJP + "900100", "Status": "Applied"}
    row.update(kw)
    return row


class Base(unittest.TestCase):
    def setUp(self):
        old = os.environ.get("TZ")

        def restore():
            os.environ.pop("TZ", None) if old is None else os.environ.__setitem__("TZ", old)
            time.tzset()
        self.addCleanup(restore)
        os.environ["TZ"] = "Asia/Manila"
        time.tzset()
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.conn = db.connect(Path(self.tmp) / "t.sqlite")
        self.addCleanup(self.conn.close)

    def fixture_plan(self):
        return migrate.plan(migrate.read_jsonl(JSONL), migrate.read_xlsx(XLSX))

    def all(self, sql):
        return [tuple(r) for r in self.conn.execute(sql)]


class ReadTest(Base):
    def test_read_xlsx_headers_shared_strings_and_numbers(self):
        rows = migrate.read_xlsx(XLSX)
        self.assertEqual(len(rows), 4)
        self.assertEqual(list(rows[0]), [
            "Date Applied", "Company/Client", "Job Title", "Source", "Link", "Rate/Budget",
            "Status", "Follow-up Date", "Notes", "Application Text", "Evidence Used",
            "AP Spent", "Outcome"])
        self.assertEqual((rows[0]["Date Applied"], rows[0]["AP Spent"], rows[0]["Company/Client"]),
                         (46300, 3, "Demo Co One"))
        self.assertIsNone(rows[3]["Link"])
        self.assertEqual(migrate.read_xlsx(XLSX, sheet="Tracker"), rows)
        with self.assertRaises(ValueError):
            migrate.read_xlsx(XLSX, sheet="Nope")

    def test_inline_strings_gaps_blank_rows_and_cell_hyperlinks(self):
        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
        r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        pk = "http://schemas.openxmlformats.org/package/2006/relationships"

        def s(ref, text):
            return '<c r="%s" t="inlineStr"><is><t>%s</t></is></c>' % (ref, text)
        path = Path(self.tmp) / "x.xlsx"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("xl/workbook.xml", '<workbook %s xmlns:r="%s"><sheets><sheet name="A" '
                       'sheetId="1" r:id="r1"/></sheets></workbook>' % (ns, r))
            z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="%s"><Relationship '
                       'Id="r1" Type="%s/worksheet" Target="/xl/worksheets/sheet1.xml"/>'
                       '</Relationships>' % (pk, r))
            z.writestr("xl/worksheets/sheet1.xml", '<worksheet %s xmlns:r="%s"><sheetData>'
                       '<row r="1">%s%s%s</row><row r="2"/><row r="3">%s%s</row></sheetData>'
                       '<hyperlinks><hyperlink ref="C3" r:id="h1"/></hyperlinks></worksheet>'
                       % (ns, r, s("A1", "One"), s("B1", "Two"), s("C1", "Link"),
                          s("A3", "a"), s("C3", "open")))
            z.writestr("xl/worksheets/_rels/sheet1.xml.rels", '<Relationships xmlns="%s">'
                       '<Relationship Id="h1" Type="%s/hyperlink" Target="https://example.test/j" '
                       'TargetMode="External"/></Relationships>' % (pk, r))
        self.assertEqual(migrate.read_xlsx(path),
                         [{"One": "a", "Two": None, "Link": "https://example.test/j"}])

    def test_bad_jsonl_line_is_flagged_not_dropped(self):
        path = Path(self.tmp) / "l.jsonl"
        path.write_text('{"ts": "2026-10-01T00:00:00Z", "url": "https://www.upwork.com/jobs/~1"}\n'
                        'not json\n\n[1]\n')
        rows = migrate.read_jsonl(path)
        self.assertEqual(len(rows), 3)
        got = migrate.plan(rows, [])
        self.assertEqual((len(got["to_import"]), len(got["unmappable"])), (1, 2))


class PlanTest(Base):
    def test_counts_match_fixtures(self):
        got = self.fixture_plan()
        self.assertEqual(got["counts"], {"upwork": 3, "ojp": 3, "to_import": 6, "unmappable": 1,
                                         "unrecognized_status": 1})
        self.assertEqual(len(got["to_import"]), 6)

    def test_plan_writes_nothing(self):
        self.fixture_plan()
        self.assertEqual(self.all("SELECT COUNT(*) FROM jobs"), [(0,)])

    def test_unmappable_row_flagged_not_dropped(self):
        got = self.fixture_plan()
        self.assertEqual(len(got["unmappable"]), 1)
        bad = got["unmappable"][0]
        self.assertEqual((bad["site"], bad["row"]), ("ojp", 4))
        self.assertIn("link", bad["reason"])
        self.assertEqual(bad["data"]["Job Title"], "Demo Role With No Link")

    def test_reasons(self):
        rows = [ojp_row(**{"Date Applied": None}), ojp_row(**{"Date Applied": "soon"}),
                ojp_row(Status="Skipped"), ojp_row(Outcome="Not sent"),
                ojp_row(Source="LinkedIn", Link="https://www.linkedin.com/jobs/1"),
                ojp_row(Link=OJP + "900200"), ojp_row(Link=OJP + "900200")]
        got = migrate.plan([], rows)
        self.assertEqual(len(got["to_import"]), 1)
        words = ["date", "date", "not sent", "not sent", "OnlineJobs", "same job"]
        for item, word in zip(got["unmappable"], words):
            self.assertIn(word, item["reason"])
        self.assertEqual(len(got["unmappable"]), 6)

    def test_onlinejobs_link_wins_when_source_is_blank_and_lookalike_hosts_do_not(self):
        got = migrate.plan([], [ojp_row(Source=None),
                                ojp_row(Source=None, Link="https://onlinejobs.ph.example.test/1")])
        self.assertEqual((len(got["to_import"]), len(got["unmappable"])), (1, 1))


    def test_upwork_row_without_link_is_unmappable(self):
        for url in (None, "", "   "):
            got = migrate.plan([{"ts": "2026-10-01T00:00:00Z", "job_id": "~demo9", "url": url}], [])
            self.assertEqual(got["to_import"], [], url)
            self.assertEqual([u["reason"] for u in got["unmappable"]], ["no job link"], url)

    def test_status_words_match_the_whole_value_only(self):
        for text in ("not hired", "Not hired yet", "no interview", "never replied", "unseen"):
            got = migrate.plan([], [ojp_row(Status=text)])
            item = got["to_import"][0]
            self.assertEqual(item["stages"], [], text)
            self.assertIn("Old status: " + text, item["notes"])
            self.assertEqual(got["counts"]["unrecognized_status"], 1, text)


class ApplyTest(Base):
    def test_apply_creates_sent_events(self):
        result = migrate.apply(self.conn, self.fixture_plan())
        self.assertEqual(result, {"jobs": 6, "applications": 6, "events": 9, "skipped": 0})
        self.assertEqual(self.all("SELECT state, COUNT(*) FROM applications GROUP BY state"),
                         [("sent", 6)])
        self.assertEqual(self.all(
            "SELECT e.stage, e.source, COUNT(*) FROM events e GROUP BY 1, 2 ORDER BY 1, 2"),
            [("dead", "user", 1), ("interview", "user", 1), ("replied", "user", 1),
             ("sent", "ojp", 3), ("sent", "upwork", 3)])
        self.assertEqual(self.all("SELECT COUNT(*) FROM actions"), [(0,)])
        self.assertEqual(ledger.stuck(self.conn), [])

    def test_mapped_values(self):
        migrate.apply(self.conn, self.fixture_plan())
        row = self.conn.execute(
            "SELECT j.*, a.text_sent, a.notes, a.sent_at, a.follow_up FROM jobs j "
            "JOIN applications a ON a.job_pk = j.id WHERE j.job_id = '900001'").fetchone()
        self.assertEqual((row["site"], row["label"], row["cost"], row["cost_unit"], row["call"]),
                         ("ojp", "Demo Automation Assistant", 3, "ap", None))
        # Excel serial 46300 is 2026-10-05; a bare date is local noon.
        self.assertEqual((row["sent_at"], row["text_sent"]),
                         ("2026-10-05T04:00:00Z", "Demo letter one."))
        for bit in ("demo note", "Demo Co One", "$5/hr", "demo-1"):
            self.assertIn(bit, row["notes"])
        self.assertEqual(self.all("SELECT follow_up FROM applications a JOIN jobs j ON "
                                  "j.id=a.job_pk WHERE j.job_id='900002'"), [("2026-10-20",)])

    def test_upwork_raw_title_is_not_imported(self):
        migrate.apply(self.conn, self.fixture_plan())
        dump = "\n".join(self.conn.iterdump())
        self.assertNotIn("Demo raw title", dump)
        self.assertEqual(self.all(
            "SELECT label, cost, cost_unit FROM jobs WHERE site='upwork' ORDER BY job_id"),
            [("Demo: CRM cleanup for a made-up bakery", 12, "connects"),
             ("Demo: booking funnel for a made-up studio", 16, "connects"),
             ("Imported Upwork application", None, None)])
        self.assertEqual(self.all("SELECT notes FROM applications a JOIN jobs j ON j.id=a.job_pk "
                                  "WHERE j.job_id='~demo000000000003'"),
                         [("Old status: demo unknown wording",)])

    def test_reimport_is_idempotent(self):
        migrate.apply(self.conn, self.fixture_plan())
        before = list(self.conn.iterdump())
        again = migrate.apply(self.conn, self.fixture_plan())
        self.assertEqual(again, {"jobs": 0, "applications": 0, "events": 0, "skipped": 6})
        self.assertEqual(list(self.conn.iterdump()), before)

    def test_already_judged_job_keeps_its_values(self):
        with self.conn:
            self.conn.execute("INSERT INTO jobs (site, job_id, label, call) VALUES "
                              "('ojp', '900001', 'my label', 'park')")
        result = migrate.apply(self.conn, self.fixture_plan())
        self.assertEqual((result["jobs"], result["applications"]), (5, 6))
        self.assertEqual(self.all("SELECT label, call, cost FROM jobs WHERE job_id='900001'"),
                         [("my label", "park", 3)])

    def test_failure_writes_nothing(self):
        plan = self.fixture_plan()
        plan["to_import"][-1]["site"] = "bad-site"
        with self.assertRaises(Exception):
            migrate.apply(self.conn, plan)
        self.assertEqual(self.all("SELECT COUNT(*) FROM jobs"), [(0,)])


if __name__ == "__main__":
    unittest.main()
