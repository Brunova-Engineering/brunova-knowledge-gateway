"""Internal, two-sided attestations. No file capability, directory expansion or connector call.

One installation database belongs to a single organization. Both area owners
must agree on the process, company alias, precise recipient, review role and
expiry. A new policy projection, a vacancy or changed assignment invalidates
every subsequent read, as well as writes. No one inherits the old receipt.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import re
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .governance import _actor

TOPICS = {
    "adjustment_validated",
    "evidence_received",
    "deliverable_ready",
    "exception_resolved",
    "period_closed",
}
RESULTS = {"confirmed", "partial", "not_confirmed", "declined"}
WRITES = {"offer", "authorize", "reject", "revoke", "ask", "respond", "withdraw", "acknowledge"}
ROLES = ("owner", "sponsor", "requester", "reviewer", "alternate")


class Unavailable(ValueError):
    """Externally indistinguishable denial, missing subject, changed route or expired receipt."""


def _check(value):
    if not value:
        raise Unavailable("unavailable")


def _keys(data, required="", optional=""):
    wanted = set(required.split())
    _check(isinstance(data, dict) and wanted <= data.keys() <= wanted | set(optional.split()))
    _check(all(isinstance(x, str) and 0 < len(x) <= 140 for x in data.values()))


def _id(text):
    value = UUID(text)
    _check(str(value) == text and value.version == 4)
    return value


def _until(text, now, latest):
    _check(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:Z|[+-]\d\d:\d\d)", text))
    value = datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)
    _check(now < value <= latest)
    return value


def _digest(*args):
    return hashlib.sha256(
        json.dumps(args, sort_keys=True, default=str, separators=(",", ":")).encode()
    ).hexdigest()


def _snapshot(conn, seats):
    """Match a unique, currently occupied role in a live department, never by hierarchy."""
    people = conn.execute(
        """
        SELECT s.code, s.seat_id, s.seat_type, s.role_id, s.department_id, s.context_node_id,
               d.code AS area, a.actor_id, a.assignment_id
        FROM panky_seats s
        JOIN panky_actor_seats a USING(seat_id)
        JOIN panky_actors p USING(actor_id)
        JOIN panky_departments d USING(department_id)
        JOIN panky_roles r USING(role_id)
        JOIN panky_context_nodes n ON n.node_id=s.context_node_id
        JOIN panky_context_nodes m ON m.node_id=d.context_node_id
        WHERE s.code=ANY(%s) AND s.status='active' AND p.status='active'
          AND d.status='active' AND r.status='active' AND n.lifecycle='active'
          AND m.lifecycle='active' AND a.active_from<=now()
          AND (a.active_until IS NULL OR a.active_until>now())
        FOR SHARE OF s,a,d,r,n,m
    """,
        (list(set(seats.values())),),
    ).fetchall()
    lookup = {row["code"]: {k: str(v) for k, v in row.items()} for row in people}
    _check(len(lookup) == len(people) and lookup.keys() == set(seats.values()))
    binding = {k: lookup[v] for k, v in seats.items()}
    source, dest = binding["owner"], binding["sponsor"]
    _check(source["seat_type"] == dest["seat_type"] == "admin" and source["area"] != dest["area"])
    _check(binding["requester"]["area"] == dest["area"])
    for role in ("reviewer", "alternate"):
        if role in binding:
            _check(binding[role]["area"] == source["area"])
    _check(
        not (
            {binding[r]["actor_id"] for r in ("requester", "sponsor")}
            & {binding[r]["actor_id"] for r in ("owner", "reviewer", "alternate") if r in binding}
        )
    )
    _check(
        "alternate" not in binding or binding["reviewer"]["actor_id"] != binding["alternate"]["actor_id"]
    )
    return binding


def _common(route):
    return {
        "route_id": str(route["route_id"]),
        "process": route["process"],
        "entity": route["entity"],
        "until": route["valid_until"].isoformat(),
    }


def _role(route, name, actor):
    return route["binding"].get(name, {}).get("actor_id") == actor


def _reviewer(route, req, now):
    return "alternate" if req["due"] <= now and "alternate" in route["binding"] else "reviewer"


def _minimal(route, req):
    return {
        **_common(route),
        "request_id": str(req["request_id"]),
        "case_ref": req["case_ref"],
        "as_of": req["as_of"].isoformat(),
        "due": req["due"].isoformat(),
    }


def _receipt(route, req, now):
    result = _minimal(route, req)
    if req["state"] == "pending":
        return {**result, "state": "pending", "overdue": req["due"] <= now}
    _check(req["state"] == "responded")
    if req["valid_until"] <= now:
        return {**result, "state": "expired", "use_allowed": False}
    # A refusal never confirms the presence of a document, a reviewer or a customer record.
    if req["response"] == "declined":
        return {**result, "state": "no_confirmation", "use_allowed": False}
    return {
        **result,
        "state": req["response"],
        "answered_at": req["responded_at"].isoformat(),
        "valid_until": req["valid_until"].isoformat(),
        "limited_to_this_question": True,
        "use_allowed": req["response"] == "confirmed",
    }


def _admin_preview(route):
    b = route["binding"]
    return {
        **_common(route),
        "source_area": b["owner"]["area"],
        "recipient_area": b["sponsor"]["area"],
        "requester": b["requester"]["code"],
        "substitute_on_expiry": "alternate" in b,
    }


def _ensure_live(conn, route):
    b = _snapshot(conn, {k: v["code"] for k, v in route["binding"].items()})
    _check(b == route["binding"])


class ConfirmationStore:
    def __init__(self, dsn):
        self.dsn = dsn

    def action(self, proof, action, data, *, events_only=False):
        _check(action in WRITES | {"routes", "receipt", "status", "inbox"})
        _check(isinstance(data, dict) and len(data) < 18)
        with psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=3) as conn:
            conn.execute("SET LOCAL statement_timeout='3s'")
            conn.execute("SET LOCAL lock_timeout='1800ms'")
            conn.execute("SET LOCAL TIME ZONE 'UTC'")
            # Shared with publication.activate's exclusive projection lock.
            conn.execute("SELECT pg_advisory_xact_lock_shared(8642092)")
            actor = _actor(conn, proof["issuer"], proof["subject"], proof["email"])["actor_id"]
            release = conn.execute(
                "SELECT release_id,now() AS stamp FROM panky_policy_releases "
                "WHERE status='active' FOR SHARE"
            ).fetchall()
            _check(len(release) == 1)
            now, rid = release[0]["stamp"], release[0]["release_id"]
            if action in {"inbox", "routes"}:
                _keys(data)
                return self._list(conn, rid, actor, now, action, events_only)
            if action == "status":
                _keys(data, "operation_id")
                found = conn.execute(
                    "SELECT action FROM panky_confirmation_events WHERE operation_id=%s AND actor_id=%s",
                    (_id(data["operation_id"]), actor),
                ).fetchone()
                return {
                    "status": "recorded" if found else "not_verified",
                    "operation_id": data["operation_id"],
                    "action": found["action"] if found else None,
                }
            if action == "receipt":
                _keys(data, "request_id")
                route, req = self._read(conn, rid, data, write=False)
                _check(_role(route, "requester", actor))
                return {"status": "available", "receipt": _receipt(route, req, now)}
            return self._write(conn, rid, actor, now, action, data.copy())

    @staticmethod
    def _read(conn, rid, data, *, write=True):
        request = "request_id" in data
        key = _id(data["request_id"] if request else data["route_id"])
        lookup = "(SELECT route_id FROM panky_confirmations WHERE request_id=%s)" if request else "%s"
        route = conn.execute(
            f"""
            SELECT * FROM panky_confirmation_routes WHERE route_id={lookup}
              AND release_id=%s AND state IN ('active','offered') AND valid_until>now()
        """
            + (" FOR UPDATE" if write else " FOR SHARE"),
            (key, rid),
        ).fetchone()
        _check(route)
        _ensure_live(conn, route)
        if not request:
            return route, None
        _check(route["state"] == "active")
        req = conn.execute(
            "SELECT * FROM panky_confirmations WHERE request_id=%s "
            "AND route_id=%s AND state<>'withdrawn'",
            (key, route["route_id"]),
        ).fetchone()
        _check(req)
        return route, req

    @staticmethod
    def _list(conn, rid, actor, now, action, events_only):
        rows = conn.execute(
            """
            SELECT * FROM panky_confirmation_routes
            WHERE release_id=%s AND state IN ('active','offered') AND valid_until>now()
              AND EXISTS (SELECT 1 FROM jsonb_each(binding) b WHERE b.value->>'actor_id'=%s)
            ORDER BY created_at,route_id LIMIT 201 FOR SHARE
        """,
            (rid, actor),
        ).fetchall()
        result, events = [], []
        partial = len(rows) > 200

        def add(kind, ref, role, deadline, detail):
            if len(result) >= 200:
                return
            event = {"kind": kind, "ref": str(ref), "seat": b[role]["code"], "due": deadline.isoformat()}
            events.append({**event, "revision": _digest(event, detail)})
            result.append({"next": kind, **detail})

        for route in rows[:200]:
            try:
                _ensure_live(conn, route)
            except Unavailable:
                continue
            b = route["binding"]
            admin = _role(route, "owner", actor) or _role(route, "sponsor", actor)
            recipient = _role(route, "requester", actor)
            if action == "routes":
                if admin or (recipient and route["state"] == "active"):
                    info = _admin_preview(route) if admin else _common(route)
                    result.append(
                        {
                            **info,
                            "state": route["state"],
                            "can_ask": recipient and route["state"] == "active",
                            "source_area": b["owner"]["area"],
                        }
                    )
                continue
            if route["state"] == "offered":
                if _role(route, "sponsor", actor):
                    add(
                        "DECIDE_ROUTE",
                        route["route_id"],
                        "sponsor",
                        route["valid_until"],
                        _admin_preview(route),
                    )
                continue
            requests = conn.execute(
                """
                SELECT * FROM panky_confirmations WHERE route_id=%s AND state<>'withdrawn'
                  AND (state='pending' OR acknowledged_at IS NULL OR
                     (valid_until<=now() AND acknowledged_at<valid_until))
                ORDER BY due,request_id LIMIT 201
            """,
                (route["route_id"],),
            ).fetchall()
            partial |= len(requests) > 200
            for req in requests[:200]:
                role = _reviewer(route, req, now)
                if req["state"] == "pending" and _role(route, role, actor):
                    add("VERIFY_AT_SOURCE", req["request_id"], role, req["due"], _minimal(route, req))
                elif req["state"] == "responded" and recipient:
                    expired = req["valid_until"] <= now
                    info = _minimal(route, req)
                    add(
                        "REVIEW_EXPIRY" if expired else "REVISIT_ORIGINAL",
                        req["request_id"],
                        "requester",
                        req["valid_until"],
                        info,
                    )
            if len(result) >= 200:
                partial = True
                break
        if events_only:
            return {"decision_events": events, "decision_events_partial": partial}
        return {"status": "available", action: result, "partial": partial}

    def _write(self, conn, rid, actor, now, action, data):
        preview = data.pop("confirmation", None)
        _keys(
            data,
            "operation_id",
            "owner requester sponsor reviewer process entity valid_until alternate "
            "route_id request_id case_ref as_of due response source_checked",
        )
        operation = _id(data.pop("operation_id"))
        fingerprint = _digest(actor, action, data)
        prior = conn.execute(
            "SELECT actor_id,fingerprint,action FROM panky_confirmation_events WHERE operation_id=%s",
            (operation,),
        ).fetchone()
        if prior:
            _check(prior["actor_id"] == actor and prior["fingerprint"] == fingerprint)
            return {"status": "recorded", "operation_id": str(operation), "action": action}
        req = None
        if action == "offer":
            _keys(data, "owner requester sponsor reviewer process entity valid_until", "alternate")
            _check(data["process"] in TOPICS and re.fullmatch("[A-Z][A-Z0-9_-]{1,23}", data["entity"]))
            b = _snapshot(conn, {key: data[key] for key in ROLES if key in data})
            _check(b["owner"]["actor_id"] == actor)
            valid = _until(data["valid_until"], now, now + timedelta(days=90))
            scope = _digest(rid, b, data["process"], data["entity"])
            route = {
                "route_id": operation,
                "binding": b,
                "valid_until": valid,
                "entity": data["entity"],
                "process": data["process"],
                "state": "offered",
            }
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (int(scope[:15], 16),))
            duplicate = conn.execute(
                "SELECT 1 FROM panky_confirmation_routes WHERE scope_hash=%s "
                "AND state IN ('active','offered') AND valid_until>now()",
                (scope,),
            ).fetchone()
            _check(not duplicate)
            disclosure = {**_admin_preview(route), **{k: b[k]["code"] for k in b}}
        else:
            if action in {"authorize", "reject", "revoke"}:
                _keys(data, "route_id")
            elif action == "ask":
                _keys(data, "route_id case_ref as_of due")
            elif action == "respond":
                _keys(data, "request_id response valid_until", "source_checked")
            else:
                _keys(data, "request_id")
            route, req = self._read(conn, rid, data)
            b = route["binding"]
            if action in {"authorize", "reject"}:
                _check(route["state"] == "offered" and _role(route, "sponsor", actor))
                disclosure = _admin_preview(route)
            elif action == "revoke":
                _check(_role(route, "owner", actor) or _role(route, "sponsor", actor))
                disclosure = _admin_preview(route)
            elif action == "ask":
                _check(route["state"] == "active" and _role(route, "requester", actor))
                _check(re.fullmatch("[0-9a-f]{16,32}", data["case_ref"]))
                cutoff = date.fromisoformat(data["as_of"])
                _check(cutoff.isoformat() == data["as_of"] and cutoff <= now.date())
                due = _until(data["due"], now, min(route["valid_until"], now + timedelta(days=31)))
                _check(due < route["valid_until"])
                _check(
                    not conn.execute(
                        "SELECT 1 FROM panky_confirmations WHERE route_id=%s "
                        "AND case_ref=%s AND as_of=%s AND state<>'withdrawn'",
                        (route["route_id"], data["case_ref"], cutoff),
                    ).fetchone()
                )
                disclosure = {**_common(route), **data, "destination": b["owner"]["area"]}
            else:
                disclosure = _minimal(route, req)
                if action == "respond":
                    role = _reviewer(route, req, now)
                    _check(req["state"] == "pending" and _role(route, role, actor))
                    _check(data["response"] in RESULTS)
                    _check(
                        data.get("source_checked") == "yes"
                        if data["response"] != "declined"
                        else "source_checked" not in data
                    )
                    valid = _until(
                        data["valid_until"], now, min(route["valid_until"], now + timedelta(days=31))
                    )
                    disclosure.update(
                        response=data["response"],
                        valid_until=valid.isoformat(),
                        destination=b["requester"]["area"],
                        recipient=b["requester"]["code"],
                    )
                elif action == "withdraw":
                    _check(
                        _role(route, "owner", actor)
                        or (req["state"] == "pending" and _role(route, "requester", actor))
                        or (req["state"] == "responded" and _role(route, req["answered_by"], actor))
                    )
                else:
                    _check(
                        action == "acknowledge"
                        and _role(route, "requester", actor)
                        and req["state"] == "responded"
                    )
                    _check(
                        not req["acknowledged_at"] or req["acknowledged_at"] < req["valid_until"] <= now
                    )
                    disclosure = _receipt(route, req, now)
        # The preview is a compare-and-set, never a credential. Re-evaluate every permission above.
        expected = _digest(rid, actor, operation, action, data, route, req, disclosure)
        if preview is None:
            return {
                "status": "preview",
                "operation_id": str(operation),
                "action": action,
                "summary": disclosure,
                "confirmation": expected,
                "grants_modified": False,
            }
        _check(preview == expected)
        route_id = route["route_id"]
        request_id = req["request_id"] if req else None
        if action == "offer":
            conn.execute(
                "INSERT INTO panky_confirmation_routes "
                "(route_id,release_id,process,entity,binding,scope_hash,state,valid_until) "
                "VALUES(%s,%s,%s,%s,%s,%s,'offered',%s)",
                (route_id, rid, data["process"], data["entity"], Jsonb(b), scope, valid),
            )
        elif action in {"authorize", "reject", "revoke"}:
            state = {"authorize": "active", "reject": "rejected", "revoke": "revoked"}[action]
            conn.execute(
                "UPDATE panky_confirmation_routes SET state=%s WHERE route_id=%s", (state, route_id)
            )
        elif action == "ask":
            request_id = operation
            conn.execute(
                "INSERT INTO panky_confirmations(request_id,route_id,case_ref,as_of,due,state) "
                "VALUES(%s,%s,%s,%s,%s,'pending')",
                (request_id, route_id, data["case_ref"], cutoff, due),
            )
        elif action == "respond":
            conn.execute(
                "UPDATE panky_confirmations SET response=%s,answered_by=%s,responded_at=now(), "
                "state='responded',valid_until=%s WHERE request_id=%s AND state='pending'",
                (data["response"], role, valid, request_id),
            )
        elif action == "withdraw":
            conn.execute(
                "UPDATE panky_confirmations SET state='withdrawn',response=NULL,"
                "responded_at=NULL,valid_until=NULL,answered_by=NULL,acknowledged_at=NULL "
                "WHERE request_id=%s",
                (request_id,),
            )
        else:
            conn.execute(
                "UPDATE panky_confirmations SET acknowledged_at=now() WHERE request_id=%s", (request_id,)
            )
        conn.execute(
            "INSERT INTO panky_confirmation_events "
            "(operation_id,actor_id,route_id,request_id,action,fingerprint) VALUES (%s,%s,%s,%s,%s,%s)",
            (operation, actor, route_id, request_id, action, fingerprint),
        )
        return {
            "status": "recorded",
            "operation_id": str(operation),
            "action": action,
            "route_id": str(route_id),
            "request_id": str(request_id) if request_id else None,
            "grants_modified": False,
        }
