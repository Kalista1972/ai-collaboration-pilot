# Backtest engine v1 — proposed research protocol

Status: engineering / review candidate. No real-data performance run yet.
The original frozen data manifest remains blocked. The separate common-window
candidate has a complete grid of 2,019 days for each of the three instruments
from 2021-06-17 to 2026-12-26 inclusive; eligibility, cost and independent
review gates remain unresolved. Do not treat data completeness as approval.

## Simulation contract

- Daily UTC bars; identical contiguous grid, no extrapolation or forward-fill.
- Evaluate UTC [start,end) from cash. The first evaluation close produces the
  first target. Trend uses 99 contiguous prior closes plus that close. No warm-up
  trades, positions, fees, returns or metrics. Explicit windows refuse missing
  required history. Legacy whole-series cold starts are diagnostic only.
- At close i queue targets for open i+1 (zero-latency diagnostic on contiguous
  bars) or i+2 (hypothetical one-full-bar delay). Process in order. Skip signals
  whose fills fall outside the window. No intraday execution inference. Refuse
  any fill on zero volume. Positive volume does not establish fill capacity.
- Long-only spot; no leverage, short sales, borrowing, funding or yield.
- Target weights are solved against post-cost open NAV; sells before buys,
  idle capital stays in cash, fees charged on execution notional, slippage on
  both sides of the open. Position cap applies to requested target weights,
  not intraday or between-rebalance drift.
- Mark positions at daily close. No terminal liquidation; final positions
  retain unrealised P&L. Initial capital is included in drawdown and returns.
- Turnover is gross buy plus sell open notional divided by pre-trade NAV,
  summed over sessions. Recovery days are complete peak-to-recovery durations;
  ongoing underwater duration is reported separately. Intraday drawdown is
  not measured.
- Annualisation uses 365 daily observations, zero risk-free/target rates,
  sample return volatility for Sharpe, downside RMS for Sortino; undefined
  ratios are null. USDC is the accounting numeraire, not assumed EUR/USD
  equivalent or risk-free. No FX, tax, platform interruption, lot/tick size,
  minimum order, partial fill, liquidity/market impact or depeg model yet.
- This is a pure simulation kernel, not an authorisation boundary. Signal
  modules must be trusted, inspected and reviewed; a malicious callback can
  access ambient Python state. Real-data runners must separately enforce input
  hashes, approval state and experiment freeze before calling the kernel.

## Baselines to freeze before first results

1. Cash (zero yield).
2. BTC buy and hold.
3. Equal weight BTC/ETH/SOL, initial allocation and no rebalance.
4. Equal weight BTC/ETH/SOL, rebalance every 30 calendar days from first signal.
5. Daily equal weight, to match the trend rebalance cadence.
6. Daily trend resets each active sleeve to 1/N of post-cost total NAV when
   the signal close strictly exceeds its trailing 100-close mean. Leave inactive
   fractions in cash. Compare exposure alongside returns.

All begin with equal cash and timing. Periodic signals use evaluation closes
1, 31, 61 and so on regardless of prior history. These are research benchmarks.
Annualised return, sample volatility, Sharpe and Sortino are null below 365
daily observations. Downside RMS includes zeros on nonnegative days.
Undefined or overflowing annual statistics are null. Unsupported numeric
ranges fail validation. No parameter search on market outcomes.
Suggested sensitivity scenarios in per-side bps (fee/slippage): 0/0 diagnostic,
10/5, 25/10 and 50/25. These are hypothetical, not verified venue costs.
Zero-cost performance cannot support promotion. Real cost evidence and account
eligibility remain prerequisites.

## Frozen proposed dates

All intervals use UTC midnight and exclude the end. Coverage and the
99-close requirement alone determine the dates. No price outcomes or
parameter selection informed this split.

| Purpose | Start | End | Days |
|---|---|---|---|
| Signal history only | 2021-06-17 | 2021-09-24 | 99 |
| Development | 2021-09-24 | 2024-01-01 | 829 |
| Validation | 2024-01-01 | 2025-01-01 | 366 |

Validation restarts from cash. Its preceding 99 closes serve only as
indicator history. Keep 2025–26 quarantined with no access. All historical
periods are retrospective, with human hindsight and possible model training
exposure. None is a clean holdout. Coverage and inference are conditional on
selected survivors BTC/ETH/SOL. First candles do not prove listing history.
Reserve separately authorised prospective observations strictly after actual
experiment freeze, without tuning on them. Predeclare limits and report
every attempt including failures.

