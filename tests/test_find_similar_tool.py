"""Tests for the similarity tool and the recommendations delivered through chat."""
import json
from itertools import chain, repeat
from unittest.mock import Mock

import pytest

from utils.ai_provider import AIResponse, ToolCall


@pytest.fixture(autouse=True)
def _fresh_tag_index():
    from utils import similarity

    similarity._TAG_INDEX = None
    similarity._TAG_IDF = None
    similarity._TAG_INDEX_AT = 0.0
    yield


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    monkeypatch.setattr("utils.similarity.franchise_anilist_ids", lambda *a, **k: set())


def _mk(app, title, tags, genres, **kw):
    from models import db, Anime, Genre, Tag, AnimeTag

    with app.app_context():
        a = Anime(
            title=title,
            source=kw.get("source", "Light Novel"),
            episodes=kw.get("episodes", 25),
            year=kw.get("year", 2016),
            api_score=kw.get("api_score", 8.0),
        )
        db.session.add(a)
        db.session.flush()
        for gname in genres:
            g = Genre.query.filter_by(name=gname).first()
            if not g:
                g = Genre(name=gname)
                db.session.add(g)
                db.session.flush()
            a.official_genres.append(g)
        for name, rank in tags.items():
            t = Tag.query.filter_by(name=name).first()
            if not t:
                t = Tag(name=name)
                db.session.add(t)
                db.session.flush()
            db.session.add(AnimeTag(anime_id=a.id, tag_id=t.id, rank=rank))
        db.session.commit()
        return a.id


def _catalog(app):
    seed = _mk(app, "Re:Gamma", {"Isekai": 90, "Time Loop": 85}, ["Fantasy"])
    twin = _mk(app, "Twin Gamma", {"Isekai": 80, "Time Loop": 70}, ["Fantasy"])
    _mk(app, "Far Gamma", {"Mecha": 90}, ["Sci-Fi"], source="Original")
    return seed, twin


def test_find_similar_resolves_fuzzy_and_ranks(app):
    from routes.chatbot_tools import execute_tool

    _catalog(app)
    with app.app_context():
        out = json.loads(execute_tool("find_similar_anime", {"title": "re:gamma"}))
        assert out["seed"]["title"] == "Re:Gamma"
        assert out["results"][0]["title"] == "Twin Gamma"
        assert {"id", "title", "match_score", "shared_tags"} <= set(out["results"][0])


def test_find_similar_excludes_ids(app):
    from routes.chatbot_tools import execute_tool

    _, twin = _catalog(app)
    with app.app_context():
        out = json.loads(
            execute_tool(
                "find_similar_anime", {"title": "Re:Gamma", "exclude_ids": [twin]}
            )
        )
        assert all(r["id"] != twin for r in out["results"])


def test_find_similar_unknown_title_errors(app, monkeypatch):
    from routes.chatbot_tools import execute_tool
    from utils.anilist import AniListClient

    monkeypatch.setattr(
        AniListClient, "search_anime", lambda self, q, **kw: {"anime": []}
    )
    _catalog(app)
    with app.app_context():
        out = json.loads(
            execute_tool("find_similar_anime", {"title": "Zzz Nonexistent Xyz"})
        )
        assert "error" in out


def test_find_similar_mood_tags_boost(app):
    from routes.chatbot_tools import execute_tool

    _mk(app, "Re:Delta", {"Isekai": 90}, ["Fantasy"])
    _mk(app, "Dark Delta", {"Isekai": 60, "Tragedy": 80}, ["Fantasy"])
    _mk(app, "Light Delta", {"Isekai": 75, "Comedy": 80}, ["Fantasy"])
    with app.app_context():
        base = json.loads(execute_tool("find_similar_anime", {"title": "Re:Delta"}))
        assert base["results"][0]["title"] == "Light Delta"  # higher tag overlap
        moody = json.loads(
            execute_tool(
                "find_similar_anime",
                {"title": "Re:Delta", "mood_tags": ["Tragedy"]},
            )
        )
        assert moody["results"][0]["title"] == "Dark Delta"  # boost wins


def test_find_similar_tool_registered():
    from utils.ai_tools import ALL_TOOLS, TOOL_NAMES

    assert "find_similar_anime" in TOOL_NAMES
    schema = next(t for t in ALL_TOOLS if t.name == "find_similar_anime")
    assert "title" in schema.parameters["properties"]
    assert schema.parameters["required"] == ["title"]


@pytest.fixture
def time_travel_catalog(app, monkeypatch):
    monkeypatch.setattr("utils.anilist.AniListClient.search_anime", lambda *a, **kw: {"anime": []})
    seed = _mk(app, "Steins;Gate", {"Time Manipulation": 95}, ["Sci-Fi"])
    pick = _mk(app, "Erased", {"Time Manipulation": 90}, ["Sci-Fi"])
    return seed, pick


def test_similarity_tool_resolves_punctuation_variant_without_anilist(time_travel_catalog):
    from routes.chatbot_tools import execute_tool

    seed, pick = time_travel_catalog
    result = json.loads(execute_tool("find_similar_anime", {"title": "Steins Gate"}))
    assert result["seed"] == {"id": seed, "title": "Steins;Gate"}
    assert [item["id"] for item in result["results"]] == [pick]


