"""Feature 6 - learn which advice students actually find helpful (UCB1 contextual-free bandit).

Arms are advice TYPES (cut, leak, hold_daily, to_savings, tip). Thumbs up/down are stored in advice_feedback. The score of
an arm = smoothed helpful-rate (this user's votes count fully, everyone else's 0.3) + an exploration bonus that shrinks as
evidence grows. With no votes every arm ties, so the original value-based order is kept (deterministic, no random UI)."""
import math

from app import db as dbm

GLOBAL_W = 0.3
C = 0.2


def arm_of(key):
    return key.split(":")[0]


def record(c, uid, key, helpful):
    c.execute("INSERT INTO advice_feedback(user_id,arm,helpful,created_at) VALUES(?,?,?,?)", (uid, arm_of(key), 1 if helpful else 0, dbm.now_iso()))


def stats(c, uid):
    g, u = {}, {}
    for r in c.execute("SELECT user_id, arm, SUM(helpful) h, COUNT(*) n FROM advice_feedback GROUP BY user_id, arm"):
        tgt = u if r["user_id"] == uid else g
        h, n = tgt.get(r["arm"], (0, 0))
        tgt[r["arm"]] = (h + r["h"], n + r["n"])
    return g, u


def score(arm, g, u, total):
    h = u.get(arm, (0, 0))[0] + GLOBAL_W * g.get(arm, (0, 0))[0]
    n = u.get(arm, (0, 0))[1] + GLOBAL_W * g.get(arm, (0, 0))[1]
    return (h + 1) / (n + 2) + C * math.sqrt(math.log(total + 2) / (n + 1))


def rank(c, uid, items):
    """items = [(key, text)] -> same items, best first (stable for ties)."""
    g, u = stats(c, uid)
    total = sum(n for _, n in list(g.values()) + list(u.values()))
    return sorted(items, key=lambda kt: -score(arm_of(kt[0]), g, u, total))


def ranker(c, uid):
    return lambda items: rank(c, uid, items)
