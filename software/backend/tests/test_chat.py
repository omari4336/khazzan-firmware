import json
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.chat import knowledge
from app.chat.mock import route
from app.chat.providers import AnthropicProvider, validate_args
from app.chat.tools import TOOL_SPECS, Toolbox, ToolError
from app.models import ChatMessage
from app.services.ingest import ingest_readings


def login(client, email="demo@example.com"):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": "secret123"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def with_readings(db, d, dist=710.0, hours=6):
    now = datetime.now(timezone.utc)
    items = [{"ts": now - timedelta(hours=hours) + timedelta(minutes=5 * i), "distance_mm": dist, "rssi": -60,
              "battery_mv": 3950} for i in range(hours * 12)]
    ingest_readings(db, d, items)


def sse_events(text: str) -> list[dict]:
    return [json.loads(line[5:]) for line in text.split("\n\n") if line.startswith("data:")]


# ----------------------------------------------------------------------------- knowledge base

def test_chunking_and_search(db):
    n = knowledge.index_knowledge(db)
    assert n >= 12
    # the offline hashing embedder used in tests is crude: the right guide must be in the top 3
    top3 = lambda q: [r["source"] for r in knowledge.search(db, q, 3)]  # noqa: E731
    assert "tank-cleaning.md" in top3("كيف أنظف الخزان وأعقمه بالكلور")
    assert "float-valve.md" in top3("العوامة ما بتسكر والخزان بفيض")


@pytest.mark.skipif(not os.environ.get("RUN_FASTEMBED_TESTS"), reason="downloads the multilingual model")
def test_multilingual_search_with_fastembed(db, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "embedding_provider", "fastembed")
    knowledge.get_embedder.cache_clear()
    try:
        cases = {"كيف أنظف الخزان وأعقمه؟": "tank-cleaning.md", "العوامة ما بتسكر والخزان بفيض": "float-valve.md",
                 "How can I check my house for a leak?": "leak-detection.md",
                 "شو يعني تنبيه البطارية الضعيفة": "alerts-explained.md",
                 "نصائح لتوفير المي خلال الأسبوع": "saving-water.md",
                 "How does the forecast work?": "how-forecast-works.md"}
        for q, src in cases.items():
            assert knowledge.search(db, q, 1)[0]["source"] == src, q
    finally:
        knowledge.get_embedder.cache_clear()


# ----------------------------------------------------------------------------- tools: only the user's data

def test_tools_are_scoped_to_the_user(db, factory):
    u1, _, g1, d1, _ = factory.setup(email="one@example.com", uid="D1")
    u2, _, g2, d2, _ = factory.setup(email="two@example.com", uid="D2")
    with_readings(db, d1, dist=710)     # 50 %
    with_readings(db, d2, dist=1300)    # ~5 %
    t1 = Toolbox(db, u1.id)
    lvl = t1.run("get_current_level", {})
    assert [t["tank_group_id"] for t in lvl["tanks"]] == [g1.id] and lvl["tanks"][0]["fill_pct"] == 50
    assert [d["device_uid"] for d in t1.run("get_device_status", {})["devices"]] == ["D1"]
    with pytest.raises(ToolError):
        t1.run("get_current_level", {"tank_group_id": g2.id})        # someone else's tank
    for spec in TOOL_SPECS:                                           # no tool takes a user id
        assert "user_id" not in spec["parameters"]["properties"]


def test_tool_argument_validation():
    spec = {s["name"]: s for s in TOOL_SPECS}
    assert validate_args(spec["get_usage_summary"], {"period": "week"}) is None
    assert validate_args(spec["get_usage_summary"], {}) == "missing argument period"
    assert "one of" in validate_args(spec["get_usage_summary"], {"period": "year"})
    assert validate_args(spec["get_current_level"], {"tank_group_id": "7"}) == "tank_group_id must be integer"
    assert validate_args(spec["get_current_level"], {"user_id": 1}) == "unknown argument user_id"