@pytest.mark.parametrize(("prompt", "tool_title", "model_advice"), [
    (
        "I want something like Steins Gate",
        None,
        "You should watch **Steins;Gate** next.",
    ),
    (
        "What should I watch if I liked Steins;Gate?",
        "Steins;Gate",
        "Try **Steins;Gate** for its time travel. Another pick is **Erased**.",
    ),
], ids=["model-skipped-similarity-tool", "model-recommended-seed-after-tool"])
def test_similarity_chat_delivers_other_anime(
    client, time_travel_catalog, monkeypatch, prompt, tool_title, model_advice
):
    seed, pick = time_travel_catalog
    provider = Mock(model="similarity-test")
    tool_calls = []
    if tool_title:
        tool_calls.append(AIResponse(tool_calls=[
            ToolCall(id="sim-1", name="find_similar_anime", arguments={"title": tool_title})
        ]))
    provider.chat.side_effect = chain(tool_calls, repeat(AIResponse(text=model_advice)))
    monkeypatch.setattr("routes.chatbot.get_provider", lambda: provider)

    result = client.post("/api/chat/message", json={"message": prompt})
    assert result.status_code == 200
    reply = result.get_json()
    assert reply["seed_anime"]["id"] == seed
    assert [card["id"] for card in reply["suggested_anime"]] == [pick]
    assert model_advice.split(".")[0] not in reply["response"]
    assert "Erased" in reply["response"]


def test_reference_uses_longest_catalog_alias_and_survives_a_refinement(time_travel_catalog):
    from models import Anime, db
    from routes.chat_similarity import comparison_reference

    seed, _ = time_travel_catalog
    db.session.get(Anime, seed).title_japanese = "シュタインズ・ゲート"
    sequel = Anime(title="Steins;Gate 0")
    db.session.add(sequel)
    db.session.commit()
    assert comparison_reference("Anything like Steins Gate 0 but shorter?", []).id == sequel.id
    history = [{"role": "user", "content": "Shows like シュタインズゲート?"}]
    assert comparison_reference("More like that", history).id == seed
    assert comparison_reference("Is Erased similar to Steins Gate?", []) is None
    assert comparison_reference("Tell me about Steins;Gate", []) is None


@pytest.mark.parametrize("provider_failure", ["offline", "loop_limit"])
def test_comparison_with_followup_question_has_rateable_catalog_fallback(
    client, time_travel_catalog, monkeypatch, provider_failure
):
    from routes.chat_feedback import _serializer
    from utils.ai_provider import ProviderUnavailableError

    seed, pick = time_travel_catalog
    provider = Mock(model="similarity-test")
    if provider_failure == "offline":
        provider.chat.side_effect = ProviderUnavailableError("model unavailable")
    else:
        provider.chat.return_value = AIResponse(tool_calls=[
            ToolCall(id="another-tool", name="get_user_taste_profile", arguments={})
        ])
    monkeypatch.setattr("routes.chatbot.get_provider", lambda: provider)

    result = client.post("/api/chat/message", json={
        "message": "I want something like Steins Gate. What anime should I watch next?"
    })
    assert result.status_code == 200
    reply = result.get_json()
    assert reply["stop_reason"] == "catalog_fallback"
    assert reply["seed_anime"]["id"] == seed
    assert [card["id"] for card in reply["suggested_anime"]] == [pick]
    assert "Bingery catalog" in reply["response"]
    receipt = _serializer().loads(reply["feedback_token"])
    assert receipt["provider"] == "catalog"
    assert receipt["model"] is None


def test_empty_similarity_results_never_turn_the_reference_into_a_pick(client, time_travel_catalog, monkeypatch):
    seed, _ = time_travel_catalog
    monkeypatch.setattr("routes.chatbot.execute_tool", lambda *args: json.dumps({
        "seed": {"id": seed, "title": "Steins;Gate"}, "results": [],
    }))
    provider = Mock(model="similarity-test")
    provider.chat.return_value = AIResponse(text="You should definitely watch Steins Gate.")
    monkeypatch.setattr("routes.chatbot.get_provider", lambda: provider)
    reply = client.post("/api/chat/message", json={"message": "Something like Steins Gate?"}).get_json()
    assert reply["seed_anime"]["id"] == seed
    assert reply["suggested_anime"] == []
    assert "steins" not in reply["response"].lower()
    assert reply["response"].endswith("?")


def test_a_direct_question_can_still_discuss_the_reference_after_a_lookup(client, time_travel_catalog, monkeypatch):
    provider = Mock(model="similarity-test")
    answer = "Steins;Gate follows friends experimenting with messages sent into the past."
    provider.chat.side_effect = [
        AIResponse(tool_calls=[ToolCall(id="lookup", name="find_similar_anime", arguments={"title": "Steins Gate"})]),
        AIResponse(text=answer),
    ]
    monkeypatch.setattr("routes.chatbot.get_provider", lambda: provider)
    reply = client.post("/api/chat/message", json={"message": "Tell me more about Steins Gate"}).get_json()
    assert reply["response"] == answer
    assert reply["suggested_anime"] == []
