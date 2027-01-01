"""Closed-loop, two-area confirmation tests. Run only on a disposable policy database."""

from datetime import datetime, timezone, timedelta
from uuid import uuid4
import json

import psycopg
import pytest

from policy_backend_v2.confirmations import ConfirmationStore, Unavailable
from policy_backend_v2.models import Policy
from policy_backend_v2.publication import activate
from test_store_integration import db as db, example


def stamp(days):
    return (datetime.now(timezone.utc) + timedelta(days=days)).replace(microsecond=0).isoformat()


def proof(name):
    return {
        "issuer": "https://accounts.google.com",
        "subject": "subject-" + name,
        "email": name + "@example.invalid",
    }


def tenant(dsn, monkeypatch):
    monkeypatch.setenv("PRISMA_TENANT_ID", "example")
    monkeypatch.setenv("PRISMA_GITHUB_ORG", "ExampleOrg")
    policy, registry, topology = example()
    p = policy.model_dump(mode="json")
    p["schema_version"] = 3
    p["founder_actor_id"] = "act_jorge"
    for seat in p["seats"]:
        seat["seat_type"] = "admin" if seat["code"] == "management_01" else "basic"
    for resource in p["resources"]:
        resource["owner_seat"] = "dev_01" if resource["code"] == "hq_drive" else "finance_contributor"
    for name, area, seat_type in [
        ("origin", "finance", "admin"),
        ("sponsor", "hq", "admin"),
        ("review", "finance", "basic"),
        ("backup", "finance", "basic"),
    ]:
        actor = "act_" + name
        code = name + "_01"
        node = "ctx_" + name + "_01"
        p["actors"].append({"actor_id": actor})
        registry["actors"][actor] = {
            "status": "active",
            "roles": ["developer"],
            "identities": {
                "google_oidc": {"email": name + "@example.invalid"},
                "github": {"login": name + "-gh"},
            },
        }
        p["context_nodes"].append(
            {"node_id": node, "parent_node_id": "ctx_" + area, "kind": "seat", "visibility": "owner"}
        )
        p["seats"].append(
            {
                "code": code,
                "department": area,
                "seat_type": seat_type,
                "role": "developer",
                "context_node_id": node,
                "occupants": [actor],
            }
        )
        topology["_seats"][code] = {"status": "active", "occupied_by": [actor]}
        topology["nodes"][node] = {
            "parent_id": "ctx_" + area,
            "seat_id": code,
            "owner_class": "organization",
            "backing_bindings": [
                {
                    "store_id": "store_" + node,
                    "repository": "Pancracio-s/repo-" + node,
                    "mode": "authoritative",
                    "generation": 1,
                    "local_path": "domains/nodes/" + node,
                }
            ],
        }
    return Policy.model_validate(p), registry, topology


def corridor():
    return {
        "owner": "origin_01",
        "sponsor": "sponsor_01",
        "requester": "dev_01",
        "reviewer": "review_01",
        "alternate": "backup_01",
        "process": "adjustment_validated",
        "entity": "DEMO-31",
        "valid_until": stamp(20),
    }


def query(rid):
    return {"route_id": rid, "as_of": stamp(-1)[:10], "case_ref": uuid4().hex, "due": stamp(2)}


def answer(qid, response="confirmed"):
    return {
        "request_id": qid,
        "response": response,
        "valid_until": stamp(8),
        **({} if response == "declined" else {"source_checked": "yes"}),
    }


@pytest.fixture
def router(db, monkeypatch):
    policy = tenant(db, monkeypatch)
    activate(db, *policy, "b" * 40)
    store = ConfirmationStore(db)

    def request(who, action, payload=None, *, events=False):
        return store.action(proof(who), action, payload or {}, events_only=events)

    def submit(who, action, data):
        body = {**data, "operation_id": str(uuid4())}
        preview = request(who, action, body)
        assert preview["status"] == "preview" and not preview["grants_modified"]
        body["confirmation"] = preview["confirmation"]
        result = request(who, action, body)
        assert result["status"] == "recorded" and not result["grants_modified"]
        assert request(who, action, body)["operation_id"] == body["operation_id"]
        return result

    return request, submit, policy


def approved(request, submit):
    offer = submit("origin", "offer", corridor())
    rid = offer["route_id"]
    assert request("dev", "routes")["routes"] == []
    assert request("sponsor", "inbox", events=True)["decision_events"][0]["kind"] == "DECIDE_ROUTE"
    with pytest.raises(Unavailable):
        submit("origin", "authorize", {"route_id": rid})
    submit("sponsor", "authorize", {"route_id": rid})
    visible = request("dev", "routes")["routes"][0]
    assert visible["can_ask"] and "reviewer" not in visible
    return rid


