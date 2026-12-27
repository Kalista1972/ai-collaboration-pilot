"""Internal offline orchestration. No enabled historical command or agent gate."""
import hashlib
from pathlib import Path

from . import historical_runner as h
from .historical_journal import Journal, reconcile
from .runner import canonical, digest


def _release(scope, frozen, revision, dev_receipt=None):
    """Host freeze for independent review. This is not an approval mechanism."""
    host = {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
            for name in ("historical_launcher.py", "historical_packager.py", "historical_journal.py")}
    return dict(scope=scope, revision=revision, host=host, freeze=digest(h._decode(frozen)),
                dev_receipt=dev_receipt)


def _stage(scope, package, frozen, revision, approval, dev=None, *, recorded):
    """Trusted sponsor process only. Tests simulate the external handoff."""
    release = h._decode(approval)
    journal = Journal(scope, release)
    try:
        _, record = h._check(scope, package, frozen)
        pins = h._decode(recorded)
        h._require(set(pins) == {"source_snapshot_sha256", "source_manifest_sha256",
                                "candidate_manifest_sha256", "source_series_sha256",
                                "series_sha256"} and digest(pins) == record["origin"])
        h._require(type(revision) is str and len(revision) == 40
                   and set(revision) <= set("0123456789abcdef"))
        receipt = None
        if scope == "VAL":
            h._require(dev is not None)
            prior_package, prior_frozen, receipt = dev
            h._require(type(receipt) is str)
            prior = _release("DEV", prior_frozen, revision)
            reconcile("DEV", prior, prior_package, prior_frozen, receipt)
            h._require(h._decode(prior_frozen)["origin"] == record["origin"])
        else:
            h._require(dev is None)
        h._require(approval == canonical(_release(scope, frozen, revision, receipt)))
    except BaseException:
        journal.stop("refused")
        raise
    for key in journal.ids:
        journal.reserve(key)
        try:
            raw = canonical(h._compute(scope, package, frozen, key))
            journal.publish(package, frozen, raw)
        except BaseException as exc:
            journal.stop("interrupted" if isinstance(exc, (KeyboardInterrupt, SystemExit))
                         else "failed")
            raise
    return reconcile(scope, release, package, frozen, journal.tip)["receipt"]


if __name__ == "__main__":
    h.launch()
