# Synthetic forecast comparison

Run from the repository root with Python 3.10+ and the standard library.

```sh
python pilot/test3/forecast_compare.py pilot/test3/sample.csv
python pilot/test3/forecast_compare.py pilot/test3/sample.csv --multiplier 1
python -m unittest discover -s pilot/test3 -v
```

The sample at the default weight 2 gives A the lower mean absolute error
(7/4 versus 19/8) and B the lower penalty (19 versus 28). At weight 1,
A wins the penalty comparison 14 to 19. They tie at 19/14, with A winning
below and B above. See [expected.json](expected.json) for the complete default output.

## Input

Supply INPUT.csv and optionally --multiplier M. Use at least two synthetic
observations under exactly `actual,A,B`, in that order. Use UTF-8 with
at most one initial BOM, LF or CRLF and optional final newline. Standard
comma-separated records allow double-quoted cells. Every record must
have three fields without surrounding whitespace or blank cells. No blank lines.

Each cell and M must be nonnegative (signed zero allowed), at most 100
characters, with exponent from -100 through 100 and full ASCII match

```text
[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?
```

Fraction syntax such as 19/14 is output-only. Invalid usage, files or data
produce exit 2 with diagnostics on stderr and empty stdout. Use --help for usage.

## Results

Success exits 0 with one compact JSON object, sorted keys and a final LF.
All quantities except integer row counts are exact reduced rational strings
such as "7/4" or "28". Calculations use fractions throughout.

- `multiplier` is the applied weight m. `full`, `first_half` and `second_half`
  each contain rows, actual_total, A, B, winner_mae and winner_penalty.
  The first half contains floor(n/2) rows in file order, the second the rest.
- Each forecast reports forecast_total, U (sum of positive actual minus
  forecast errors), O (sum of absolute negative errors), mae = (U+O)/rows
  and penalty = m*U+O. Lower wins. Winners are A, B or tie.
- `threshold` compares full-sample penalties only. Half thresholds are omitted.
  For type threshold, m is the exact tie point, below and above name winners
  on either side, below is null at zero and winner_all_m is null.
  For all_tie or no_tie, m, below and above are null and winner_all_m
  is tie or the single winner across all nonnegative weights.

The tool holds rows in memory. This synthetic row-order split provides no
out-of-sample validation or evidence of predictive performance.
