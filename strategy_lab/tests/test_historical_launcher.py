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


def grant(stage, frozen, receipt=None):
    return host._release(stage, frozen, host.manifest(ROOT, REV), "trial-" + stage.lower(),
                         receipt, mode="test")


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
        cls.prepared = prepare("DEV", *cls.inputs)
        cls.dev = host.fixture("DEV")[:2]
        cls.lineage = host.fixture("DEV")[2]
        cls.prepared_val = prepare("VAL", *cls.inputs)
        cls.val = host.fixture("VAL")[:2]
        cls.pins = host.manifest(ROOT, REV)
        cls.release = grant("DEV", cls.dev[1])

    def setUp(self):
        self.enterContext(chdir(self.enterContext(TemporaryDirectory())))

    def stage(self, *args):
        return host._stage(*args, recorded=self.lineage, pins=self.pins,
                           run_id="trial-" + args[0].lower(), mode="test")

    def test_bad_lineage(self):
        pins = json.loads(self.lineage)
        pins["source_snapshot_sha256"] = "0"*64
        with self.assertRaises(ValueError):
            host._stage("DEV", *self.dev, REV, canonical(self.release), recorded=canonical(pins),
                        pins=self.pins, run_id="trial-dev", mode="test")
        self.assertEqual(self.audit()["status"], "refused")

    def test_wrong_release(self):
        with self.assertRaises(ValueError):
            self.stage("DEV", *self.dev, REV, canonical(grant("VAL", self.val[1])))
        with self.assertRaises(ValueError):
            self.stage("VAL", *self.val, REV, canonical(self.release), (*self.dev, "0"*64))

    def test_packages(self):
        for pair, size, last in [(self.prepared, 928, "2023-12-31"), (self.prepared_val, 465, "2024-12-31")]:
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
        val = grant("VAL", self.val[1], receipt)
        final = self.stage("VAL", *self.val, REV, canonical(val), (*self.dev, receipt))
        self.assertNotEqual(final, receipt)
        for stage in ("DEV", "VAL"):
            self.assertEqual(len(list(Path(stage).glob("*.json"))), 48)
        with self.assertRaisesRegex(ValueError, "DEV lineage"):
            host._prior(*self.dev, receipt, "different", REV, Path("."))
        extra = Path("DEV/extra")
        extra.touch()
        with self.assertRaises(ValueError):
            reconcile("DEV", self.release, *self.dev, receipt)
        extra.unlink()
        with patch.object(h, "_runtime", side_effect=AssertionError):
            reconcile("DEV", self.release, *self.dev, receipt)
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
                (self.dev[0], self.dev[1].replace(b"warmup", b"stale"), h.IDS[8], raw)]:
            with self.assertRaises(ValueError):
                h.verify("DEV", package, record, key, data)

    def test_refusals(self):
        with self.assertRaises(PermissionError):
            host.h.launch({"approved": True})
        with self.assertRaises(ValueError):
            self.stage("VAL", *self.val, REV, canonical(grant("VAL", self.val[1])))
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

    def test_chain(self):
        j = Journal("DEV", self.release)
        j.reserve(h.IDS[0])
        first, second = j.log.read_bytes().splitlines()
        row = json.loads(second)
        row["entry"]["previous"] = "0"*64
        row["sha256"] = digest(row["entry"])
        j.log.write_bytes(first+b"\n"+canonical(row)+b"\n")
        with self.assertRaises(ValueError):
            self.audit()

    def test_release_digest(self):
        j = Journal("DEV", self.release)
        self.assertEqual(json.loads(j.log.read_bytes())["entry"]["value"]["release"],
                         digest(self.release))

    def test_order(self):
        with self.assertRaises(PermissionError):
            Journal("DEV", self.release).reserve(h.IDS[1])

    def test_attestation(self):
        self.assertEqual(self.pins["host"]["historical_journal.py"],
                         hashlib.sha256((ROOT/"historical_journal.py").read_bytes()).hexdigest())
        self.assertEqual(h._runtime()["executable"],
                         hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest())
        with patch.object(h, "_runtime", side_effect=AssertionError):
            self.assertEqual(prepare("DEV", *self.inputs), self.prepared)

    def test_runtime_refused(self):
        for k in ("python", "executable", "modules"):
            bad = json.loads(canonical(self.pins))
            bad["runtime"][k] = "stale"
            with chdir(self.enterContext(TemporaryDirectory())), self.assertRaisesRegex(
                    ValueError, "execution pins"):
                host._stage("DEV", *self.dev, REV, canonical(dict(self.release, **bad)),
                            recorded=self.lineage, pins=bad, run_id="trial-dev", mode="test")

    def test_run_identity(self):
        with patch("strategy_lab.historical_journal.utc", return_value="fixed"):
            j = Journal("DEV", self.release)
            with chdir(self.enterContext(TemporaryDirectory())):
                other = Journal("DEV", dict(self.release, run_id="different"))
                self.assertNotEqual(j.tip, other.tip)

    def test_prior(self):
        j = Journal("DEV", self.release)
        with self.assertRaises(ValueError):
            host._prior(*self.dev, j.tip, json.loads(self.dev[1])["origin"], REV, Path("."))


    def test_reader_digest(self):
        j = Journal("DEV", self.release)
        j.reserve(h.IDS[0])
        rows = list(map(json.loads, j.log.read_bytes().splitlines()))
        rows[0]["entry"]["value"]["release"] = "0"*64
        for rechain in (False, True):
            if rechain:
                tip = None
                for row in rows:
                    row["entry"]["previous"] = tip
                    tip = row["sha256"] = digest(row["entry"])
            j.log.write_bytes(b"".join(canonical(r)+b"\n" for r in rows))
            with self.assertRaises(ValueError):
                self.audit()

    def test_dispatch(self):
        release = dict(self.release, mode="sandbox")
        with patch.object(host, "sandbox", side_effect=[b"", PermissionError]) as worker, \
                patch.object(h, "_compute", side_effect=AssertionError), self.assertRaises(PermissionError):
            host._stage("DEV", *self.dev, REV, canonical(release), recorded=self.lineage,
                        pins=self.pins, run_id="trial-dev", mode="sandbox")
        self.assertEqual(worker.call_count, 2)

    def test_generated_dev_cannot_release_history(self):
        for mode in ("sandbox", "test"):
            with chdir(self.enterContext(TemporaryDirectory())):
                prior = dict(self.release, mode=mode)
                journal = Journal("DEV", prior)
                with patch.object(host, "sandbox", side_effect=AssertionError), self.assertRaisesRegex(
                        ValueError, "DEV provenance"):
                    host._stage("VAL", *self.prepared_val, REV,
                        canonical(dict(self.release, run_id="trial-val")),
                        (*self.dev, journal.tip), recorded=self.inputs[-1], pins=self.pins,
                        run_id="trial-val", mode="sandbox", classification="historical-v1")

    def test_history(self):
        from argparse import Namespace
        raw, old, new, lineage = self.inputs
        for n, data in zip(("source", "original", "candidate"), self.inputs):
            Path(n).write_bytes(data)
        args = Namespace(revision=REV, action="prepare-history", stage="DEV", scope="historical-v1",
                         run_id="prep-dev", source=Path("source"), original=Path("original"),
                         candidate=Path("candidate"), approval=Path("grant"), package=Path("pkg"))
        acceptance = dict(pins=self.pins, origin=digest(json.loads(lineage)),
                          isolation="accepted-bwrap", deployment="reviewed")
        custody = dict(lineage=lineage, acceptance=canonical(acceptance))
        def permit(grant):
            args.approval.write_bytes(canonical(grant))
            custody["permit"] = canonical(dict(action=args.action, stage=args.stage,
                run_id=args.run_id, acceptance=digest(acceptance), grant=digest(grant)))
        permit(dict(action=args.action, stage=args.stage, scope=args.scope, pins=self.pins,
                    run_id=args.run_id, acceptance=digest(acceptance)))
        registry = Path.cwd()/"registry"
        registry.mkdir()
        with patch.object(host, "REGISTRY", registry), patch.object(host, "trusted",
                side_effect=custody.__getitem__), patch.object(h, "_compute", side_effect=AssertionError):
            with patch.dict(custody, lineage=self.lineage), self.assertRaises(ValueError):
                host.execute(args, self.pins)
            with patch.dict(custody, permit=b"{}"), self.assertRaises(ValueError):
                host.execute(args, self.pins)
            host.execute(args, self.pins)
            self.assertEqual(Path("pkg/package").read_bytes(), self.prepared[0])
            with self.assertRaises(FileExistsError):
                host.execute(args, self.pins)
            args.action, args.run_id, args.registry = "launch-history", "trial-dev", registry
            args.dev_id = args.dev_receipt = None
            args.mode = "test"
            with self.assertRaises(ValueError):
                host.execute(args, self.pins)
            args.mode = "sandbox"
            release = host._release("DEV", self.prepared[1], self.pins, args.run_id,
                                    mode="sandbox", classification=args.scope)
            permit(dict(release, classification="generated-v1"))
            with self.assertRaisesRegex(ValueError, "historical grant"):
                host.execute(args, self.pins)
            permit(release)
            with patch.dict(custody, lineage=canonical(dict(json.loads(lineage),
                    source_snapshot_sha256="0"*64))), self.assertRaisesRegex(
                        ValueError, "deployment acceptance"):
                host.execute(args, self.pins)
            with patch.object(host, "sandbox", side_effect=PermissionError) as worker, \
                    self.assertRaises(PermissionError):
                host.execute(args, self.pins)
            worker.assert_called_once_with()
            self.assertFalse(list(registry.glob("run-*/*/00.json")))

