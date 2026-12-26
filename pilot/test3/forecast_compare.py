"""Compare two forecasts against synthetic observations."""
import argparse
import csv
from fractions import Fraction
import json
import re
import sys


NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE]([+-]?[0-9]+))?")


def number(token):
    match = NUMBER.fullmatch(token) if len(token) <= 100 else None
    if not match or abs(int(match[1] or 0)) > 100:
        raise ValueError("expected a decimal (max 100 characters, exponent -100 to 100)")
    value = Fraction(token)
    if value < 0:
        raise ValueError("negative value")
    return value


def lines(stream):
    for line in stream:
        if line.endswith("\r"):
            raise ValueError("use LF or CRLF line endings")
        yield line


def observations(path):
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(lines(stream), strict=True)
        if next(reader, None) != ["actual", "A", "B"]:
            raise ValueError("expected header actual,A,B")
        for fields in reader:
            if len(fields) != 3:
                raise ValueError(f"line {reader.line_num}: expected three cells")
            try:
                rows.append(tuple(map(number, fields)))
            except ValueError as exc:
                raise ValueError(f"line {reader.line_num}: {exc}") from exc
    if len(rows) < 2:
        raise ValueError("at least two observations required")
    return rows


def winner(difference):
    return "A" if difference < 0 else "B" if difference > 0 else "tie"


def segment(rows, multiplier):
    result = dict(rows=len(rows), actual_total=sum(row[0] for row in rows))
    for index, name in enumerate(("A", "B"), 1):
        under = over = Fraction(0)
        for row in rows:
            error = row[0] - row[index]
            under += max(error, 0)
            over += max(-error, 0)
        result[name] = dict(forecast_total=sum(row[index] for row in rows),
                            U=under, O=over, mae=(under + over) / len(rows),
                            penalty=multiplier * under + over)
    for metric in ("mae", "penalty"):
        result["winner_" + metric] = winner(result["A"][metric] - result["B"][metric])
    return result


def threshold(full):
    # Penalty A minus penalty B is a*m + b.
    a = full["A"]["U"] - full["B"]["U"]
    b = full["A"]["O"] - full["B"]["O"]
    if not a or -b / a < 0:
        return dict(type="all_tie" if not a and not b else "no_tie",
                    m=None, below=None, above=None, winner_all_m=winner(a or b))
    return dict(type="threshold", m=-b / a, below=winner(b) if b else None,
                above=winner(a), winner_all_m=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("path", metavar="INPUT.csv")
    parser.add_argument("--multiplier", metavar="M", action="append",
                        help="nonnegative underforecast weight (default 2)")
    # argparse treats some signed decimals (e.g. -0e0) as options.
    argv = sys.argv[1:]
    for i, token in enumerate(argv[:-1]):
        if token == "--":
            break
        if token == "--multiplier" and argv[i + 1].startswith("-"):
            value = argv[i + 1]
            if len(value) <= 100 and NUMBER.fullmatch(value):
                argv[i:i + 2] = ["--multiplier=" + value]
                break
    args = parser.parse_args(argv)
    if args.multiplier and len(args.multiplier) > 1:
        parser.error("provide --multiplier only once")
    try:
        multiplier = number(args.multiplier[0] if args.multiplier else "2")
    except ValueError as exc:
        parser.error(f"--multiplier: {exc}")
    try:
        rows = observations(args.path)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))

    split = len(rows) // 2
    full = segment(rows, multiplier)
    report = dict(multiplier=multiplier, full=full, threshold=threshold(full),
                  first_half=segment(rows[:split], multiplier),
                  second_half=segment(rows[split:], multiplier))
    payload = json.dumps(report, default=str, sort_keys=True, separators=(",", ":"))
    sys.stdout.buffer.write(payload.encode("ascii") + b"\n")


if __name__ == "__main__":
    main()
