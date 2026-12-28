"""Single trusted POSIX host. Preserve failed directories for inspection."""
import os
from datetime import datetime, timezone
from pathlib import Path

from . import historical_runner as h
from .runner import canonical, digest


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _sync(directory):
    fd = os.open(directory, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write(path, raw, mode="xb"):
    with path.open(mode) as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    _sync(path.parent)


class Journal:
    def __init__(self, scope, release):
        h._require(type(scope) is str and scope in h.WINDOWS)
        self.release = release
        h._require(type(release.get("run_id")) is str)
        self.root = Path(scope)
        self.root.mkdir(mode=0o700)
        _sync(self.root.parent)
        self.log = self.root / "journal.jsonl"
        self.ids = [c["id"] for c in h._plan(scope)]
        self.index = 0
        self.active = None
        self.closed = False
        self.tip = None
        self._append("planned", dict(ids=self.ids, release=digest(release), approval=release))

    def _append(self, event, value):
        entry = dict(previous=self.tip, utc=utc(), run=self.release["run_id"], event=event, value=value)
        checksum = digest(entry)
        _write(self.log, canonical(dict(entry=entry, sha256=checksum)) + b"\n",
               "xb" if self.tip is None else "ab")
        self.tip = checksum

    def finish(self):
        h._require(not self.closed and self.index == len(self.ids))
        self._append("complete", dict(count=self.index))
        self.closed = True

    def stop(self, status):
        h._require(not self.closed and status in ("failed", "refused", "interrupted"))
        self.closed = True
        self._append(status, dict(id=self.active, missing=self.ids[self.index:]))

    def reserve(self, key):
        if self.closed:
            raise PermissionError
        if self.active or self.ids[self.index:self.index+1] != [key]:
            self.stop("refused")
            raise PermissionError
        self.active = key
        self._append("started", key)

    def publish(self, package, frozen, raw):
        h._require(not self.closed and self.active is not None)
        target = self.root / f"{self.index:02}.json"
        _write(target, raw)
        checksum = h.verify(self.root.name, package, frozen, self.active, target.read_bytes(), self.release)
        self._append("succeeded", dict(id=self.active, artifact=checksum))
        self.active = None
        self.index += 1


def reconcile(scope, release, package, frozen, receipt=None, *, directory=Path(".")):
    """Read only, after host exit. An unfinished reservation counts as interrupted."""
    h._require(type(scope) is str and scope in h.WINDOWS)
    root = directory / scope
    ids = [c["id"] for c in h._plan(scope)]
    log = root / "journal.jsonl"
    tip = active = status = None
    index = 0
    files = {log}
    h._require(not root.is_symlink() and not log.is_symlink())
    lines = log.read_bytes().splitlines(keepends=True)
    h._require(lines)
    for i, line in enumerate(lines):
        h._require(status is None and line.endswith(b"\n"))
        row = h._decode(line[:-1])
        entry = row["entry"]
        event, value = entry["event"], entry["value"]
        stamp = entry["utc"]
        h._require(datetime.fromisoformat(stamp).astimezone(timezone.utc).isoformat(
            timespec="microseconds") == stamp)
        expected = dict(previous=tip, utc=stamp, run=release["run_id"], event=event, value=value)
        tip = digest(expected)
        h._require(line == canonical(dict(entry=expected, sha256=tip)) + b"\n")
        if not i:
            h._require(event == "planned" and value == dict(ids=ids, release=digest(release), approval=release))
        elif event == "started":
            h._require(active is None and ids[index:index+1] == [value])
            active = value
        elif event == "succeeded":
            h._require(active is not None)
            target = root / f"{index:02}.json"
            h._require(not target.is_symlink())
            files.add(target)
            checksum = h.verify(scope, package, frozen, active, target.read_bytes(), release)
            h._require(value == dict(id=active, artifact=checksum))
            active = None
            index += 1
        elif event == "complete":
            h._require(index == len(ids) and active is None and value == dict(count=index))
            status = event
        else:
            h._require(event in ("failed", "refused", "interrupted"))
            h._require(value == dict(id=active, missing=ids[index:]))
            status = event
    extra = set(root.iterdir()) - files
    if receipt is not None:
        h._require(receipt == tip and index == len(ids) and status == "complete" and not extra)
    return dict(receipt=tip, missing=ids[index:], uncommitted=sorted(p.name for p in extra),
                status=status or "interrupted")