class Commands(unittest.TestCase):
    def setUp(self):
        import shutil
        self.enterContext(chdir(self.enterContext(TemporaryDirectory())))
        self.root = Path.cwd()/"export"/"strategy_lab"
        self.root.mkdir(parents=True)
        for name in host.HOST + host.WORKER:
            shutil.copyfile(ROOT/name, self.root/name)
        self.pins = host.manifest(ROOT, REV)
        Path("pins").write_bytes(canonical(self.pins))
        Path("registry").mkdir()

    def test_revision(self):
        for revision in ("a"*39, "g"*40, "A"*40):
            with self.assertRaisesRegex(ValueError, "revision format"):
                host.check_pins(self.root, revision, dict(self.pins, revision=revision))
        with self.assertRaisesRegex(ValueError, "external pins"):
            host.check_pins(self.root, "f"*40, self.pins)
        (self.root/"extra.py").touch()
        with self.assertRaisesRegex(ValueError, "file set"):
            host.check_pins(self.root, REV, self.pins)
        (self.root/"extra.py").unlink()
        (self.root/"data.py").write_text("raise AssertionError")
        with self.assertRaisesRegex(ValueError, "external pins"):
            host.check_pins(self.root, REV, self.pins)

    def command(self, action, stage, *extra, error=None, scope="generated-v1"):
        import subprocess
        args = [sys.executable, "-ISB", self.root/"historical_launcher.py", action,
                "--stage", stage, "--scope", scope, "--revision", REV, "--pins", "pins",
                "--approval", "grant", "--package", stage, *extra]
        p = subprocess.run(args, capture_output=True, text=True)
        if error:
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(error, p.stderr)
        else:
            self.assertEqual(p.returncode, 0, p.stderr)

    def prepare(self, stage):
        Path("grant").write_bytes(canonical(dict(action="prepare", scope="generated-v1",
                                                stage=stage, pins=self.pins)))
        self.command("prepare", stage)

    def test_refused(self):
        self.command("prepare", "DEV", scope="real", error="invalid choice")
        self.prepare("DEV")
        opts = ["--mode", "test", "--registry", "registry", "--run-id"]
        Path("grant").write_bytes(b"{")
        self.command("launch", "DEV", *opts, "malformed", error="JSONDecodeError")
        self.command("launch", "DEV", *opts, "malformed", error="FileExistsError")
        Path("grant").write_bytes(canonical(grant("VAL", host.fixture("VAL")[1])))
        self.command("launch", "DEV", *opts, "trial-val", error="ValueError: grant")
        Path("DEV/package").write_bytes(b"{}")
        self.command("launch", "DEV", *opts, "modified", error="generated package only")
        self.assertFalse(list(Path("registry").glob("run-*/*/00.json")))
        logs = list(Path("registry").glob("attempt-*"))
        self.assertEqual(len(logs), 4)
        for log in logs:
            start, end = map(json.loads, log.read_bytes().splitlines())
            self.assertEqual(end["status"], "refused")
            self.assertEqual(end["previous"], digest(start))

    def test_commands(self):
        receipt = None
        values = []
        for stage in ("DEV", "VAL"):
            self.prepare(stage)
            release = grant(stage, Path(stage, "freeze").read_bytes(), receipt)
            Path("grant").write_bytes(canonical(release))
            opts = ["--dev-id", "trial-dev", "--dev-receipt", receipt] if receipt else []
            self.command("launch", stage, "--mode", "test", "--registry", "registry",
                         "--run-id", release["run_id"], *opts)
            directory = Path("registry", "run-"+release["run_id"])
            receipt = (directory/"receipt").read_text()
            for i in range(48):
                obj = json.loads((directory/stage/f"{i:02}.json").read_bytes())
                self.assertEqual(obj["envelope"]["release"], release)
                values.append(digest(obj["result"]))
        self.assertEqual(hashlib.sha256(("".join(v+"\n" for v in values)).encode()).hexdigest(),
                         "7895c2c650f743e2f92d7e0aafe1bd44faa330faf031c8a1489ed3bd3e2e662e")

    def test_external_pins_before_import(self):
        self.prepare("DEV")
        opts = ["--mode", "test", "--registry", "registry", "--run-id", "trial-dev"]
        wrong = dict(self.pins, revision="f"*40)
        Path("pins").write_bytes(canonical(wrong))
        release = grant("DEV", Path("DEV/freeze").read_bytes())
        Path("grant").write_bytes(canonical(dict(release, **wrong)))
        self.command("launch", "DEV", *opts, error="external pins")
        Path("pins").write_bytes(canonical(self.pins))
        (self.root/"__init__.py").write_text("raise AssertionError")
        self.command("launch", "DEV", *opts, error="external pins")
        self.assertFalse(list(Path("registry").iterdir()))

    def test_sandbox_refusal(self):
        self.prepare("DEV")
        release = dict(grant("DEV", Path("DEV/freeze").read_bytes()), mode="sandbox")
        Path("grant").write_bytes(canonical(release))
        args = host.argparse.Namespace(action="launch", stage="DEV", mode="sandbox",
            package=Path("DEV"), registry=Path("registry"), approval=Path("grant"),
            revision=REV, run_id="trial-dev", dev_id=None, dev_receipt=None)
        with patch.object(host, "sandbox", side_effect=PermissionError), \
                patch.object(h, "_compute") as compute, self.assertRaises(PermissionError):
            host.execute(args, self.pins)
        compute.assert_not_called()
        lines = Path("registry/run-trial-dev/DEV/journal.jsonl").read_bytes().splitlines()
        self.assertEqual([json.loads(l)["entry"]["event"] for l in lines], ["planned", "refused"])

    def test_import_sibling_and_links(self):
        marker = Path.cwd()/"loaded"
        for path in (self.root.parent/"uuid.py", self.root.parent/"unrelated"):
            path.write_text(f"open({str(marker)!r},'w').close()")
            self.command("prepare", "DEV", error="import root")
            self.assertFalse(marker.exists())
            path.unlink()
        (self.root/"data.py").unlink()
        (self.root/"data.py").symlink_to(ROOT/"data.py")
        self.command("prepare", "DEV", error="file set")

    def test_preparation_mismatch(self):
        Path("grant").write_bytes(canonical(dict(action="prepare", scope="generated-v1",
                                                stage="VAL", pins=self.pins)))
        self.command("prepare", "DEV", error="preparation grant")
        self.assertFalse(Path("DEV").exists())

    def test_boundary(self):
        self.prepare("DEV")
        self.prepare("VAL")
        release = grant("DEV", Path("DEV/freeze").read_bytes())
        Path("grant").write_bytes(canonical(release))
        self.command("launch", "DEV", "--mode", "test", "--registry", "registry",
                     "--run-id", "trial-dev")
        directory = Path("registry/run-trial-dev")
        receipt = (directory/"receipt").read_text()
        pair = host.fixture("DEV")[:2]
        origin = json.loads(pair[1])["origin"]
        with self.assertRaisesRegex(ValueError, "DEV provenance"):
            host._prior(*pair, receipt, origin, REV, directory, classification="historical-v1")
        with self.assertRaisesRegex(ValueError, "DEV approval"):
            host._prior(*pair, receipt, origin, "b"*40, directory)
        val = dict(grant("VAL", Path("VAL/freeze").read_bytes(), receipt), mode="sandbox")
        Path("grant").write_bytes(canonical(val))
        self.command("launch", "VAL", "--mode", "sandbox", "--registry", "registry",
                     "--run-id", "trial-val", "--dev-id", "trial-dev",
                     "--dev-receipt", receipt, error="DEV provenance")
        (directory/"receipt").write_text("0"*64)
        with self.assertRaisesRegex(ValueError, "stored receipt"):
            host._prior(*pair, receipt, origin, REV, directory)
        (directory/"receipt").write_text(receipt)
        log = directory/"DEV/journal.jsonl"
        rows = list(map(json.loads, log.read_bytes().splitlines()))
        rows[0]["entry"]["value"]["approval"]["scope"] = "VAL"
        log.write_bytes(canonical(rows[0])+b"\n")
        with self.assertRaisesRegex(ValueError, "DEV approval"):
            host._prior(*pair, receipt, origin, REV, directory)


