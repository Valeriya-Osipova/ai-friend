import json
import sqlite3
from unittest.mock import Mock

import httpx
import openai
import pytest
from fastapi.testclient import TestClient

from main import create_app
from test_chat import URL, payload


def analysis(**changes):
    return dict(emotions=[dict(type="neutral",target="unknown",intensity="low",evidence="")],
                facts=[],preferences=[],intent="chat",recall=[]) | changes


def response_json(result):
    return httpx.Response(200,json={
        "id":"resp_1","object":"response","model":"test-model","status":"completed",
        "output":[{"type":"message","role":"assistant","status":"completed",
                   "content":[{"type":"output_text","text":json.dumps(result),"annotations":[]}]}],
        "usage":{"input_tokens":8,"output_tokens":4,"total_tokens":12}})


def analyzing(request):
    return json.loads(request.content)["text"]["format"]["name"]=="Analysis"


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setenv("CHAT_MODE", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "fake-only")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    monkeypatch.setenv("OPENAI_TIMEOUT", "7")
    monkeypatch.setenv("OPENAI_MAX_OUTPUT_TOKENS", "123")
    handler = Mock(side_effect=httpx.ConnectError("fake-only"))
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request",
                        lambda self, request: transport.handle_request(request))
    return handler


def state(client):
    return client.get("/api/provider").json()["state"]


