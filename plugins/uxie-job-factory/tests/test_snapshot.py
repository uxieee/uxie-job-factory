from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ujf import db, funnel, ledger, retention, settings, snapshot  # noqa: E402

KEYS = ["taken_at", "earnings_total_gross", "earnings_total_net", "earnings_by_week",
        "earnings_last_28d_gross", "earnings_last_28d_net", "connects_balance",
        "connects_spent_week", "review_ratings", "jss", "ap_balance", "contracts"]


def contract(cid, job_id, gross=100.0, net=90.0):
    return {"contract_id": cid, "job_id": job_id, "earned_gross": gross, "earned_net": net}


def data(contracts=(), **kw):
    d = {"taken_at": "2026-11-26T04:00:00Z", "earnings_total_gross": 1240,
         "earnings_total_net": 1116,
         "earnings_by_week": [{"week_start": "2026-11-20", "gross": 300, "net": 270}],
         "earnings_last_28d_gross": 1240, "earnings_last_28d_net": 1116, "connects_balance": 80,
         "connects_spent_week": 126, "review_ratings": [5.0], "jss": None, "ap_balance": None,
         "contracts": list(contracts)}
    d.update(kw)
    return d


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.conn = db.connect(Path(self.tmp) / "t.sqlite")
        self.addCleanup(self.conn.close)

    def application(self, job_id, state="sent", site="upwork"):
        with self.conn:
            row = self.conn.execute("SELECT id FROM jobs WHERE site=? AND job_id=?",
                                    (site, job_id)).fetchone()
            job = row[0] if row else self.conn.execute(
                "INSERT INTO jobs (site, job_id) VALUES (?, ?)", (site, job_id)).lastrowid
        aid = ledger.create_draft(self.conn, job, "S", "T")
        if state != "drafted":
            ledger.mark_approved(self.conn, aid)
        if state in ("sent", "unknown"):
            ledger.on_send_result(self.conn, aid, True if state == "sent" else None)
        return aid

    def app(self, aid):
        return self.conn.execute("SELECT * FROM applications WHERE id=?", (aid,)).fetchone()

    def hired(self, aid):
        return [tuple(r) for r in self.conn.execute(
            "SELECT source, at FROM events WHERE application_id=? AND stage='hired'", (aid,))]

    def count(self):
        return self.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]

    def test_snapshot_rejects_missing_keys(self):
        for key in KEYS:
            bad = data()
            del bad[key]
            with self.assertRaisesRegex(ValueError, key):
                snapshot.write(self.conn, bad)
        for key in ("contract_id", "job_id", "earned_gross", "earned_net"):
            bad = contract("c", "~1")
            del bad[key]
            with self.assertRaisesRegex(ValueError, key):
                snapshot.write(self.conn, data([bad]))
        with self.assertRaisesRegex(ValueError, "week_start"):
            snapshot.write(self.conn, data(earnings_by_week=[{"gross": 1, "net": 1}]))
        self.assertEqual(self.count(), 0)

    def test_rejects_wrong_shapes_without_writing(self):
        aid = self.application("~1")
        for bad in (None, [], dict(data(), contracts={}), data(review_ratings="5"),
                    data(taken_at="yesterday"), data(earnings_by_week=None),
                    data([contract("c1", "~1"), "junk"]),
                    data([contract("c1", "~1", gross="lots")])):
            with self.assertRaises(ValueError):
                snapshot.write(self.conn, bad)
        self.assertEqual((self.count(), self.app(aid)["contract_id"]), (0, None))

    def test_unlisted_fields_are_not_stored(self):
        raw = dict(contract("c1", "~9"), client_name="Raw Client")
        snapshot.write(self.conn, data([raw], raw_mcp={"title": "Raw"}))
        payload = self.conn.execute("SELECT payload FROM snapshots").fetchone()[0]
        self.assertNotIn("Raw", payload)

    def test_snapshot_links_contract_to_application_and_adds_hired(self):
        aid = self.application("~1")
        sid = snapshot.write(self.conn, data([contract("c1", "~1", 500, 450)]))
        self.assertEqual(sid, 1)
        self.assertEqual((self.app(aid)["contract_id"], self.app(aid)["earned"]), ("c1", None))
        self.assertEqual(self.hired(aid), [("upwork", "2026-11-26T04:00:00Z")])
        snapshot.write(self.conn, data([contract("c1", "~1", 700, 630)],
                                       taken_at="2026-11-27T04:00:00Z"))
        self.assertEqual(self.hired(aid), [("upwork", "2026-11-26T04:00:00Z")])

    def test_upwork_earnings_are_not_copied_on_any_basis(self):
        aid = self.application("~1")
        for basis in ("gross", "net"):
            settings.set(self.conn, "goal_basis", basis)
            snapshot.write(self.conn, data([contract("c1", "~1", 100), contract("c2", "~1", 40)]))
            self.assertEqual((self.app(aid)["contract_id"], self.app(aid)["earned"]), ("c2", None))
        stored = snapshot.latest(self.conn)["contracts"]
        self.assertEqual([(c["application_id"], c["earned_gross"]) for c in stored],
                         [(aid, 100), (aid, 40)])

    def test_hired_event_uses_contract_start(self):
        aid = self.application("~1")
        with self.conn:
            self.conn.execute("UPDATE events SET at = '2026-08-01T00:00:00Z'")
        today = date(2026, 11, 26)
        snapshot.write(self.conn, data([dict(contract("c1", "~1"),
                                             started_at="2026-08-20T09:00:00+08:00")]))
        self.assertEqual(self.hired(aid), [("upwork", "2026-08-20T01:00:00Z")])
        self.assertEqual(funnel.week_counts(self.conn, today)["hired"], 0)
        self.assertEqual(snapshot.latest(self.conn)["contracts"][0]["started_at"],
                         "2026-08-20T01:00:00Z")
        snapshot.write(self.conn, data([dict(contract("c1", "~1"), started_at="2026-07-01")]))
        self.assertEqual(self.hired(aid), [("upwork", "2026-08-20T01:00:00Z")])

    def test_earliest_contract_start_wins_and_null_means_taken_at(self):
        two, none = self.application("~1"), self.application("~2")
        snapshot.write(self.conn, data([
            dict(contract("c1", "~1"), started_at="2026-10-05T00:00:00Z"),
            dict(contract("c2", "~1"), started_at="2026-09-05T00:00:00Z"),
            dict(contract("c3", "~2"), started_at=None)]))
        self.assertEqual(self.hired(two), [("upwork", "2026-09-05T00:00:00Z")])
        self.assertEqual(self.hired(none), [("upwork", "2026-11-26T04:00:00Z")])

    def test_bad_contract_start_is_rejected_without_writing(self):
        aid = self.application("~1")
        for bad in ("last month", 5, ""):
            with self.assertRaisesRegex(ValueError, "started_at"):
                snapshot.write(self.conn, data([dict(contract("c1", "~1"), started_at=bad)]))
        self.assertEqual((self.count(), self.hired(aid)), (0, []))

    def test_nothing_crashes_after_the_only_snapshot_ages_out(self):
        self.application("~1")
        snapshot.write(self.conn, data([contract("c1", "~1")]))
        retention.prune(self.conn, now=datetime(2027, 1, 1, tzinfo=timezone.utc))
        self.assertIsNone(snapshot.latest(self.conn))
        self.assertEqual(snapshot.unlinked_contracts(snapshot.latest(self.conn)), [])
        snapshot.write(self.conn, data(taken_at="2027-01-01T00:00:00Z"))

    def test_unlinked_contract_reported(self):
        self.application("~1")
        drafted = self.application("~2", state="drafted")
        self.application("~3", site="ojp")
        contracts = [contract("c1", "~1"), contract("c2", "~2"), contract("c3", "~3"),
                     contract("c4", "~404"), contract("c5", None)]
        snapshot.write(self.conn, data(contracts))
        got = snapshot.unlinked_contracts(snapshot.latest(self.conn))
        self.assertEqual([c["contract_id"] for c in got], ["c2", "c3", "c4", "c5"])
        self.assertEqual((self.app(drafted)["contract_id"], self.hired(drafted)), (None, []))

    def test_unknown_application_is_linked_and_state_left_to_readback(self):
        aid = self.application("~1", state="unknown")
        snapshot.write(self.conn, data([contract("c1", "~1")]))
        self.assertEqual((self.app(aid)["contract_id"], self.app(aid)["state"]), ("c1", "unknown"))

    def test_input_is_not_changed(self):
        self.application("~1")
        d = data([contract("c1", "~1")])
        snapshot.write(self.conn, d)
        self.assertEqual(d, data([contract("c1", "~1")]))

    def test_latest(self):
        self.assertIsNone(snapshot.latest(self.conn))
        snapshot.write(self.conn, data(taken_at="2026-11-26T04:00:00Z", connects_balance=1))
        snapshot.write(self.conn, data(taken_at="2026-11-20T04:00:00+08:00", connects_balance=2))
        self.assertEqual(snapshot.latest(self.conn)["connects_balance"], 1)
        self.assertEqual(
            [r[0] for r in self.conn.execute("SELECT taken_at FROM snapshots ORDER BY id")],
            ["2026-11-26T04:00:00Z", "2026-11-19T20:00:00Z"])


if __name__ == "__main__":
    unittest.main()
