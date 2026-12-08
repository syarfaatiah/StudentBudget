"""SYNTHETIC student cohort used ONLY to train/evaluate the models that need many users (risk, clustering sanity,
forecast benchmark). No real user data exists yet, so every number derived from it must be labelled 'synthetic'."""
import numpy as np

ARCHETYPES = {
    # name: (weekday mean RM, weekend multiplier, noise sigma, micro-purchase share, spike prob)
    "steady": (14, 1.1, 0.35, 0.15, 0.02),
    "weekend_spender": (9, 2.4, 0.45, 0.10, 0.04),
    "micro_leaker": (12, 1.2, 0.30, 0.55, 0.01),
    "big_spender": (26, 1.5, 0.55, 0.10, 0.07),
    "frugal": (7, 1.0, 0.30, 0.20, 0.01),
}
CATS = ["food", "transport", "entertainment", "shopping", "study", "other"]


def student(rng, archetype=None, cycle=30, allowance=None):
    """One allowance cycle. Returns dict(daily=[..cycle], cat_daily={cat:[..]}, allowance, opening, archetype)."""
    a = archetype or rng.choice(list(ARCHETYPES))
    mu, wk, sg, micro, spike = ARCHETYPES[a]
    allowance = allowance or float(rng.choice([400, 500, 600, 800, 1000, 1200]))
    opening = allowance * float(rng.uniform(0.7, 1.0))
    daily, cat = [], {c: [] for c in CATS}
    for d in range(cycle):
        dow = d % 7
        m = mu * (wk if dow in (5, 6) else 1.0)
        tot = float(rng.lognormal(np.log(max(m, 1)), sg))
        if rng.random() < spike:
            tot += float(rng.uniform(30, 90))
        tot = round(tot, 2)
        daily.append(tot)
        w = np.array([0.45, 0.2, 0.1 + (0.2 if dow in (5, 6) else 0), 0.1, 0.1, 0.05])
        if micro > 0.4:
            w[0] += 0.2
        w = w / w.sum()
        for c, s in zip(CATS, w):
            cat[c].append(round(tot * s, 2))
    return {"daily": daily, "cat_daily": cat, "allowance": allowance, "opening": opening, "archetype": a}


def cohort(n=600, seed=21, cycle=30):
    rng = np.random.default_rng(seed)
    return [student(rng, cycle=cycle) for _ in range(n)]


def ran_out(s):
    """Day index (0-based) at which cumulative spend exceeds the opening balance, or None."""
    bal = s["opening"]
    for i, v in enumerate(s["daily"]):
        bal -= v
        if bal < 0:
            return i
    return None
