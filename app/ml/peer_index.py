"""Feature 9 - 'Students like you' spending index (Random Forest + cross-conformal interval).

Data: data/external/university_students_monthly_expenses.csv (105 survey rows, 2022, amounts in an unspecified foreign dollar).
Because the currency and cost of living do not match Malaysia, the model never outputs money. The target is a RELATIVE
index = student's monthly expenses / average student's monthly expenses (1.00 = average, 1.20 = 20% above average).
The app shows the index only; it is not converted to RM.

Gender is NOT used as an input (a spending estimate should not depend on gender). 
Uncertainty: cross-conformal prediction. Out-of-fold residuals from repeated 5-fold CV give an 80% interval that is
valid on average without assuming a distribution. With only ~99 rows the interval is wide; that is shown, not hidden."""
from functools import lru_cache

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.model_selection import KFold, RepeatedKFold, cross_val_predict
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import OneHotEncoder

from app import config

CSV = config.BASE_DIR / "data" / "external" / "university_students_monthly_expenses.csv"
TARGET = "Monthly_expenses_$"
CAT = ["Living", "Scholarship", "Part_time_job", "Transporting", "Smoking", "Drinks", "Games_&_Hobbies", "Cosmetics_&_Self-care", "Monthly_Subscription"]
NUM = ["Age", "Study_year"]
FEATURES = CAT + NUM
ALPHA = 0.2  # 80% interval
CHOICES = {"Living": ["Home", "Hostel"], "Scholarship": ["No", "Yes"], "Part_time_job": ["No", "Yes"], "Transporting": ["No", "Motorcycle", "Car"],
           "Smoking": ["No", "Yes"], "Drinks": ["No", "Yes"], "Games_&_Hobbies": ["No", "Yes"], "Cosmetics_&_Self-care": ["No", "Yes"],
           "Monthly_Subscription": ["No", "Yes"]}
# API field name -> dataset column
FIELDS = {"living": "Living", "scholarship": "Scholarship", "part_time_job": "Part_time_job", "transport": "Transporting", "smoking": "Smoking",
          "drinks": "Drinks", "hobbies": "Games_&_Hobbies", "self_care": "Cosmetics_&_Self-care", "subscription": "Monthly_Subscription",
          "age": "Age", "study_year": "Study_year"}


def load():
    d = pd.read_csv(CSV)
    d.columns = [c.strip() for c in d.columns]
    for c in d.select_dtypes(exclude="number"):
        d[c] = d[c].astype(str).str.strip().replace({"nan": np.nan})
    d = d.dropna(subset=[TARGET]).reset_index(drop=True)
    return d[FEATURES], d[TARGET] / d[TARGET].mean(), float(d[TARGET].mean())


def _pre():
    return ColumnTransformer([
        ("c", make_pipeline(SimpleImputer(strategy="most_frequent"), OneHotEncoder(handle_unknown="ignore")), CAT),
        ("n", SimpleImputer(strategy="median"), NUM)])


def candidates():
    return {"Ridge": Ridge(alpha=3), "RandomForest": RandomForestRegressor(300, min_samples_leaf=3, random_state=0, n_jobs=1),
            "ExtraTrees": ExtraTreesRegressor(300, min_samples_leaf=3, random_state=0, n_jobs=1)}


def pipeline(model):
    return Pipeline([("pre", _pre()), ("m", model)])


def evaluate(n_repeats=10, seed=0):
    """Repeated 5-fold CV against a predict-the-mean baseline. Errors are in index units (1.0 = average student)."""
    X, y, _ = load()
    cv = RepeatedKFold(n_splits=5, n_repeats=n_repeats, random_state=seed)
    out = {"n": int(len(y))}
    models = {"mean_baseline": None, **candidates()}
    for name, m in models.items():
        maes, r2s = [], []
        for tr, te in cv.split(X):
            if m is None:
                pred = np.full(len(te), y.iloc[tr].mean())
            else:
                pred = pipeline(m).fit(X.iloc[tr], y.iloc[tr]).predict(X.iloc[te])
            err = y.iloc[te].values - pred
            maes.append(np.abs(err).mean())
            r2s.append(1 - (err ** 2).sum() / ((y.iloc[te].values - y.iloc[te].mean()) ** 2).sum())
        out[name] = {"mae_index": round(float(np.mean(maes)), 3), "mae_sd": round(float(np.std(maes)), 3), "r2": round(float(np.mean(r2s)), 3)}
    base = out["mean_baseline"]["mae_index"]
    for k in candidates():
        out[k]["error_reduction_vs_baseline_pct"] = round(100 * (1 - out[k]["mae_index"] / base), 1)
    out["interval"] = interval_check(seed)
    return out


