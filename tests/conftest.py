import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_tmp = tempfile.mkdtemp(prefix="sbtest_")
os.environ["DB_PATH"] = str(Path(_tmp) / "test.db")
os.environ["UPLOAD_DIR"] = str(Path(_tmp) / "uploads")
os.environ["TELEGRAM_BOT_TOKEN"] = ""
os.environ["GOOGLE_MAPS_API_KEY"] = ""
os.environ["ENABLE_SCHEDULER"] = "0"
os.environ["WIKI_FALLBACK"] = "0"

import pytest  # noqa: E402

TODAY = "2026-12-07"


@pytest.fixture(autouse=True)
def _reset_throttle():
    from app import security
    security._FAILS.clear()
    yield


@pytest.fixture()
def app(tmp_path, monkeypatch):
    from app import config, db
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(config, "K_ANON_MIN", 5)
    from app import create_app
    a = create_app({"TESTING": True, "TODAY": TODAY})
    yield a


class Client:
    """Flask test client that carries the CSRF token like the browser does."""
    def __init__(self, app):
        self.c = app.test_client()
        self.tok = None

    def _tok(self):
        if not self.tok:
            html = self.c.get("/login").get_data(as_text=True)
            self.tok = html.split('name="csrf-token" content="')[1].split('"')[0]
        return self.tok

    def _h(self, extra=None):
        h = {"X-CSRF-Token": self._tok()}
        h.update(extra or {})
        return h

    def get(self, *a, **k): return self.c.get(*a, **k)
    def post(self, url, json=None, **k): return self.c.post(url, json=json, headers=self._h(), **k)
    def put(self, url, json=None): return self.c.put(url, json=json, headers=self._h())
    def delete(self, url): return self.c.delete(url, headers=self._h())

    def logout(self):
        r = self.post("/api/auth/logout")
        self.tok = None  # a real browser reloads /login and gets a fresh token
        return r

    def register(self, name, pw="Passw0rdX", **kw):
        r = self.post("/api/auth/register", {"username": name, "email": f"{name}@x.my", "password": pw, "display_name": name.title(), **kw})
        assert r.status_code == 201, r.get_json()
        self.tok = None
        return self

    def login(self, name, pw="Passw0rdX"):
        r = self.post("/api/auth/login", {"username": name, "password": pw})
        self.tok = None
        return r


@pytest.fixture()
def client(app):
    return Client(app)


@pytest.fixture()
def make_client(app):
    def _m(name=None, **kw):
        cl = Client(app)
        if name:
            cl.register(name, **kw)
        return cl
    return _m
