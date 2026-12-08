from tests.conftest import TODAY


def trio(make_client):
    a, b, c = make_client("grpa"), make_client("grpb"), make_client("grpc")
    gid = a.post("/api/groups", {"name": "Rumah"}).get_json()["id"]
    for cl, n in ((a, "grpb"), (a, "grpc")):
        assert cl.post(f"/api/groups/{gid}/invite", {"identifier": n}).status_code == 200
    for cl in (b, c):
        assert cl.post(f"/api/groups/{gid}/respond", {"accept": True}).status_code == 200
    return a, b, c, gid


def ids(a, gid):
    return {m["name"]: m["user_id"] for m in a.get(f"/api/groups/{gid}").get_json()["members"]}


def test_equal_split_no_duplicate_personal_rows(make_client):
    a, b, c, gid = trio(make_client)
    r = a.post(f"/api/groups/{gid}/expenses", {"amount": 90, "description": "Groceries", "date": TODAY})
    assert r.status_code == 201
    for cl in (a, b, c):
        t = cl.get("/api/transactions").get_json()
        assert t["count"] == 1 and t["total"] == 30.0 and t["items"][0]["source"] == "group"  # share only, never RM90
    d = a.get(f"/api/groups/{gid}").get_json()
    bal = {m["name"]: m["balance"] for m in d["members"]}
    assert bal["Grpa"] == 60 and bal["Grpb"] == -30 and bal["Grpc"] == -30


def test_uneven_split_adds_up_to_the_sen(make_client):
    a, b, c, gid = trio(make_client)
    a.post(f"/api/groups/{gid}/expenses", {"amount": 10, "description": "Teh", "date": TODAY})
    totals = [cl.get("/api/transactions").get_json()["total"] for cl in (a, b, c)]
    assert round(sum(totals), 2) == 10.0 and sorted(totals) == [3.33, 3.33, 3.34]


def test_custom_split_must_match_total(make_client):
    a, b, c, gid = trio(make_client)
    m = ids(a, gid)
    bad = a.post(f"/api/groups/{gid}/expenses", {"amount": 50, "description": "x", "split_type": "custom", "custom_shares": {str(m["Grpa"]): 10, str(m["Grpb"]): 10}})
    assert bad.status_code == 400
    ok = a.post(f"/api/groups/{gid}/expenses", {"amount": 50, "description": "x", "split_type": "custom", "date": TODAY,
                                                "custom_shares": {str(m["Grpa"]): 10, str(m["Grpb"]): 15, str(m["Grpc"]): 25}})
    assert ok.status_code == 201
    assert c.get("/api/transactions").get_json()["total"] == 25.0


def test_settlement_flow_pending_then_paid(make_client):
    a, b, c, gid = trio(make_client)
    a.post(f"/api/groups/{gid}/expenses", {"amount": 90, "description": "Groceries", "date": TODAY})
    m = ids(a, gid)
    assert b.post(f"/api/groups/{gid}/settlements", {"from_user": m["Grpb"], "to_user": m["Grpa"], "amount": 100}).status_code == 400  # more than owed
    sid = b.post(f"/api/groups/{gid}/settlements", {"from_user": m["Grpb"], "to_user": m["Grpa"], "amount": 30}).get_json()["id"]
    assert b.post(f"/api/settlements/{sid}/paid").status_code == 403  # debtor cannot confirm own payment
    assert a.post(f"/api/settlements/{sid}/paid").status_code == 200
    bal = {x["name"]: x["balance"] for x in a.get(f"/api/groups/{gid}").get_json()["members"]}
    assert bal["Grpb"] == 0 and bal["Grpa"] == 30
    assert b.get("/api/transactions").get_json()["total"] == 30.0  # settling is NOT a new personal expense


def test_non_member_blocked_and_outsider_cannot_see(make_client):
    a, b, c, gid = trio(make_client)
    out = make_client("grpout")
    assert out.get(f"/api/groups/{gid}").status_code == 403
    assert out.post(f"/api/groups/{gid}/expenses", {"amount": 5, "description": "x"}).status_code == 403


def test_deleting_group_expense_removes_everyones_share(make_client):
    a, b, c, gid = trio(make_client)
    eid = a.post(f"/api/groups/{gid}/expenses", {"amount": 90, "description": "Groceries", "date": TODAY}).get_json()["id"]
    assert b.delete(f"/api/groups/{gid}/expenses/{eid}").status_code == 403
    assert a.delete(f"/api/groups/{gid}/expenses/{eid}").status_code == 200
    assert b.get("/api/transactions").get_json()["count"] == 0


def test_group_ledger_rows_cannot_be_edited_individually(make_client):
    a, b, c, gid = trio(make_client)
    a.post(f"/api/groups/{gid}/expenses", {"amount": 90, "description": "G", "date": TODAY})
    tid = b.get("/api/transactions").get_json()["items"][0]["id"]
    assert b.put(f"/api/transactions/{tid}", {"amount": 1}).status_code == 400
    assert b.delete(f"/api/transactions/{tid}").status_code == 400


def test_invite_requires_existing_student(make_client):
    a = make_client("grpsolo")
    gid = a.post("/api/groups", {"name": "Solo"}).get_json()["id"]
    assert a.post(f"/api/groups/{gid}/invite", {"identifier": "nobody_here"}).status_code == 400