def test_mock_router():
    assert route("قديش ضايل مي بالخزان؟") == ["get_current_level"]
    assert route("بتكفينا المي لدور المي الجاي؟")[0] in ("get_supply_schedule", "get_forecast")
    assert route("كيف أنظف الخزان؟") == ["search_knowledge_base"]
    assert route("How much water did we use this week?") == ["get_usage_summary"]
    assert route("مين ربح مباراة امبارح؟") == []


# ----------------------------------------------------------------------------- endpoint (mock provider)

def test_chat_endpoint_streams_and_saves(client, db, factory):
    u, _, g, d, _ = factory.setup(email="demo@example.com")
    with_readings(db, d)
    h = login(client)
    r = client.post("/api/v1/chat", json={"message": "قديش ضايل مي بالخزان؟"}, headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    evs = sse_events(r.text)
    assert evs[0] == {"type": "tool", "name": "get_current_level", "args": {}}
    text = "".join(e["delta"] for e in evs if e["type"] == "text")
    assert "50%" in text and "2000" in text
    assert evs[-1]["type"] == "done" and evs[-1]["provider"] == "mock:keyword-router"
    hist = client.get("/api/v1/chat/history", headers=h).json()
    assert [m["role"] for m in hist] == ["user", "assistant"]
    assert hist[1]["tool_calls"][0]["name"] == "get_current_level"
    saved = db.query(ChatMessage).filter_by(role="assistant").one()
    assert "fill_pct" in saved.tool_calls[0]["result"]                # the tool result is stored too
    assert client.delete("/api/v1/chat/history", headers=h).status_code == 204
    assert client.get("/api/v1/chat/history", headers=h).json() == []


def test_off_topic_is_refused_politely(client, factory):
    factory.setup(email="demo@example.com")
    h = login(client)
    for q, lang in [("مين ربح مباراة الفيصلي امبارح؟", "ar"), ("Write me a poem about cars", "en")]:
        evs = sse_events(client.post("/api/v1/chat", json={"message": q}, headers=h).text)
        text = "".join(e["delta"] for e in evs if e["type"] == "text")
        assert not any(e["type"] == "tool" for e in evs)
        assert ("عذراً" in text) if lang == "ar" else ("Sorry" in text)


def test_chat_requires_login(client):
    assert client.post("/api/v1/chat", json={"message": "hi"}).status_code == 401


# ----------------------------------------------------------------------------- Anthropic tool loop (fake client)

class FakeStream:
    def __init__(self, texts, final):
        self.texts, self.final = texts, final

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        return iter([SimpleNamespace(type="text", text=t) for t in self.texts])

    def get_final_message(self):
        return self.final


def test_anthropic_provider_tool_loop(monkeypatch):
    turns = [
        FakeStream([], SimpleNamespace(stop_reason="tool_use", content=[
            SimpleNamespace(type="tool_use", id="t1", name="get_current_level", input={})])),
        FakeStream(["الخزان ", "50%"], SimpleNamespace(stop_reason="end_turn", content=[
            SimpleNamespace(type="text", text="الخزان 50%")])),
    ]
    calls = []

    def stream(**kw):
        calls.append(kw)
        return turns.pop(0)

    p = AnthropicProvider("claude-opus-5-5", "test-key")
    monkeypatch.setattr(p.client.beta.messages, "stream", stream)
    evs = list(p.run("sys", [], "قديش المي؟", TOOL_SPECS, lambda n, a: {"fill_pct": 50}))
    assert [e["type"] for e in evs] == ["tool", "text", "text"]
    assert calls[0]["model"] == "claude-opus-5-5" and calls[0]["fallbacks"] == "default"
    assert all(t["eager_input_streaming"] for t in calls[0]["tools"])
    second = calls[1]["messages"]
    assert second[-1]["content"][0]["type"] == "tool_result" and second[-1]["content"][0]["tool_use_id"] == "t1"
    assert json.loads(second[-1]["content"][0]["content"]) == {"fill_pct": 50}
