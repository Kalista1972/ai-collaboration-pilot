"""Trusted bootstrap. Verify this script externally before starting it with -ISB."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HOST = ("historical_launcher.py", "historical_packager.py", "historical_journal.py")
WORKER = ("__init__.py", "historical_runner.py", "runner.py",
          "benchmarks.py", "backtest.py", "data.py")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(root, revision):
    return dict(revision=revision, host={n: sha(root/n) for n in HOST},
                runtime=dict(python=sys.version, implementation=sys.implementation.name,
                             executable=sha(Path(sys.executable)), platform=sys.platform,
                             modules={n: sha(root/n) for n in WORKER}))


def check_pins(root, revision, pins):
    require(re.fullmatch("[0-9a-f]{40}", revision), "revision format")
    require(root == root.resolve(strict=True) and root.is_absolute()
            and list(root.parent.iterdir()) == [root], "import root")
    require(root.name == "strategy_lab" and not root.is_symlink()
            and {p.name for p in root.iterdir()} == set(HOST + WORKER)
            and all(p.is_file() and not p.is_symlink() for p in root.iterdir()), "file set")
    require(pins == manifest(root, revision), "external pins")


if __name__ != "__main__":
    from . import historical_runner as h
    from .historical_journal import Journal, reconcile, _write, utc
    from .runner import canonical, digest
    from .historical_packager import fixture, prepare, check_origin


def _release(scope, frozen, pins, run_id, dev_receipt=None, *, mode, classification="generated-v1"):
    return dict(**pins, classification=classification, scope=scope, run_id=run_id, mode=mode,
                freeze=digest(h._decode(frozen)), dev_receipt=dev_receipt)


def _prior(package, frozen, receipt, origin, revision, directory, *,
           mode="test", classification="generated-v1"):
    require(not directory.is_symlink() and not (directory/"receipt").is_symlink(), "DEV path")
    line = (directory / "DEV/journal.jsonl").read_bytes().splitlines()[0]
    prior = h._decode(line)["entry"]["value"]["approval"]
    if directory != Path("."):
        require(directory.name == "run-" + prior["run_id"]
                and (directory/"receipt").read_bytes() == receipt.encode(), "stored receipt")
    require(prior["mode"] == mode and prior["classification"] == classification
            and prior["dev_receipt"] is None and re.fullmatch("[a-z0-9-]{8,64}", prior["run_id"]),
            "DEV provenance")
    if classification == "historical-v1":
        require(trusted("dev-grant") == canonical(prior)
                and trusted("dev-receipt") == receipt.encode(), "external DEV closeout")
    current = manifest(Path(__file__).parent, revision)
    require(prior["host"] == current["host"]
            and prior["runtime"]["modules"] == current["runtime"]["modules"], "DEV code")
    require(prior["scope"] == "DEV" and prior["revision"] == revision
            and prior["freeze"] == digest(h._decode(frozen)), "DEV approval")
    require(re.fullmatch("[0-9a-f]{64}", receipt), "DEV receipt")
    reconcile("DEV", prior, package, frozen, receipt, directory=directory)
    require(h._decode(frozen)["origin"] == origin, "DEV lineage")


def _stage(scope, package, frozen, revision, approval, dev=None, *,
           recorded, pins, run_id, mode, directory=Path("."), classification="generated-v1",
           authority=None):
    release = h._decode(approval)
    journal = Journal(scope, release)
    status = "refused"
    try:
        _, record = h._check(scope, package, frozen)
        lineage = h._decode(recorded)
        h._require(set(lineage) == {"source_snapshot_sha256", "source_manifest_sha256",
                                   "candidate_manifest_sha256", "source_series_sha256",
                                   "series_sha256"} and digest(lineage) == record["origin"])
        require(re.fullmatch("[0-9a-f]{40}", revision), "revision format")
        require(pins == manifest(Path(__file__).parent, revision)
                and pins["runtime"] == h._runtime(), "execution pins")
        require(mode in ("test", "sandbox") and re.fullmatch("[a-z0-9-]{8,64}", run_id),
                "attempt")
        receipt = None
        if scope == "VAL":
            h._require(dev is not None)
            prior_package, prior_frozen, receipt = dev
            _prior(prior_package, prior_frozen, receipt, record["origin"], revision, directory,
                   mode=mode, classification=classification)
        else:
            h._require(dev is None)
        expected = _release(scope, frozen, pins, run_id, receipt, mode=mode,
                            classification=classification)
        require(approval == canonical(expected), "grant")
        if classification == "generated-v1":
            require((package, frozen, recorded) == fixture(scope), "generated package only")
        else:
            require(classification == "historical-v1" and mode == "sandbox"
                    and authority == digest(expected), "deployment")
            check_origin(recorded)

        if mode == "sandbox":
            sandbox()
        status = "failed"
        for key in journal.ids:
            journal.reserve(key)
            if mode == "test":
                raw = canonical(h._compute(scope, package, frozen, key, release=release))
            else:
                raw = sandbox(canonical(dict(package=h._decode(package),
                                             frozen=record, key=key, release=release)))
            journal.publish(package, frozen, raw)
        journal.finish()
        return reconcile(scope, release, package, frozen, journal.tip)["receipt"]
    except BaseException as exc:
        if not journal.closed:
            journal.stop("interrupted" if isinstance(exc, (KeyboardInterrupt, SystemExit))
                         else status)
        raise


# No host filesystem, credentials or network in the worker. Only pipes and
# one bounded output file descriptor. Run the same probes in every cell.
CANARIES = """
import os, sys, resource, socket, fcntl
from pathlib import Path
resource.setrlimit(resource.RLIMIT_FSIZE, (8388608, 8388608))
def check(ok):
    if not ok:
        raise PermissionError("worker preflight")
