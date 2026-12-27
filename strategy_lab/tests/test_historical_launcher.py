"""Generated collector-shaped inputs only. No external authority simulated as real."""
import hashlib
import json
import sys
import unittest
from contextlib import chdir
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from strategy_lab import historical_launcher as host, historical_runner as h
from strategy_lab.historical_packager import prepare
from strategy_lab.historical_journal import Journal, reconcile
from strategy_lab.runner import canonical, digest

REV = "a" * 40


def generated():
    old, new = [(ROOT / "manifests" / f"crypto_daily{x}_v1.json").read_bytes()
                for x in ("", "_common_window_candidate")]
    original = json.loads(old)
    series = {}
    candidate = {}
    for j, s in enumerate(h.ASSETS):
        rows = []
        first = date(2021, 6, 17) if j == 2 else date(2021, 1, 1)
        for i in range((date(2026, 12, 27) - first).days):
            p = 100.0 + (i * (j+1)) % 13
            rows.append(dict(timestamp=str(first + timedelta(days=i))+"T00:00:00Z",
                             open=p, high=p, low=p, close=p, volume=10.0))
        series[s] = rows
        candidate[s] = digest([r for r in rows if r["timestamp"] >= "2021-06-17"])
    hashes = {s: digest(v) for s, v in series.items()}
    snap = dict(manifest_id=original["manifest_id"], manifest_sha256=digest(original),
                source=h.SOURCE, series=series, data_status="blocked", backtest_approved=False,
                retrieval_started_at="generated", retrieval_finished_at="generated",
                coverage={s: dict(normalized_sha256=v) for s, v in hashes.items()})
    raw = canonical(snap) + b"\n"
    pins = dict(source_snapshot_sha256=hashlib.sha256(raw).hexdigest(),
                source_manifest_sha256=digest(original), source_series_sha256=hashes,
                candidate_manifest_sha256=digest(json.loads(new)), series_sha256=candidate)
    return raw, old, new, canonical(pins)


