from tests.conftest import *  # noqa


def test_join_by_code(make_client):
    a, b, o = make_client("gca1"), make_client("gcb1"), make_client("gco1")
    gid = a.post("/api/groups", {"name": "Rumah"}).get_json()["id"]
    code = a.get(f"/api/groups/{gid}").get_json()["group"]["invite_code"]
    assert len(code) == 8 and a.get(f"/api/groups/{gid}").get_json()["is_owner"]
    assert b.post("/api/groups/join", {"code": "ZZZZZZZZ"}).status_code == 400
    r = b.post("/api/groups/join", {"code": code.lower()})
    assert r.status_code == 201 and r.get_json()["id"] == gid
    d = b.get(f"/api/groups/{gid}").get_json()
    assert len(d["members"]) == 2 and not d["is_owner"]
    assert b.post("/api/groups/join", {"code": code}).status_code == 400          # already in
    assert o.post(f"/api/groups/{gid}/code/reset").status_code == 403             # outsider
    assert b.post(f"/api/groups/{gid}/code/reset").status_code == 403             # not owner
    new = a.post(f"/api/groups/{gid}/code/reset").get_json()["code"]
    assert new != code
    assert o.post("/api/groups/join", {"code": code}).status_code == 400          # old code dead
    assert o.post("/api/groups/join", {"code": new}).status_code == 201


def test_join_accepts_pending_invite_and_throttle(make_client):
    a, b = make_client("gca2"), make_client("gcb2")
    gid = a.post("/api/groups", {"name": "Trip"}).get_json()["id"]
    a.post(f"/api/groups/{gid}/invite", {"identifier": "gcb2"})
    code = a.get(f"/api/groups/{gid}").get_json()["group"]["invite_code"]
    assert b.post("/api/groups/join", {"code": code}).status_code == 201
    assert len(a.get(f"/api/groups/{gid}").get_json()["members"]) == 2
    c = make_client("gcc2")
    codes = [c.post("/api/groups/join", {"code": "AAAAAAA%d" % i}).status_code for i in range(10)]
    assert 429 in codes
