"""Predeclared, deterministic baseline signal factories; research only."""


def cash(history):
    return {}


def buy_and_hold(instrument):
    def signal(history):
        if instrument not in history:
            raise ValueError("unknown instrument")
        return {instrument: 1.0} if len(history[instrument]) == 1 else None
    signal.evaluation_clock = True
    return signal


def equal_weight(rebalance_days=None):
    if rebalance_days is not None and (type(rebalance_days) is not int or rebalance_days < 1):
        raise ValueError("positive integer interval required")

    def signal(history):
        n = len(next(iter(history.values())))
        if n == 1 or (rebalance_days is not None and (n-1) % rebalance_days == 0):
            return dict.fromkeys(history, 1/len(history))
        return None
    signal.evaluation_clock = True
    return signal


def simple_trend(lookback):
    if type(lookback) is not int or lookback < 2:
        raise ValueError("lookback must be integer >= 2")

    def signal(history):
        # Equal fixed sleeves; inactive sleeves remain in cash.
        return {s: 1/len(history) for s, closes in history.items()
                if len(closes) >= lookback
                and closes[-1] > sum(closes[-lookback:])/lookback}
    signal.lookback = lookback
    return signal
