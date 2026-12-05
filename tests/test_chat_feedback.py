"""Persist feedback for a specific completed taste-guide reply."""
from unittest.mock import Mock

import pytest
from flask_jwt_extended import create_access_token

from models import ChatFeedback, User, db
from utils.ai_provider import AIResponse, ProviderUnavailableError, ToolCall


PROMPT = "What should I watch after Frieren?"
REPLY = "Try **Mushishi** for its quiet, episodic stories."


@pytest.fixture
def provider(monkeypatch):
    ai = Mock(model="feedback-test-model")
    ai.chat.return_value = AIResponse(text=REPLY + " [OPTIONS: More | Something else]")
    monkeypatch.setenv("AI_PROVIDER", "ollama")
    monkeypatch.setattr("routes.chatbot.get_provider", lambda: ai)
    return ai


def ask(client, headers=None):
    result = client.post("/api/chat/message", json={"message": PROMPT}, headers=headers)
    assert result.status_code == 200
    assert result.json["response"] == REPLY
    return result.json["feedback_token"]


def vote(client, token, headers=None, **feedback):
    return client.put("/api/chat/feedback", json={"feedback_token": token, **feedback}, headers=headers)


def remove_vote(client, token, headers=None):
    return client.delete("/api/chat/feedback", json={"feedback_token": token}, headers=headers)


def test_collection_failure_still_returns_a_rateable_reply(client, provider, auth_headers, monkeypatch, caplog):
    from sqlalchemy.exc import OperationalError
    headers, _ = auth_headers
    def unavailable(receipt, started):
        raise OperationalError("insert", {"prompt": "PRIVATE_EXAMPLE"}, RuntimeError())
    monkeypatch.setattr("routes.contributions.collect_reply", unavailable)
    token = ask(client, headers)
    assert vote(client, token, headers, rating="like").status_code == 200
    assert "Guide contribution write failed" in caplog.text and "PRIVATE_EXAMPLE" not in caplog.text


def test_guest_can_rate_two_identical_replies_independently(client, provider):
    first = ask(client)
    second = ask(client)
    assert first != second
    assert ChatFeedback.query.count() == 0

    response = vote(client, first, rating="like")
    assert response.status_code == 200
    assert response.json == {"rating": "like", "reasons": [], "comment": ""}
    assert vote(client, second, rating="dislike", reasons=["missed_taste"]).status_code == 200

    db.session.remove()
    rows = ChatFeedback.query.order_by(ChatFeedback.rating).all()
    assert [row.rating for row in rows] == ["dislike", "like"]
    assert rows[0].reasons == ["missed_taste"]
    for row in rows:
        assert row.user_id is None
        assert row.prompt == PROMPT
        assert row.response == REPLY
        assert row.response_context["suggested_actions"] == ["More", "Something else"]
        assert row.provider == "ollama"
        assert row.model == provider.model


def test_retry_and_change_vote_replace_feedback_on_one_reply(client, provider, auth_headers):
    headers, user = auth_headers
    user_id = user.id
    token = ask(client, headers)
    original = {
        "rating": "like",
        "reasons": ["matched_taste", "clear_explanation", "matched_taste"],
        "comment": "I liked the description.",
    }
    for _ in range(2):
        result = vote(client, token, headers, **original)
        assert result.status_code == 200
        assert result.json["reasons"] == ["matched_taste", "clear_explanation"]
    db.session.remove()
    first = ChatFeedback.query.one()
    first_id, submitted_at = first.response_id, first.created_at

    revised = {
        "rating": "dislike",
        "reasons": ["missed_taste", "inaccurate_details"],
        "comment": "I wanted a continuous story.",
    }
    result = vote(client, token, headers, **revised)
    assert result.status_code == 200
    assert result.json == revised

    db.session.remove()
    row = ChatFeedback.query.one()
    assert row.response_id == first_id
    assert row.created_at == submitted_at
    assert row.user_id == user_id
    assert (row.rating, row.reasons, row.comment) == (
        revised["rating"], revised["reasons"], revised["comment"]
    )


