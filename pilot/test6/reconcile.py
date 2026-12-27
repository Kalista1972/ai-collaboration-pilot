def reconcile(rows):
    """Summarize nonnegative (expected, observed) integer pairs."""
    if not isinstance(rows, list):
        raise ValueError("rows must be a list")

    matched = short = excess = 0
    expected_total = observed_total = absolute_error = 0
    for pair in rows:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("each row must be a list or tuple of length two")
        expected, observed = pair
        if any(type(value) is not int or value < 0 for value in (expected, observed)):
            raise ValueError("counts must be nonnegative integers")

        difference = observed - expected
        if difference == 0:
            matched += 1
        elif difference < 0:
            short += 1
        else:
            excess += 1
        expected_total += expected
        observed_total += observed
        absolute_error += abs(difference)

    return {
        "rows": len(rows),
        "matched": matched,
        "short": short,
        "excess": excess,
        "expected_total": expected_total,
        "observed_total": observed_total,
        "net": observed_total - expected_total,
        "absolute_error": absolute_error,
    }
