"""Feature 2 - spending forecast model zoo with rolling-origin backtesting (picks the model per user/series).

Models (all pure numpy): mean-14, EWMA, damped Holt trend, weekday-profile (seasonal naive averaged), and a blend.
'Chronos' (pretrained time-series transformer) is offered only if the optional `chronos` package is installed; it is
never required and is reported as 'not run' otherwise. With <28 days of history we use the safe default (blend)."""
import numpy as np

MIN_HISTORY = 28


def f_mean(y, h, k=14):
    return np.full(h, np.mean(y[-k:]))


def f_ewma(y, h, alpha=0.3):
    s = y[0]
    for v in y[1:]:
        s = alpha * v + (1 - alpha) * s
    return np.full(h, s)


def f_holt(y, h, alpha=0.3, beta=0.1, phi=0.9):
    l, b = y[0], 0.0
    for v in y[1:]:
        pl = l
        l = alpha * v + (1 - alpha) * (l + phi * b)
        b = beta * (l - pl) + (1 - beta) * phi * b
    out, acc = [], 0.0
    for i in range(1, h + 1):
        acc += phi ** i
        out.append(max(l + acc * b, 0.0))
    return np.array(out)


def f_weekday(y, h, weeks=4):
    """Average of the same weekday over the last `weeks` weeks (captures weekend surges)."""
    y = np.asarray(y, float)
    n = len(y)
    out = []
    for i in range(h):
        idx = [n + i - 7 * k for k in range(1, weeks + 1) if 0 <= n + i - 7 * k < n]
        out.append(np.mean(y[idx]) if idx else np.mean(y[-14:]))
    return np.array(out)


def f_blend(y, h):
    return 0.5 * f_ewma(y, h) + 0.5 * f_weekday(y, h)


MODELS = {"mean14": f_mean, "ewma": f_ewma, "holt_damped": f_holt, "weekday_profile": f_weekday, "blend": f_blend}


def f_chronos(y, h):  # optional, heavyweight
    import torch
    from chronos import ChronosPipeline
    pipe = ChronosPipeline.from_pretrained("amazon/chronos-t5-tiny", device_map="cpu", torch_dtype=torch.float32)
    q = pipe.predict(torch.tensor(y, dtype=torch.float32), h, num_samples=20)
    return np.median(q[0].numpy(), axis=0)


def chronos_available():
    try:
        import chronos  # noqa: F401
        return True
    except Exception:
        return False


def backtest(y, h=7, start=21, step=3, models=None):
    """Rolling origin. Error = |forecast total over h days - actual total|, averaged. Returns {model: MAE}."""
    y = np.asarray(y, float)
    models = models or MODELS
    errs = {k: [] for k in models}
    for t in range(start, len(y) - h + 1, step):
        act = y[t:t + h].sum()
        for k, f in models.items():
            errs[k].append(abs(f(y[:t], h).sum() - act))
    return {k: float(np.mean(v)) for k, v in errs.items() if v}


def best_model(y, h=7):
    """Name of the backtest-best model for this series, or 'blend' when history is short."""
    if len(y) < MIN_HISTORY:
        return "blend", {}
    bt = backtest(y, h=min(h, 7), start=max(14, len(y) // 2), step=2)
    return (min(bt, key=bt.get) if bt else "blend"), bt


def project(y, days, name=None):
    y = np.asarray(y, float)
    if len(y) < 7 or days <= 0:
        return 0.0, name or "blend", {}
    bt = {}
    if name is None:
        name, bt = best_model(y)
    return float(MODELS[name](y, days).sum()), name, bt