class Offline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = generated()
        cls.dev = prepare("DEV", *cls.inputs)
        cls.val = prepare("VAL", *cls.inputs)
        cls.release = host._release("DEV", cls.dev[1], REV)

    def setUp(self):
        self.enterContext(chdir(self.enterContext(TemporaryDirectory())))

    def stage(self, *args):
        return host._stage(*args, recorded=self.inputs[-1])

    def test_bad_lineage(self):
        pins = json.loads(self.inputs[-1])
        pins["source_snapshot_sha256"] = "0"*64
        with self.assertRaises(ValueError):
            host._stage("DEV", *self.dev, REV, canonical(self.release), recorded=canonical(pins))
        self.assertEqual(self.audit()["status"], "refused")

    def test_wrong_release(self):
        with self.assertRaises(ValueError):
            self.stage("DEV", *self.dev, REV, canonical(host._release("VAL", self.val[1], REV)))
        with self.assertRaises(ValueError):
            self.stage("VAL", *self.val, REV, canonical(self.release), (*self.dev, "0"*64))

    def test_packages(self):
        for pair, size, last in [(self.dev, 928, "2023-12-31"), (self.val, 465, "2024-12-31")]:
            for rows in json.loads(pair[0])["series"].values():
                self.assertEqual(len(rows), size)
                self.assertEqual(rows[-1]["timestamp"][:10], last)
        raw, old, new, pins = self.inputs
        for args in [(raw, old+b" ", new, pins), (raw, old, new+b" ", pins),
                     (raw, old, new, b"{}"), (raw+b" ", old, new, pins)]:
            with self.assertRaises(ValueError):
                prepare("DEV", *args)
        for mutation in ("source", "extra", "type", "price", "grid", "coverage"):
            obj = json.loads(raw)
            rows = obj["series"][h.ASSETS[0]]
            if mutation == "source":
                obj["source"] = "other"
            elif mutation == "extra":
                rows.append(rows[-1])
            elif mutation == "type":
                rows[0]["volume"] = 10
            elif mutation == "price":
                rows[-1]["volume"] = 11.0
            elif mutation == "grid":
                rows.pop(0)
            else:
                obj["coverage"][h.ASSETS[0]]["normalized_sha256"] = ""
            with self.assertRaises(ValueError):
                prepare("DEV", canonical(obj)+b"\n", old, new, pins)

    def test_stages(self):
        receipt = self.stage("DEV", *self.dev, REV, canonical(self.release))
        with self.assertRaises(FileExistsError):
            self.stage("DEV", *self.dev, REV, canonical(self.release))
        with self.assertRaises(ValueError):
            reconcile("DEV", self.release, *self.dev, "wrong")
        val = host._release("VAL", self.val[1], REV, receipt)
        final = self.stage("VAL", *self.val, REV, canonical(val), (*self.dev, receipt))
        self.assertNotEqual(final, receipt)
        for stage in ("DEV", "VAL"):
            self.assertEqual(len(list(Path(stage).glob("*.json"))), 48)
        target = Path("DEV/00.json")
        target.write_bytes(Path("DEV/01.json").read_bytes())
        with self.assertRaises(ValueError):
            reconcile("DEV", self.release, *self.dev, receipt)
        target.unlink()
        with self.assertRaises(FileNotFoundError):
            reconcile("DEV", self.release, *self.dev, receipt)

    def test_binding(self):
        a, b = [h._compute("DEV", *self.dev, key) for key in (h.IDS[8], h.IDS[32])]
        other = h._compute("VAL", *self.val, h.IDS[56])
        for swapped in (b, other):
            for fields in (("result", "result_sha256"), ("envelope", "envelope_sha256"),
                           tuple(a)):
                raw = canonical(dict(a, **{k: swapped[k] for k in fields}))
                with self.assertRaises(ValueError):
                    h.verify("DEV", *self.dev, h.IDS[8], raw)
        raw = canonical(a)
        for package, record, key, data in [
                (*self.dev, h.IDS[8], raw[:-1]), (*self.dev, h.IDS[9], raw),
                (self.val[0], self.dev[1], h.IDS[8], raw),
                (self.dev[0], self.dev[1].replace(b"data.py", b"stale.py"), h.IDS[8], raw)]:
            with self.assertRaises(ValueError):
                h.verify("DEV", package, record, key, data)

    def test_refusals(self):
        with self.assertRaises(PermissionError):
            host.h.launch({"approved": True})
        with self.assertRaises(ValueError):
            self.stage("VAL", *self.val, REV, canonical(host._release("VAL", self.val[1], REV)))
        with self.assertRaises(ValueError):
            self.stage("DEV", *self.dev, "b"*40, canonical(self.release))
        self.assertEqual(self.audit()["status"], "refused")

    def audit(self):
        return reconcile("DEV", self.release, *self.dev)

    def test_crash(self):
        j = Journal("DEV", self.release)
        j.reserve(h.IDS[0])
        Path("DEV/00.json").write_bytes(b"{")
        report = self.audit()
        self.assertEqual(report["status"], "interrupted")
        self.assertEqual(report["missing"], list(h.IDS[:48]))
        self.assertEqual(report["uncommitted"], ["00.json"])
        with self.assertRaises(FileExistsError):
            j.publish(*self.dev, b"{}")
        self.assertEqual(Path("DEV/00.json").read_bytes(), b"{")
        j.log.write_bytes(j.log.read_bytes().replace(b"started", b"changed"))
        with self.assertRaises(ValueError):
            self.audit()

    def test_duplicate(self):
        j = Journal("DEV", self.release)
        j.reserve(h.IDS[0])
        with self.assertRaises(PermissionError):
            j.reserve(h.IDS[0])
        self.assertEqual(self.audit()["status"], "refused")

    def test_wrong_scope(self):
        with self.assertRaises(PermissionError):
            Journal("DEV", self.release).reserve(h.IDS[-1])

    def test_interrupt(self):
        with patch.object(h, "_compute", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.stage("DEV", *self.dev, REV, canonical(self.release))
        self.assertEqual(self.audit()["status"], "interrupted")

    def test_failure(self):
        with patch.object(h, "_compute", return_value={}), self.assertRaises(ValueError):
            self.stage("DEV", *self.dev, REV, canonical(self.release))
        self.assertEqual(self.audit()["status"], "failed")