class Probe(unittest.TestCase):
    def test_adapter(self):
        import os
        from types import SimpleNamespace
        with patch.object(sys, "executable", "/usr/bin/python3"), \
                patch.object(host.subprocess, "run") as call:
            host.sandbox(b"fixture")
        cmd = call.call_args.args[0]
        self.assertIn("--unshare-net", cmd)
        self.assertIn("--clearenv", cmd)
        self.assertEqual(cmd[cmd.index("--chdir")+1], "/")
        self.assertNotIn("--bind", cmd)
        self.assertEqual(cmd.count("--ro-bind"), 3 + len(host.WORKER))
        self.assertIn(host.CANARIES.split("check(not Path")[0], cmd[-1])
        # Execute the shipped checks with generated observations. Never connect.
        code = cmd[-1].split("sys.path.append")[0]
        def probe(pwd="/", cwd="/", secret=False, visible=False, writable="", net=False,
                  access=os.O_RDONLY, locale="C.UTF-8"):
            env = dict(PWD=pwd, LC_CTYPE=locale)
            if secret:
                env["UNEXPECTED"] = "canary"
            system = SimpleNamespace(environ=env, getcwd=lambda: cwd, listdir=lambda _: ["code"],
                O_ACCMODE=os.O_ACCMODE, O_RDONLY=os.O_RDONLY, ST_RDONLY=os.ST_RDONLY,
                statvfs=lambda p: SimpleNamespace(f_flag=0 if p == writable else os.ST_RDONLY),
                fstat=unavailable)
            modules = dict(os=system, fcntl=SimpleNamespace(F_GETFL=3, fcntl=lambda *_: access),
                resource=SimpleNamespace(RLIMIT_FSIZE=1, setrlimit=lambda *_: None),
                pathlib=SimpleNamespace(Path=lambda _: SimpleNamespace(exists=lambda: visible)),
                socket=SimpleNamespace(if_nameindex=lambda: [(1, "eth0" if net else "lo")],
                                       socket=lambda: SimpleNamespace(connect=unavailable)))
            with patch.dict(sys.modules, modules):
                exec(code, {})
        def unavailable(*_):
            raise OSError(101, "generated")
        probe()
        for case in (dict(pwd="/host"), dict(cwd="/host"), dict(secret=True), dict(net=True),
                     dict(visible=True), dict(writable="/code"), dict(access=os.O_RDWR),
                     dict(writable="/code/strategy_lab/data.py"), dict(locale="other")):
            with self.subTest(case=case), self.assertRaises(PermissionError):
                probe(**case)
