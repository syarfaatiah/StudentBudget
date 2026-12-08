"""Demo/testing sample data. Every row is flagged is_sample=1 and can be purged with purge().

Used ONLY for demonstration and automated tests - never as the source of real dashboards: the seeding refuses to run unless
DEMO_MODE=1 (or force=True in tests). Real users' pages read only their own rows from the database.
"""
import random
from datetime import date, timedelta

from app import config
from app import db as dbm
from app.security import create_user
from app.services import groups, ledger

PASSWORD = "Demo1234!"
# archetype -> (allowance, daily spend mean, spend-days probability)
PROFILES = {"careful": (600, 13, 0.85), "average": (500, 19, 0.9), "tight": (350, 24, 0.95)}
MENU = {
    "food": [("Nasi lemak", "Mak Cik Kiah", 4.5), ("Mee goreng", "Kafe Siswa", 6.0), ("Ayam penyet", "Warung Pak Ali", 9.0), ("Teh tarik", "Kafe Siswa", 2.5), ("Boba milk tea", "Tealive", 11.9), ("Snacks", "99 Speedmart", 4.0)],
    "transport": [("Grab to campus", "Grab", 8.0), ("Bas RapidKL", "RapidKL", 2.0)],
    "study": [("Printing notes", "Kedai Fotostat", 3.0), ("Stationery", "Popular", 7.5)],
    "entertainment": [("Movie", "TGV", 18.0)],
}
WEIGHTS = {"food": 7, "transport": 2, "study": 1, "entertainment": 0.4}


def seed(days=75, n_students=12, today=None, force=False, seed_value=7):
    if not (config.DEMO_MODE or force):
        raise RuntimeError("Demo data is disabled. Set DEMO_MODE=1 to seed sample data.")
    rnd = random.Random(seed_value)
    today = today or date.today()
    c = dbm.connect()
    created = []
    try:
        names = ["aiman", "balqis", "chong", "dinesh", "elly", "farhan", "gina", "hakim", "iris", "jun", "kavitha", "luqman", "maya", "nabil"]
        kinds = ["careful", "average", "tight"]
        for i in range(n_students):
            uname = f"demo_{names[i % len(names)]}"
            if c.execute("SELECT 1 FROM users WHERE username=?", (uname,)).fetchone():
                continue
            kind = kinds[i % 3]
            allowance, mean, p_day = PROFILES[kind]
            uid = create_user(c, uname, f"{uname}@demo.local", PASSWORD, "student", names[i % len(names)].title(), config.CAMPUS_NAME)
            c.execute("UPDATE user_profiles SET monthly_allowance=?, period_start_day=1, welfare_opt_in=1, notify_telegram=0 WHERE user_id=?", (allowance, uid))
            start = today - timedelta(days=days)
            d = start
            while d <= today:
                if d.day == 1:
                    ledger.add_income(c, uid, allowance, "allowance", d, entry_source="manual", is_sample=1, today=today)
                d += timedelta(days=1)
            if start.day != 1 and not c.execute("SELECT 1 FROM income WHERE user_id=?", (uid,)).fetchone():
                ledger.add_income(c, uid, allowance, "allowance", start, is_sample=1, today=today)
            d = start
            while d <= today:
                if rnd.random() < p_day:
                    for _ in range(rnd.choice([1, 2, 2, 3])):
                        cat = rnd.choices(list(WEIGHTS), weights=list(WEIGHTS.values()))[0]
                        desc, merchant, price = rnd.choice(MENU[cat])
                        amt = round(max(1.0, price * rnd.uniform(0.9, 1.15) * (mean / 16)), 2)
                        ledger.add_expense(c, uid, amt, cat, desc, merchant, d, source="manual", is_sample=1, today=today)
                d += timedelta(days=1)
            created.append((uname, uid))
        if len(created) >= 3:   # one shared group so the Shared Expenses page has something real to show
            a, b, cc = (u for _, u in created[:3])
            gid = groups.create_group(c, a, "Rumah Sewa Demo")
            for u in (b, cc):
                c.execute("INSERT INTO group_members(group_id,user_id,status,invited_by,joined_at) VALUES(?,?,'active',?,?)", (gid, u, a, dbm.now_iso()))
            groups.add_expense(c, a, gid, 90, "Groceries", paid_by=a, category="food", today=today)
            groups.add_expense(c, b, gid, 60, "Internet bill", paid_by=b, category="utilities", today=today)
        c.commit()
    finally:
        c.close()
    return [u for u, _ in created]