## Synthetic execution and remaining limits

Pass explicit history_mode with any positive warm-up. In evaluation mode
the history starts at the first evaluation close, including for wrapped hold
and periodic callbacks. Indicator mode prepends exactly the requested prior
closes. With zero warm-up the default is evaluation. The runner selects
indicator for trend-100 and evaluation for every other reviewed benchmark.
The envelope labels the implementation, full Python version and daily
close-to-open model. Expect byte-identical replay with identical inputs,
source and pinned runtime only. Cross-version bytes may differ.

runner.common_window(source, instruments) takes supplied daily OHLCV lists
keyed by exact IDs. It validates even discarded tails and returns a UTC
[start, end) intersection with SHA-256 per original and filtered list over
compact sorted-key JSON. It neither infers quotes nor grants execution.
Only regenerated synthetic TEST rows pass the runner. Caller-supplied
revision and scoped record check consistency only. Module hashes describe
disk files and cannot attest loaded code. There is no sandbox, external
approval ledger, split storage or one-use grant. See the historical
[correction evidence](evidence/CORRECT-01.md). Six legacy snapshot records
marked delisted fall outside current validation. Preserve the snapshot
and require a reviewed replacement before relying on it.

Full-day zero volume is known after the open. Treat refusal as a post-run
data-quality stop and retain aborted attempts in any future access log.
French account entitlement, distinct USDC book, fee tiers, spread and depth
remain unresolved. The original gate stays blocked and the candidate stays
unapproved. Technical completion grants no market-data access or research.

## MSL-HIST-01 engineering boundary

Historical deployment remains closed. Only generated fixtures
exercise the internal computation primitive. Anyone with arbitrary Python
execution could invoke internals or replace code. Neither module privacy,
a caller's record, an environment variable nor same-user directories
establish independent authority. Never deliver private inputs to this build.

The input contract uses canonical bytes (compact sorted-key JSON as in
runner.canonical, no trailing newline). A package has exactly scope, source
(coinbase_advanced_historical_candles), origin (private frozen source
identifier) and series (three exact Coinbase USDC spot IDs, ordered daily
OHLCV lists). The separate freeze record binds these identifiers, SHA-256
of the package and each canonical list, window, warm-up and full
ordered 48-cell plan. The kernel recomputes these fields for equality.
This detects inconsistencies only. Disk hashes cannot attest loaded code
or establish provenance. Keep the entire envelope, results, ledger, fills,
digests and logs private. Replays require identical code, runtime and inputs.

DEV includes 928 days from 2021-06-17 with evaluation from 2021-09-24.
VAL includes 465 days from 2023-09-24 with evaluation from 2024-01-01.
Both exclude the following January boundary (2024 and 2025 respectively).
The first 99 closes feed only B05. Its fixed 100-close mean includes the
signal close. Strictly higher closes activate one third each. B00 cash,
B01 BTC hold, B02 equal initial hold, B03 equal every 30 days from first
evaluation close and B04 daily equal all use evaluation history. The kernel
accepts no callback or lookback overrides. Generic simulate remains a
lower-level API whose callback metadata cannot validate wrapped strategies.
Each cell starts with 10,000 hypothetical USDC. D0 diagnostic next open
and D1 second open each cross K0 diagnostic 0/0 and hypothetical K1 10/5,
K2 25/10 and K3 50/25 per-side fee/slippage bps. Report every cell without
selection. NAV uses closing marks without liquidation.

### MSL-RUNNER-04 synthetic commands

Run the offline suite from the repository root on POSIX with Python 3.11+.

    python3 -I -B -m unittest discover -s strategy_lab/tests -v

The prepare and launch commands accept only generated-v1. Preparation generates precisely
one window with simulated five-field source pins. Launch regenerates it and
requires exact bytes for package, freeze and lineage. Never point these commands
at real inputs. No collector, snapshot path, market request or private grant
is supported. The internal collector-format checks remain covered separately.
The ordered 96 result hashes in Commands.test_commands are compared as one
aggregate against the RUNNER-02 calculation on the same generated prices.

#### External custody and two steps

