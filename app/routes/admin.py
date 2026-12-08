"""Separate administrator interface: anonymised welfare analytics only. Admins never see individual students or transactions."""
import json
from datetime import date

from flask import Blueprint, current_app, g, jsonify, request

from app import config
from app import security
from app.security import role_required
from app.services import welfare

bp = Blueprint("admin_api", __name__, url_prefix="/api/admin")


def _today():
    t = current_app.config.get("TODAY")
    return date.fromisoformat(t) if t else date.today()


def _uid():
    return security.current_user()["id"]


@bp.get("/welfare")
@role_required("admin")
def overview():
    from app import db as dbm
    g.db  # noqa
    dbm.audit(g.db, _uid(), "view", "welfare_overview", None, ip=security.log_ip())
    return jsonify(overview=welfare.overview(g.db, _today()), trend=welfare.weekly_trend(g.db, _today()),
                   exam=welfare.exam_comparison(g.db, _today()), exam_periods=welfare.exam_periods(g.db))


@bp.post("/exam-periods")
@role_required("admin")
def add_exam():
    d = request.get_json(silent=True) or {}
    try:
        pid = welfare.add_exam_period(g.db, _uid(), d.get("label"), d.get("start_date"), d.get("end_date"), security.log_ip())
    except ValueError as e:
        return jsonify(error=str(e)), 400
    return jsonify(id=pid), 201


@bp.delete("/exam-periods/<int:pid>")
@role_required("admin")
def del_exam(pid):
    welfare.delete_exam_period(g.db, _uid(), pid, security.log_ip())
    return jsonify(ok=True)


@bp.get("/chatbot-metrics")
@role_required("admin")
def chatbot_metrics():
    """System health of the chatbot (counts/latency only - never message text)."""
    rows = g.db.execute("SELECT decision, COUNT(*) n, AVG(latency_ms) lat, AVG(confidence) conf FROM chatbot_interactions GROUP BY decision").fetchall()
    return jsonify(items=[{"decision": r["decision"], "count": r["n"], "avg_latency_ms": round(r["lat"] or 0, 1), "avg_confidence": round(r["conf"] or 0, 3)} for r in rows],
                   backend=config.INTENT_BACKEND)


@bp.get("/evaluation")
@role_required("admin")
def evaluation():
    path = config.BASE_DIR / "reports" / "evaluation.json"
    if not path.exists():
        return jsonify(available=False, hint="Run: python scripts/evaluate.py")
    return jsonify(available=True, report=json.loads(path.read_text(encoding="utf-8")))