def purge():
    c = dbm.connect()
    try:
        c.execute("DELETE FROM users WHERE username LIKE 'demo\\_%' ESCAPE '\\'")
        c.execute("DELETE FROM transactions WHERE is_sample=1")
        c.execute("DELETE FROM income WHERE is_sample=1")
        c.commit()
    finally:
        c.close()


# ---------------------------------------------------------------- sample data for ONE existing account
WEEKDAY_FOOD = [("Nasi lemak", "Mak Cik Kiah", 5.0), ("Mee goreng", "Kafe Siswa", 6.5), ("Nasi ayam", "Kafe Fakulti", 8.5), ("Ayam penyet", "Warung Pak Ali", 10.0), ("Maggi cup", "99 Speedmart", 4.5)]
SMALL = [("Teh ais", "Kafe Siswa", 2.5), ("Kopi o", "Kopitiam", 3.0), ("Snacks", "99 Speedmart", 4.0), ("Air mineral", "7-Eleven", 2.0)]


def add_sample_for_user(c, uid, days=14, today=None, seed_value=None):
    """Realistic spending for the last `days` days on an existing account (flagged is_sample=1, removable).
    Includes small daily buys (micro-leak), weekend entertainment, one study and one utilities spend, so every dashboard card has something to show.
    Returns {'transactions': n, 'income': 0|1, 'total_spent': x}. Refuses if sample rows already exist for this user."""
    today = today or date.today()
    if c.execute("SELECT 1 FROM transactions WHERE user_id=? AND is_sample=1", (uid,)).fetchone():
        raise RuntimeError("This account already has sample data. Remove it first (--remove) to regenerate.")
    rnd = random.Random(seed_value if seed_value is not None else uid * 17 + 5)
    start = today - timedelta(days=days - 1)
    n, total, inc = 0, 0.0, 0
    prof = c.execute("SELECT monthly_allowance FROM user_profiles WHERE user_id=?", (uid,)).fetchone()
    allowance = float(prof["monthly_allowance"] or 0) if prof else 0.0
    if not allowance:
        allowance = 600.0
        c.execute("UPDATE user_profiles SET monthly_allowance=? WHERE user_id=?", (allowance, uid))
    if not c.execute("SELECT 1 FROM income WHERE user_id=?", (uid,)).fetchone():
        ledger.add_income(c, uid, allowance, "allowance", start, is_sample=1, today=today)
        inc = 1

    def add(cat, desc, merchant, amt, d):
        nonlocal n, total
        amt = round(amt * rnd.uniform(0.92, 1.12), 2)
        ledger.add_expense(c, uid, amt, cat, desc, merchant, d, source="manual", is_sample=1, today=today)
        n += 1; total += amt

    for i in range(days):
        d = start + timedelta(days=i)
        wk = d.weekday()
        if rnd.random() < 0.08:
            continue                                        # a no-spend day now and then
        desc, m, p = rnd.choice(WEEKDAY_FOOD); add("food", desc, m, p, d)
        if rnd.random() < 0.8:
            desc, m, p = rnd.choice(WEEKDAY_FOOD); add("food", desc, m, p + 2, d)
        if wk < 5 and rnd.random() < 0.85:
            add("transport", "Grab to campus", "Grab", 8.0, d)  # many small rides -> micro-leak card
        if rnd.random() < 0.6:
            desc, m, p = rnd.choice(SMALL); add("food", desc, m, p, d)
        if wk in (5, 6) and rnd.random() < 0.8:
            desc, m, p = rnd.choice([("Wayang", "TGV", 20.0), ("Boba milk tea", "Tealive", 11.9), ("Karaoke dgn kawan", "Neway", 25.0)]); add("entertainment", desc, m, p, d)
    add("study", "Printing nota", "Kedai Fotostat", 6.0, start + timedelta(days=min(3, days - 1)))
    add("utilities", "Topup prepaid", "Digi", 20.0, start + timedelta(days=min(5, days - 1)))
    return {"transactions": n, "income": inc, "total_spent": round(total, 2)}


def remove_sample_for_user(c, uid):
    t = c.execute("DELETE FROM transactions WHERE user_id=? AND is_sample=1", (uid,)).rowcount
    i = c.execute("DELETE FROM income WHERE user_id=? AND is_sample=1", (uid,)).rowcount
    return {"transactions": t, "income": i}