check(os.getcwd() == '/')
check(dict(os.environ) == {'PWD': '/', 'LC_CTYPE': 'C.UTF-8'})
check(fcntl.fcntl(0, fcntl.F_GETFL) & os.O_ACCMODE == os.O_RDONLY)
check(not Path('/outside').exists())
check(set(os.listdir('/')) <= {'usr','lib','lib64','code'})

for fd in range(3,256):
    try: os.fstat(fd)
    except OSError: continue
    raise PermissionError("descriptor")
for path in ('/', '/code', '/code/strategy_lab', '/usr'):
    check(os.statvfs(path).f_flag & os.ST_RDONLY)
for filename in WORKER:
    check(os.statvfs('/code/strategy_lab/' + filename).f_flag & os.ST_RDONLY)
check(all(name == 'lo' for _,name in socket.if_nameindex()))
s = socket.socket()
try: s.connect(('192.0.2.1', 9))
except OSError as e: check(e.errno == 101)
else: raise PermissionError("network")
"""
PROBE = "WORKER = " + repr(WORKER) + "\n" + CANARIES + """
sys.path.append('/code')
from strategy_lab import historical_runner as h
data = sys.stdin.buffer.read()
if data:
    x = h._decode(data)
    r = x['release']
    sys.stdout.buffer.write(h.canonical(h._compute(r['scope'], h.canonical(x['package']),
        h.canonical(x['frozen']), x['key'], release=r)))
else:
    sys.stdout.buffer.write(h.canonical(h._runtime()))