1. An independent reviewer exports a clean read-only directory named
   strategy_lab alone in its own empty parent, containing only the nine files below from the approved full
   Git commit. Verify every file against that commit out of band. Exclude
   caches, links, extra files and any writable or untrusted import roots.
   Separately verify the Python executable, standard library, loader and
   host image. In particular verify historical_launcher.py **before** invoking
   it, since this bootstrap performs the checks before importing project code.
   Keep files immutable throughout. Use a fresh process with -ISB.
2. Supply REV independently and issue canonical PINS for each target build.
   Use SHA-256 lowercase hex over exact bytes. The JSON object contains
   revision (40 lowercase hex), host (filename to hash for historical_launcher.py,
   historical_packager.py and historical_journal.py) and runtime. Runtime contains
   python (sys.version), implementation (sys.implementation.name), platform
   (sys.platform), executable (hash of sys.executable) and modules (filename to
   hash for __init__.py, historical_runner.py, runner.py, benchmarks.py,
   backtest.py and data.py). Obtain file hashes from the reviewed export and
   runtime values from the approved image. Never derive authority by measuring
   the working copy. A matching external manifest checks file equality, not
   Git history, authenticity, loaded native libraries or a dishonest custodian.
   The fixture harness simulates this independent supply.
3. For preparation the custodian supplies canonical PREP with action "prepare",
   scope "generated-v1", stage "DEV" or "VAL" and pins (the preparation PINS
   object). Use an absent PACKAGE directory. Run only the authorised stage.

       "$PY" -ISB "$CODE/historical_launcher.py" prepare --stage "$STAGE" \
         --scope generated-v1 --revision "$REV" --pins "$PINS" \
         --approval "$PREP" --package "$PACKAGE"

4. Independently validate the three files and plan, then freeze them. The
   data freeze is portable. For launch switch PY and PINS to the execution
   build. The sponsor chooses a globally unused 8–64 character lowercase
   ASCII letter/digit/hyphen ID and retains the approval externally. GRANT
   is a canonical object with the execution PINS fields at top level plus
   classification ("generated-v1"), scope (the stage), run_id, mode, freeze (SHA-256 of exact freeze file)
   and dev_receipt (null for DEV, retained DEV journal tip for VAL). Never
   have the worker issue this document. The test mode explicitly authorises
   in-process generated testing only. Use one pre-existing, durable,
   single-writer REGISTRY outside the package and code.

       "$PY" -ISB "$CODE/historical_launcher.py" launch --stage DEV \
         --scope generated-v1 --revision "$REV" --pins "$PINS" \
         --approval "$GRANT" --package "$PACKAGE" --registry "$REGISTRY" \
         --run-id "$ID" --mode test

   For separately approved synthetic VAL use the VAL package, new ID, new
   grant and same registry. Substitute --stage VAL and append
   --dev-id "$DEV_ID" --dev-receipt "$DEV_RECEIPT". The host checks the
   persisted DEV receipt, chain, order, exact files, release and results using
   the DEV runtime bound by that receipt. The worker receives no DEV artifacts.

#### Isolated launch and recovery

For preflight and the intended isolated invocation use the launch command
above with --mode sandbox and a matching new sandbox grant and ID. This is
the generated isolation acceptance test. Use a vetted minimal Linux image with /usr/bin/python3,
merged /usr, /usr/lib and /usr/lib64 containing only trusted runtime files,
Bubblewrap at /usr/bin/bwrap with --disable-userns support, working unprivileged
user mappings and mount, network, PID, IPC and UTS namespaces. No privilege
escalation or downgrade to test mode. The host first runs a fresh probe and
checks runtime equality, then repeats the controls per cell. Check the
sibling file and inherited environment canaries, descriptor closure, read-only
mounts, interfaces and unreachable reserved test address. Only reviewed
worker files and system runtime are mounted. Input is a read-only pipe,
output a host-owned descriptor limited to 8 MiB per process. A stage can
succeed only with verified artifacts. Shared kernel, host and runtime trust
remain. No syscall filter or proof of general isolation. A blocked probe
consumes the ID. Stop and retain evidence until a supported environment is
separately verified. For future activation see below.

Retain every attempt file and run directory, including refusals. Parse and
bootstrap failures before a safe registry is established require an external
incident record. After admission the attempt file links UTC start and terminal
records. A missing end, torn log, unmatched reservation, unexpected file or
absent receipt requires investigation. Preserve partial evidence unchanged,
even after a malformed grant. Never delete, repair, resume or reuse a consumed
directory. Archive it externally and require a new explicit decision and ID.
The stage journal declares all 48 IDs before dispatch and fsyncs each start
before work. Retain the final receipt and all records outside the session.
A local registry cannot prevent replay on another host, replacement before
anchoring or deletion. Check the sponsor's external register before any grant.