def test_no_key(tmp_path, offline, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    with TestClient(create_app(tmp_path/"chat")) as client:
        assert state(client) == "configuration_error"
        assert client.get("/api/health").json()["mode"] == "openai"
        assert client.post(URL, json=payload()).status_code == 502
        assert client.get(URL).json()[0]["status"] == "failed"
        assert client.get("/api/usage").json() == []
    offline.assert_not_called()


def test_offline_restart(tmp_path, offline, monkeypatch):
    path = tmp_path/"chat"
    monkeypatch.setenv("CHAT_MODE", "demo")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    with TestClient(create_app(path)) as client:
        assert state(client) == "demo"
        pair = client.post(URL, json=payload()).json()
        assert client.get("/api/usage").json() == []
    monkeypatch.setenv("OPENAI_API_KEY", "fake-only")
    monkeypatch.setenv("CHAT_MODE", "openai")
    with TestClient(create_app(path)) as client:
        assert client.get(URL).json() == pair
        assert state(client) == "unchecked"
        offline.assert_not_called()
        assert client.post(URL, json=payload()).status_code == 502
        assert state(client) == "connection_error"
        assert "fake-only" not in client.get(URL).text
        stats = client.get("/api/usage").json()[0]
        assert stats["total_tokens"] is None and stats["status"] == "network"
        assert offline.call_count == 1


@pytest.mark.parametrize("code,reason,status", [
    (429, "insufficient_quota", "quota"), (429, "rate_limit_exceeded", "rate_limit"),
    (401, "invalid_api_key", "auth"), (404, "model_not_found", "unavailable")])
def test_errors(tmp_path, offline, code, reason, status, caplog):
    offline.side_effect = None
    offline.return_value = httpx.Response(code, json={"error":{"code":reason,"message":"fake-only"}})
    with TestClient(create_app(tmp_path/"chat")) as client:
        response = client.post(URL, json=payload())
        assert response.status_code == 502
        assert "fake-only" not in response.text and "fake-only" not in caplog.text
        assert status == client.get("/api/usage").json()[0]["status"]
        for url in (URL, "/api/provider", "/api/usage"):
            assert "fake-only" not in client.get(url).text


def test_demo_without_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("CHAT_MODE", "demo")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    with TestClient(create_app(tmp_path/"chat")) as client:
        for key in ("sofia", "mark"):
            url = f"/api/characters/{key}/messages"
            for question, expected in [("Все должны вставать в шесть утра", "шесть"),
                                       ("Что я ел вчера?", "знаю" if key == "mark" else "понятия")]:
                assert expected in client.post(url, json=payload(question)).json()[1]["text"]
            fact = payload("Мою собаку зовут Луна")
            assert client.post(url, json=fact).status_code == 200
            assert client.get(url).json()[-2]["text"] == fact["text"]
        assert client.get("/api/usage").json() == []


@pytest.mark.parametrize("parts", [["Да"], ["да", "вроде"], ["ну", "не знаю", "а ты?"]])
def test_sdk_context_usage(tmp_path, offline, parts):
    path = tmp_path/"chat"
    offline.side_effect = lambda request: response_json(analysis() if analyzing(request)
                                                        else dict(messages=parts,news_id=None))
    with TestClient(create_app(path)) as client:
        data = payload("уникальная строка")
        for item in (payload("раньше"), data, data):
            result = client.post(URL, json=item)
            assert result.status_code == 200
            assert result.json()[1]["parts"] == parts
        assert offline.call_count == 4 and state(client) == "connected"
        first = json.loads(offline.call_args_list[0].args[0].content)
        assert first["max_output_tokens"]==900 and first["store"] is False
        assert first["text"]["format"]["schema"]["required"]==["emotions","facts","preferences","intent","recall"]
        req = offline.call_args.args[0]
        body = json.loads(req.content)
        assert req.extensions["timeout"]["read"] == 7
        assert body["max_output_tokens"] == 123 and body["store"] is False
        assert body["text"]["format"]["type"] == "json_schema"
        schema = body["text"]["format"]["schema"]
        assert schema["required"] == ["messages","news_id"]
        assert schema["properties"]["messages"]["maxItems"] == 3
        assert data["text"] not in body["instructions"] and "София" in body["instructions"]
        assert [x["content"] for x in body["input"]] == ["раньше", "\n".join(parts), data["text"]]
        stats, = client.get("/api/usage").json()
        assert stats["requests"] == 4 and stats["model"] == "test-model"
        assert [stats[x+"_tokens"] for x in ("input","output","total")] == [32,16,48]
        assert stats["avg_duration_ms"] >= 0
    with sqlite3.connect(path) as conn:
        assert conn.execute("select message_id from ai_requests order by id").fetchall() == [(1,), (1,), (3,), (3,)]


def test_echo_one_generation_per_turn(tmp_path, offline):
    line = "у меня сегодня просто сонный вид"
    def respond(request):
        if analyzing(request):
            return response_json(analysis())
        result = {"news_id":None,"messages": [line] if offline.call_count == 2 else [line, "поздно лёг"]}
        return httpx.Response(200, json={
            "id":"resp_1","object":"response","model":"test-model","status":"completed",
            "output":[{"type":"message","role":"assistant","status":"completed",
                       "content":[{"type":"output_text","text":json.dumps(result),"annotations":[]}]}]})
    offline.side_effect = respond
    with TestClient(create_app(tmp_path/"echo.db")) as client:
        path = "/api/characters/mark/messages"
        client.post(path,json=payload("Устал?")).raise_for_status()
        second = payload("ахах")
        for _ in range(2):
            pair = client.post(path,json=second).json()
            assert pair[1]["parts"] == ["поздно лёг"]
        history = json.loads(offline.call_args.args[0].content)["input"]
        assert history[-2] == {"role":"assistant","content":line}
        explanation = client.get(f"{path}/{pair[1]['id']}/explanation").json()
        assert "Характер" in explanation["sections"]
        assert "instructions" not in str(explanation) and "fake-only" not in str(explanation)
        assert offline.call_count == 4


@pytest.mark.parametrize("key", ["mark","sofia"])
def test_criticism_after_praise(tmp_path,offline,key):
    path = "/api/characters/" + key
    with TestClient(create_app(tmp_path/"test.db")) as client:
        for text,kind,intensity,expected in [
            ("Мне нравятся твои фотографии","compliment","low",{"embarrassed"}),
            ("Если честно, мне кажется, у тебя нет таланта к фотографии",
             "constructive_criticism","medium",{"neutral","sad"}),
        ]:
            result = analysis(emotions=[dict(target="character",type=kind, intensity=intensity, evidence=text)])
            offline.side_effect = [response_json(result),response_json(dict(messages=["Понимаю"],news_id=None))]
            response = client.post(path+"/messages?emotions=true",json=payload(text))
            response.raise_for_status()
            assert response.json()["emotions"]["immediate_reaction"] in expected
            event = client.get(path+"/emotion-events").json()[0]
            assert event["event_type"] == kind and event["intensity"] == intensity
            assert event["immediate_reaction"] in expected
        assert offline.call_count == 4