def interval_check(seed=0):
    """Does the cross-conformal 80% interval really cover ~80% of unseen students? (outer 5-fold; calibrate inside the training part)"""
    X, y, _ = load()
    hits, widths = [], []
    for tr, te in KFold(5, shuffle=True, random_state=seed).split(X):
        Xt, yt = X.iloc[tr], y.iloc[tr]
        oof = cross_val_predict(pipeline(candidates()["RandomForest"]), Xt, yt, cv=KFold(5, shuffle=True, random_state=seed))
        q = _qhat(np.abs(yt.values - oof), ALPHA)
        pred = pipeline(candidates()["RandomForest"]).fit(Xt, yt).predict(X.iloc[te])
        hits += list(np.abs(y.iloc[te].values - pred) <= q)
        widths.append(2 * q)
    return {"target_coverage": 1 - ALPHA, "observed_coverage": round(float(np.mean(hits)), 3), "mean_width_index": round(float(np.mean(widths)), 3)}


def _qhat(res, alpha):
    n = len(res)
    return float(np.quantile(res, min(np.ceil((n + 1) * (1 - alpha)) / n, 1.0)))


@lru_cache(maxsize=1)
def _fitted():
    X, y, mean = load()
    oof = cross_val_predict(pipeline(candidates()["RandomForest"]), X, y, cv=KFold(5, shuffle=True, random_state=0))
    q = _qhat(np.abs(y.values - oof), ALPHA)
    model = pipeline(candidates()["RandomForest"]).fit(X, y)
    return model, q, len(y), X


def clean_inputs(raw):
    """Validate user input; unknown or blank fields are left empty (the model fills them with the most common value)."""
    row, used = {c: np.nan for c in FEATURES}, 0
    for k, col in FIELDS.items():
        v = raw.get(k)
        if v in (None, ""):
            continue
        if col in CHOICES:
            v = str(v).strip().capitalize() if str(v).lower() != "part_time" else v
            match = [c for c in CHOICES[col] if c.lower() == str(v).lower()]
            if not match:
                raise ValueError(f"{k} must be one of: {', '.join(CHOICES[col])}.")
            row[col] = match[0]
        else:
            try:
                x = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"{k} must be a number.")
            lo, hi = (16, 40) if col == "Age" else (1, 6)
            if not lo <= x <= hi:
                raise ValueError(f"{k} must be between {lo} and {hi}.")
            row[col] = x
        used += 1
    return row, used


def predict(raw):
    row, used = clean_inputs(raw)
    if used == 0:
        raise ValueError("Answer at least one question.")
    model, q, n, _ = _fitted()
    idx = float(model.predict(pd.DataFrame([row], columns=FEATURES))[0])
    lo, hi = max(idx - q, 0.0), idx + q
    pct = round((idx - 1) * 100)
    return {"index": round(idx, 2), "vs_average_pct": pct, "low": round(lo, 2), "high": round(hi, 2), "answered": used, "of": len(FIELDS),
            "n_students": n, "interval": "80% cross-conformal", "text": _text(pct, lo, hi)}


def _side(x):
    x = round(x)
    return "about the same" if x == 0 else f"{abs(x)}% {'more' if x > 0 else 'less'}"


def _text(pct, lo, hi):
    rng = f"It could be anywhere from {_side((lo - 1) * 100)} to {_side((hi - 1) * 100)}."
    if abs(pct) < 2:
        return f"Students like you spend about the same as the average student in the survey. {rng}"
    return f"Students like you spend about {abs(pct)}% {'more' if pct > 0 else 'less'} than the average student in the survey. {rng}"


def info():
    return {"source": "University Students Monthly Expenses survey (105 students, 2022; currency not stated, so no money is shown)",
            "model": "Random Forest on relative spending index; Ridge and Extra Trees compared",
            "uncertainty": "cross-conformal prediction (80% interval)", "gender_used": False, "choices": CHOICES}
