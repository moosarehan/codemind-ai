"""Symbol extraction, dependency resolution statuses, recursive-CTE traversals (callers, impact, tests)."""
from __future__ import annotations

import uuid

from app.database.models import DependencyEdge, Symbol
from app.intelligence.call_graph import build_graph
from app.intelligence.impact_analysis import callees, callers, impact, related_tests
from app.intelligence.symbols import analyze_file

from .conftest import make_user_repo

FILES = {
    "app/security.py": "def verify_password(p, h):\n    return p == h\n\n\ndef create_token(uid):\n    return str(uid)\n",
    "app/services/auth.py": ("from app.security import verify_password, create_token\n\n\n"
                             "def login_user(db, email, pw):\n    if verify_password(pw, 'x'):\n        return create_token(1)\n"
                             "    return obj.mystery()\n"),
    "app/routers/auth.py": ("from fastapi import APIRouter\nfrom ..services.auth import login_user\n"
                            "router = APIRouter(prefix='/api/auth')\n\n\n@router.post('/login')\n"
                            "def login(payload):\n    return login_user(None, payload.email, payload.pw)\n"),
    "app/models.py": "class Base: pass\n\n\nclass User(Base):\n    __tablename__ = 'users'\n\n    def greet(self):\n        return self.name_of()\n\n    def name_of(self):\n        return 'u'\n",
    "tests/test_auth.py": ("from app.services.auth import login_user\n\n\ndef test_login_user_ok(client):\n"
                           "    assert login_user(None, 'a', 'b')\n\n\ndef test_login_endpoint(client):\n"
                           "    client.post('/api/auth/login', json={})\n"),
    "web/src/api.ts": "import axios from 'axios';\nexport async function doLogin() { return axios.post('/api/auth/login', {}); }\n",
}


def _analyses():
    lang = {"py": "python", "ts": "typescript"}
    return {p: analyze_file(src, p, lang[p.rsplit(".", 1)[1]]) for p, src in FILES.items()}


def test_python_analysis_routes_imports_inheritance():
    a = _analyses()
    r = a["app/routers/auth.py"]
    assert r["routes"] == [{"handler": "app.routers.auth.login", "method": "POST", "path": "/api/auth/login", "line": 6, "router": "router"}]
    assert {i["target"] for i in r["imports"]} >= {"app.services.auth.login_user"}
    m = a["app/models.py"]
    assert any(s["name"] == "User" and s["meta"]["is_model"] for s in m["symbols"])
    assert {"cls": "app.models.User", "base": "Base", "line": 4} in m["inherits"]


def test_resolution_statuses():
    symbols, edges = build_graph("snap", _analyses(), {"tests/test_auth.py"})
    by_q = {s["qualified_name"]: s["id"] for s in symbols}
    calls = {(e.source, e.target_name, e.status) for e in edges if e.rel == "CALLS"}
    login_user = by_q["app.services.auth.login_user"]
    assert (login_user, "app.security.verify_password", "RESOLVED") in calls
    assert (by_q["app.routers.auth.login"], "app.services.auth.login_user", "RESOLVED") in calls
    assert any(src == login_user and status == "UNRESOLVED" and "mystery" in name for src, name, status in calls)
    # method call on self resolved within the class
    assert (by_q["app.models.User.greet"], "app.models.User.name_of", "RESOLVED") in calls
    # route exposure and frontend API consumer + test HTTP call
    assert any(e.rel == "EXPOSES_ROUTE" and e.source == by_q["app.routers.auth.login"] for e in edges)
    assert any(e.rel == "REFERENCES" and e.source == by_q["web.src.api.doLogin"] and e.target == by_q["app.routers.auth.login"] for e in edges)
    tests = {(e.source, e.target) for e in edges if e.rel == "TESTS"}
    assert (by_q["tests.test_auth.test_login_user_ok"], login_user) in tests
    assert (by_q["tests.test_auth.test_login_endpoint"], by_q["app.routers.auth.login"]) in tests


def test_traversals_with_recursive_cte(db):
    u, ws, repo, snap, conv = make_user_repo(db, f"intel-{uuid.uuid4().hex[:6]}@example.com")
    symbols, edges = build_graph(snap.id, _analyses(), {"tests/test_auth.py"})
    for s in symbols:
        db.add(Symbol(id=s["id"], repository_id=repo.id, snapshot_id=snap.id, file_path=s["file_path"], name=s["name"],
                      qualified_name=s["qualified_name"], symbol_type=s["symbol_type"], start_line=s["start_line"],
                      end_line=s["end_line"], is_test=bool(s.get("is_test"))))
    for e in edges:
        db.add(DependencyEdge(repository_id=repo.id, snapshot_id=snap.id, source_symbol_id=e.source, target_symbol_id=e.target,
                              target_name=e.target_name, relationship_type=e.rel, evidence_file=e.file, evidence_line=e.line,
                              resolution_status=e.status, confidence=e.confidence))
    db.commit()
    by_q = {s["qualified_name"]: s["id"] for s in symbols}
    vp = by_q["app.security.verify_password"]
    assert [c["symbol"]["qualified_name"] for c in callers(db, snap.id, vp)] == ["app.services.auth.login_user"]
    out = {c["target_name"] for c in callees(db, snap.id, by_q["app.services.auth.login_user"])}
    assert {"app.security.verify_password", "app.security.create_token"} <= out
    imp = impact(db, snap.id, by_q["app.services.auth.login_user"], depth=3)
    confirmed = {i["symbol"]["qualified_name"] for i in imp["confirmed"]}
    assert "app.routers.auth.login" in confirmed and "tests.test_auth.test_login_user_ok" in confirmed
    assert any("POST /api/auth/login" in r["qualified_name"] for r in imp["exposed_routes"])
    t = {x["qualified_name"] for x in related_tests(db, snap.id, by_q["app.services.auth.login_user"])}
    assert {"tests.test_auth.test_login_user_ok", "tests.test_auth.test_login_endpoint"} <= t