"""


def sandbox(data=b""):
    require(Path(sys.executable).resolve().parent == Path("/usr/bin"), "system Python required")
    command = ["/usr/bin/bwrap", "--unshare-user", "--unshare-net", "--unshare-pid",
               "--unshare-ipc", "--unshare-uts", "--disable-userns", "--die-with-parent",
               "--new-session", "--cap-drop", "ALL", "--clearenv",
               "--chdir", "/", "--setenv", "PWD", "/", "--setenv", "LC_CTYPE", "C.UTF-8",
               "--dir", "/usr",
               "--dir", "/code", "--symlink", "usr/lib", "/lib",
               "--symlink", "usr/lib64", "/lib64"]
    for path in ("/usr/lib", "/usr/lib64", str(Path(sys.executable).resolve())):
        command.extend(["--ro-bind", path, path])
    for name in WORKER:
        command.extend(["--ro-bind", str(Path(__file__).with_name(name)),
                        "/code/strategy_lab/" + name])
    command.extend(["--remount-ro", "/", "--", str(Path(sys.executable).resolve()),
                    "-ISB", "-c", PROBE])
    with tempfile.TemporaryDirectory() as sibling, tempfile.TemporaryFile() as output:
        canary = Path(sibling)/"outside"
        canary.touch()
        command[-1] = PROBE.replace("'/outside'", repr(str(canary)))
        subprocess.run(command, input=data, stdout=output, env={"HOST_CANARY": "outside"},
                       check=True, timeout=60, close_fds=True)
        output.seek(0)
        raw = output.read()
    if not data:
        require(raw == canonical(h._runtime()), "worker runtime")
    return raw


def arguments():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("prepare", "launch", "prepare-history", "launch-history"):
        p = actions.add_parser(action, allow_abbrev=False)
        p.add_argument("--stage", required=True, choices=["DEV", "VAL"])
        p.add_argument("--scope", required=True, choices=["historical-v1" if action.endswith("-history") else "generated-v1"])
        p.add_argument("--revision", required=True)
        for name in ("pins", "approval", "package"):
            p.add_argument("--" + name, type=Path, required=True)
        if action == "prepare-history":
            for name in ("source", "original", "candidate"):
                p.add_argument("--" + name, type=Path, required=True)
            p.add_argument("--run-id", required=True)
        if action.startswith("launch"):
            p.add_argument("--registry", type=Path, required=True)
            p.add_argument("--run-id", required=True)
            p.add_argument("--mode", choices=["test", "sandbox"], required=True)
            p.add_argument("--dev-id")
            p.add_argument("--dev-receipt")
    return parser.parse_args()


# Provisioned only by the independent deployment custodian, outside the export.
CUSTODY = Path("/etc/msl-hist-01")
REGISTRY = Path("/var/lib/msl-hist-01")


def trusted(name):
    import os
    require(os.geteuid() != 0, "unprivileged operator required")
    target = CUSTODY / name
    require(target == target.resolve(strict=True) and target.is_file(), "custody path")
    for item in (target, *target.parents):
        info = item.stat()
        require(info.st_uid == 0 and not info.st_mode & 0o022, "custody ownership")
    return target.read_bytes()


def history(args, pins):
    from .historical_journal import _sync
    require(re.fullmatch("[a-z0-9-]{8,64}", args.run_id), "run ID")
    preparing = args.action == "prepare-history"
    require(args.scope == "historical-v1" and (preparing or
            (args.mode == "sandbox" and args.registry == REGISTRY)), "historical boundary")
    approval = args.approval.read_bytes()
    lineage = trusted("lineage")
    check_origin(lineage)
    token = digest(h._decode(approval))
    acceptance = h._decode(trusted("acceptance"))
    require(acceptance == dict(pins=pins, origin=digest(h._decode(lineage)),
                               isolation="accepted-bwrap", deployment="reviewed"),
            "deployment acceptance")
    expected = dict(action=args.action, stage=args.stage, run_id=args.run_id,
                    acceptance=digest(acceptance), grant=token)
    require(trusted("permit") == canonical(expected), "external permit")
    if preparing:
        require(approval == canonical(dict(action=args.action, stage=args.stage,
                                          run_id=args.run_id, scope=args.scope,
                                          acceptance=digest(acceptance),
                                          pins=pins)), "preparation grant")
        claim = REGISTRY / ("run-" + args.run_id)
        claim.mkdir(mode=0o700)
        _sync(REGISTRY)
        _write(claim/"preparation", approval)
        pair = prepare(args.stage, args.source.read_bytes(), args.original.read_bytes(),
                       args.candidate.read_bytes(), lineage)
        return (*pair, lineage), None
    grant = h._decode(approval)
    require(grant.get("classification") == args.scope and grant.get("mode") == "sandbox"
            and grant.get("run_id") == args.run_id and grant.get("scope") == args.stage
            and grant.get("dev_receipt") == args.dev_receipt, "historical grant")
    package = args.package
    names = ("package", "freeze", "lineage")
    require(not package.is_symlink() and {p.name for p in package.iterdir()} == set(names)
            and all(p.is_file() and not p.is_symlink() for p in package.iterdir()), "package")
    bundle = tuple((package/n).read_bytes() for n in names)
    require(bundle[2] == lineage, "source pins")
    return bundle, token


def execute(args, pins):
    from contextlib import chdir
    stage = args.stage
    private = args.action in ("prepare-history", "launch-history")
    bundle, authority = history(args, pins) if private else (fixture(stage), None)
    classification = "historical-v1" if private else "generated-v1"
    names = ("package", "freeze", "lineage")
    if args.action == "prepare":
        expected = dict(action="prepare", scope=args.scope, stage=stage, pins=pins)
        require(args.approval.read_bytes() == canonical(expected), "preparation grant")
    if args.action.startswith("prepare"):
        args.package.mkdir(mode=0o700)
        for name, raw in zip(names, bundle):
            _write(args.package/name, raw)
        return
    registry = args.registry.resolve(strict=True)
    import uuid
    audit = registry / ("attempt-" + uuid.uuid4().hex)
    identity = dict(classification=classification, run_id=args.run_id, stage=stage, pins=pins, mode=args.mode,
                    start=utc(), plan=digest(list(h._plan(stage))),
                    freeze=digest(h._decode(bundle[1])), prior=args.dev_receipt)
    _write(audit, canonical(identity) + b"\n")
    status = "refused"
    claimed = False
    receipt = None
    try:
        require(re.fullmatch("[a-z0-9-]{8,64}", args.run_id), "run ID")
        directory = registry / ("run-" + args.run_id)
        directory.mkdir(mode=0o700)
        claimed = True
        from strategy_lab.historical_journal import _sync
        _sync(registry)
        require(set(p.name for p in args.package.iterdir()) == set(names)
                and all((args.package/n).is_file() and not (args.package/n).is_symlink()
                        and (args.package/n).read_bytes() == v for n, v in zip(names, bundle)),
                "generated package only")
        approval = args.approval.read_bytes()
        prior = None
        if stage == "VAL":
            require(args.dev_id and re.fullmatch("[a-z0-9-]{8,64}", args.dev_id)
                    and args.dev_receipt, "DEV closeout")
            dev_pair = ((trusted("dev-package"), trusted("dev-freeze")) if private
                        else fixture("DEV")[:2])
            prior = (*dev_pair, args.dev_receipt)
        else:
            require(args.dev_id is None and args.dev_receipt is None, "DEV arguments")
        with chdir(directory):
            receipt = _stage(stage, *bundle[:2], args.revision, approval, prior,
                             recorded=bundle[2], pins=pins, run_id=args.run_id,
                             mode=args.mode, classification=classification, authority=authority,
                             directory=registry/("run-" + (args.dev_id or "")))
        _write(directory/"receipt", receipt.encode())
        status = "complete"
    except (KeyboardInterrupt, SystemExit):
        status = "interrupted"
        raise
    except BaseException:
        if claimed and (directory/stage/"journal.jsonl").exists():
            status = "failed"
            lines = (directory/stage/"journal.jsonl").read_bytes().splitlines()
            if lines and h._decode(lines[-1])["entry"]["event"] == "refused":
                status = "refused"
        raise
    finally:
        _write(audit, canonical(dict(previous=digest(identity), end=utc(), status=status,
                                     receipt=receipt)) + b"\n", "ab")


if __name__ == "__main__":
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, "use -ISB")
    args = arguments()
    root = Path(__file__).absolute().parent
    raw = args.pins.read_bytes()
    pins = json.loads(raw)
    require(json.dumps(pins, sort_keys=True, separators=(",", ":")).encode() == raw,
            "canonical pins")
    check_pins(root, args.revision, pins)
    sys.path.append(str(root.parent))
    from strategy_lab.historical_launcher import execute
    execute(args, pins)
