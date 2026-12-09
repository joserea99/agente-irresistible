"""Search and ownership rules for chat history."""
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.routers.chat import _require_session_owner
from app.services import chat_history_service as chs
from app.services.chat_history_service import ChatHistoryService

SESSIONS = [
    {"id": "s1", "title": "Plan de voluntarios..."},
    {"id": "s2", "title": "Sermón de Navidad..."},
    {"id": "s3", "title": None},
]


def _service(monkeypatch, message_hits):
    fake = MagicMock()
    fake.get_user_sessions.return_value = list(SESSIONS)
    query = fake.client.table.return_value.select.return_value.in_.return_value.ilike
    query.return_value.execute.return_value.data = [{"session_id": i} for i in message_hits]
    monkeypatch.setattr(chs, "supabase_service", fake)
    return ChatHistoryService(), query


def test_search_matches_title_or_message(monkeypatch):
    svc, _ = _service(monkeypatch, message_hits=["s3"])
    assert [s["id"] for s in svc.search_user_sessions("u", "NAVIDAD")] == ["s2", "s3"]


def test_empty_query_returns_everything(monkeypatch):
    svc, query = _service(monkeypatch, message_hits=[])
    assert len(svc.search_user_sessions("u", "   ")) == 3
    query.assert_not_called()


def test_like_wildcards_are_escaped(monkeypatch):
    svc, query = _service(monkeypatch, message_hits=[])
    svc.search_user_sessions("u", "100%_ok")
    assert query.call_args.args == ("content", "%100\\%\\_ok%")


@pytest.mark.parametrize("owner,user,allowed", [
    ("u1", {"id": "u1", "role": "member"}, True),
    ("u1", {"id": "u2", "role": "member"}, False),
    ("u1", {"id": "u2", "role": "admin"}, True),
    (None, {"id": "u1", "role": "admin"}, False),
])
def test_require_session_owner(owner, user, allowed):
    svc = MagicMock()
    svc.get_session_owner.return_value = owner
    if allowed:
        _require_session_owner("s", svc, user)
    else:
        with pytest.raises(HTTPException) as e:
            _require_session_owner("s", svc, user)
        assert e.value.status_code == 404