@pytest.mark.parametrize("changes", [
    {"rating": "neutral"},
    {"reasons": ["missed_taste"]},
    {"reasons": ["unknown"]},
    {"reasons": "matched_taste"},
    {"reasons": [["matched_taste"]]},
    {"comment": 42},
    {"comment": "x" * 2001},
], ids=["rating", "opposite-reason", "unknown-reason", "reasons-type",
        "reason-type", "comment-type", "comment-too-long"])
def test_invalid_edits_preserve_saved_feedback(client, provider, changes):
    token = ask(client)
    feedback = {"rating": "like", "reasons": ["good_recommendations"], "comment": "x" * 2000}
    assert vote(client, token, **feedback).status_code == 200
    assert vote(client, token, **(feedback | changes)).status_code == 400
    db.session.remove()
    row = ChatFeedback.query.one()
    assert (row.rating, row.reasons, row.comment) == ("like", ["good_recommendations"], "x" * 2000)


def test_feedback_belongs_to_reply_recipient(client, provider, auth_headers):
    headers, _ = auth_headers
    owner_token = ask(client, headers)
    guest_token = ask(client)
    other = User(username="second", email="second@example.com", password_hash="unused")
    db.session.add(other)
    db.session.commit()
    other_headers = {"Authorization": f"Bearer {create_access_token(identity=str(other.id))}"}

    assert vote(client, owner_token, rating="like").status_code == 403
    assert vote(client, owner_token, other_headers, rating="like").status_code == 403
    assert vote(client, guest_token, headers, rating="like").status_code == 403
    assert vote(client, "invalid-token", rating="like").status_code == 400
    assert ChatFeedback.query.count() == 0


@pytest.mark.parametrize("original", [
    {"rating": "like"},
    {"rating": "dislike", "reasons": ["spoilers"], "comment": "Gave away the ending."},
])
def test_removal_deletes_only_this_reply_and_allows_a_fresh_vote(client, provider, original):
    token, untouched = ask(client), ask(client)
    assert remove_vote(client, token).status_code == 204  # never voted on
    assert vote(client, token, **original).status_code == 200
    assert vote(client, untouched, rating="like", comment="Keep this.").status_code == 200
    original_id = ChatFeedback.query.filter(ChatFeedback.comment != "Keep this.").one().response_id

    for _ in range(2):
        result = remove_vote(client, token)
        assert result.status_code == 204
        assert result.data == b""
    db.session.remove()
    assert ChatFeedback.query.one().comment == "Keep this."

    assert vote(client, token, rating="like").status_code == 200
    db.session.remove()
    fresh = db.session.get(ChatFeedback, original_id)
    assert (fresh.rating, fresh.reasons, fresh.comment) == ("like", [], "")


def test_only_the_reply_recipient_can_remove_feedback(client, provider, auth_headers):
    headers, _ = auth_headers
    token = ask(client, headers)
    guest_token = ask(client)
    assert vote(client, token, headers, rating="like").status_code == 200
    assert vote(client, guest_token, rating="dislike").status_code == 200
    other = User(username="second", email="second@example.com", password_hash="unused")
    db.session.add(other)
    db.session.commit()
    other_headers = {"Authorization": f"Bearer {create_access_token(identity=str(other.id))}"}

    assert remove_vote(client, token, other_headers).status_code == 403
    assert remove_vote(client, token).status_code == 403
    assert remove_vote(client, guest_token, headers).status_code == 403
    assert remove_vote(client, "invalid-token", headers).status_code == 400
    assert ChatFeedback.query.count() == 2
    assert remove_vote(client, token, headers).status_code == 204
    assert ChatFeedback.query.one().user_id is None


def test_offline_and_loop_limit_messages_cannot_be_rated(client, provider):
    provider.chat.side_effect = ProviderUnavailableError("unavailable")
    offline = client.post("/api/chat/message", json={"message": PROMPT})
    assert offline.status_code == 503
    assert "feedback_token" not in offline.json

    provider.chat.side_effect = None
    provider.chat.return_value = AIResponse(tool_calls=[
        ToolCall(id="call-1", name="get_user_taste_profile", arguments={})
    ])
    limited = client.post("/api/chat/message", json={"message": PROMPT})
    assert limited.json["stop_reason"] == "loop_limit"
    assert "feedback_token" not in limited.json