#### Research boundary

Require independent Claude review and deployment acceptance first. Mechanical
preparation and any transfer to an agent need separate direct consent. Obtain
distinct approvals for DEV and VAL tied to immutable pins and one-time IDs.
VAL additionally requires frozen DEV closeout, independent replication under
separate approval and an externally retained receipt. Keep all private records
and fingerprints out of public reports. A fresh research session gets only
its authorised package, never the source, other stages, later prices or market
queries. Agent separation is procedural for these retrospective explorations.
Later data may be public or represented in training. Neither compliance nor
runtime probes establish a blind holdout. No promotion or paper/live trading.

#### Closed historical deployment contract (RUNNER-04)

No deployment or grant is included. Before any private step require targeted
independent review, successful real generated sandbox DEV and VAL on the
accepted image and explicit deployment acceptance. Require an unprivileged
operator and independent administrator on a trusted host. The bootstrap's
absolute export path must resolve unchanged. Put pins, grants, registry,
packages and working directory outside its parent. The worker starts at /
with only PWD=/ and LC_CTYPE=C.UTF-8. Require that locale, read-only
standard input, read-only code mounts including individual files, denied
host canary, isolated networking and the runtime checks above. A namespace
or probe failure is terminal. Use another already permitted capable host
only under separate approval, never a stand-in or a weaker adapter.

Activation needs no code change. The administrator alone provisions
/etc/msl-hist-01, regular files with no symlinks, root ownership and no
group/other writes through the whole path. Keep these records immutable
for the invocation. Use a single durable /var/lib/msl-hist-01 registry
under independent custody and a single operator. Keep the external register
authoritative, issue one permit at a time, withdraw it on any attempt
including early failures, and retain every grant, receipt, incident and log.
The local exclusive run directory cannot enforce one use across restored
or substituted registries. No signature, remote service or machine proof
of consent is implied. Never give the research agent administrative access.

All records below use canonical JSON and digest means SHA-256 over those
exact bytes. The external lineage file is the independently verified five
fields from the approved original snapshot and the two frozen manifests
(source_snapshot_sha256, source_manifest_sha256, candidate_manifest_sha256,
source_series_sha256 and series_sha256). The last two are three-instrument
maps for original and common-window series. Never derive authority from
the offered package. The acceptance file contains pins (complete PINS),
origin (lineage digest), isolation "accepted-bwrap" and deployment "reviewed".
Its issuance attests reviewed code and actual isolation evidence externally.
The permit file contains action, stage, run_id, acceptance (acceptance file
digest) and grant (digest of the independently issued approval file).
No CLI argument selects this trust root.

* After separate direct mechanical consent use the prepare command syntax
  with action prepare-history, scope historical-v1 and additional --run-id,
  --source, --original and --candidate for the ID, snapshot and two manifests.
  Preparation approval contains action, stage, run_id, scope, acceptance
  digest under acceptance and pins. Use a fresh ID. Recompute the full
  projection privately and output only package, freeze and lineage for the
  single approved stage. Independently validate the exact slice and freeze
  before issuing any launch approval. Any agent transfer needs its own
  direct approval. Do not prepare VAL before frozen DEV and VAL consent.
* For separately approved DEV use launch-history with the launch arguments,
  scope historical-v1, fixed registry, mode sandbox and a fresh ID. Use the
  launch grant schema above with classification historical-v1. The freeze
  binds the approved source lineage, exact prices, window and plan. Grant,
  journal, each artifact and chained receipt bind mode and classification.
* After frozen and replicated DEV, require a separate VAL decision and
  new permit, grant and ID. Supply the DEV options above. For verification
  only the custodian host retains dev-package, dev-freeze, dev-grant and
  dev-receipt (exact ASCII receipt without newline) under the custody root
  plus the original registry. Match the retained release and receipt,
  reviewed files, revision, lineage, runtime evidence and complete DEV
  chain. No DEV package reaches the VAL worker. Generated test closeouts
  can precede only generated test VAL. Generated sandbox closeouts can
  precede only generated sandbox VAL.