def test_live_corridor_scoped_answers_and_revocation(db, router):
    request, submit, _ = router

    def counts():
        with psycopg.connect(db) as conn:
            return tuple(
                conn.execute("SELECT count(*) FROM " + name).fetchone()[0]
                for name in (
                    "panky_grants",
                    "panky_department_resources",
                    "panky_context_rules",
                    "panky_resource_share_requests",
                    "panky_grant_uses",
                )
            )

    before = counts()
    rid = approved(request, submit)
    payload = query(rid)
    q = submit("dev", "ask", payload)["request_id"]
    ref = {"request_id": q}
    with pytest.raises(Unavailable):
        submit("dev", "ask", payload)
    with pytest.raises(Unavailable):
        submit("dev", "ask", {**query(rid), "attachment": "no"})
    assert request("dev", "receipt", ref)["receipt"]["state"] == "pending"
    assert not request("jorge", "inbox")["inbox"] and not request("jorge", "routes")["routes"]
    assert request("review", "inbox")["inbox"][0]["case_ref"] == payload["case_ref"]
    assert not request("backup", "inbox")["inbox"]
    signal = request("review", "inbox", events=True)["decision_events"][0]
    assert (
        set(signal) == {"kind", "ref", "seat", "due", "revision"} and signal["kind"] == "VERIFY_AT_SOURCE"
    )
    for name in ("dev", "jorge", "backup", "sponsor", "origin"):
        with pytest.raises(Unavailable):
            submit(name, "respond", answer(q))
    with pytest.raises(Unavailable):
        submit("review", "respond", {**answer(q), "source_checked": "no"})
    op = submit("review", "respond", answer(q))
    assert request("review", "status", {"operation_id": op["operation_id"]})["status"] == "recorded"
    assert request("jorge", "status", {"operation_id": op["operation_id"]})["status"] == "not_verified"
    inbox = request("dev", "inbox")
    assert "confirmed" not in json.dumps(inbox) and inbox["inbox"][0]["next"] == "REVISIT_ORIGINAL"
    for name in ("origin", "sponsor", "jorge", "backup", "review"):
        with pytest.raises(Unavailable):
            request(name, "receipt", ref)
    result = request("dev", "receipt", ref)["receipt"]
    assert result["state"] == "confirmed" and result["use_allowed"]
    assert "review_01" not in json.dumps(result) and "actor" not in json.dumps(result)
    submit("dev", "acknowledge", ref)
    assert not request("dev", "inbox")["inbox"]
    submit("origin", "revoke", {"route_id": rid})
    with pytest.raises(Unavailable):
        request("dev", "receipt", ref)
    assert not request("dev", "routes")["routes"] and counts() == before
    with psycopg.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM panky_confirmation_events").fetchone()[0] == 6


def test_escalation_expiry_minimization_and_withdrawal(db, router):
    request, submit, _ = router
    rid = approved(request, submit)
    for i, kind in enumerate(["declined", "partial", "not_confirmed", "confirmed"]):
        q = submit("dev", "ask", query(rid))["request_id"]
        ref = {"request_id": q}
        with psycopg.connect(db) as conn:
            conn.execute(
                "UPDATE panky_confirmations SET due=now()-interval '1 hour',"
                " created_at=now()-interval '1 day' WHERE request_id=%s",
                (q,),
            )
        assert not request("review", "inbox")["inbox"]
        assert request("backup", "inbox")["inbox"][0]["request_id"] == q
        with pytest.raises(Unavailable):
            submit("review", "respond", answer(q, kind))
        submit("backup", "respond", answer(q, kind))
        reply = request("dev", "receipt", ref)["receipt"]
        assert reply["use_allowed"] == (kind == "confirmed")
        if not i:
            assert reply["state"] == "no_confirmation" and "answered_at" not in reply
        if kind == "confirmed":
            submit("dev", "acknowledge", ref)
            with psycopg.connect(db) as conn:
                conn.execute(
                    "UPDATE panky_confirmations SET valid_until=now()-interval '1 minute',"
                    " responded_at=now()-interval '2 minutes',acknowledged_at=now()-interval '80 seconds' "
                    "WHERE request_id=%s",
                    (q,),
                )
            expired = request("dev", "receipt", ref)["receipt"]
            assert expired["state"] == "expired" and "confirmed" not in json.dumps(expired)
            assert request("dev", "inbox")["inbox"][0]["next"] == "REVIEW_EXPIRY"
            submit("dev", "acknowledge", ref)
            assert not request("dev", "inbox")["inbox"]
        submit("backup", "withdraw", ref)
        with pytest.raises(Unavailable):
            request("dev", "receipt", ref)


def test_stale_approval_and_no_seat_inheritance(router, db):
    request, submit, policy = router
    for bad in [
        {"owner": "finance_contributor"},
        {"alternate": "review_01"},
        {"requester": "finance_contributor"},
        {"reviewer": "dev_01"},
        {"entity": "correo@example.invalid"},
        {"valid_until": stamp(120)},
    ]:
        with pytest.raises(Unavailable):
            submit("origin", "offer", {**corridor(), **bad})
    rid = approved(request, submit)
    data = {**query(rid), "operation_id": str(uuid4())}
    preview = request("dev", "ask", data)
    with pytest.raises(Unavailable):
        request("dev", "ask", {**data, "case_ref": uuid4().hex, "confirmation": preview["confirmation"]})
    q = submit("dev", "ask", query(rid))["request_id"]
    submit("review", "respond", answer(q))
    with psycopg.connect(db) as conn:
        conn.execute("UPDATE panky_actor_seats SET active_until=now() WHERE actor_id='act_review'")
    with pytest.raises(Unavailable):
        request("dev", "receipt", {"request_id": q})
    assert not request("dev", "inbox")["inbox"]
    activate(db, *policy, "c" * 40)
    assert not request("origin", "routes")["routes"]
    with pytest.raises(Unavailable):
        request("dev", "receipt", {"request_id": q})
