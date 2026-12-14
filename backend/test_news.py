from datetime import datetime, timezone
from email.utils import format_datetime
from unittest.mock import Mock
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

import news
from life import Life
from main import create_app
from providers import DemoProvider
from schemas import ChatResult
from test_characters import M, S, POST, client
from test_chat import payload


def fixture(url):
    host = next(f["host"] for f in news.FEEDS.values() if f["url"]==url)
    date = format_datetime(datetime.now(timezone.utc))
    item = """<item><title>Тестовая публикация</title><description><![CDATA[<b>Текст</b>
        <script>bad()</script>]]></description><link>https://%s/example</link>
        <pubDate>%s</pubDate></item>""" % (host,date)
    return ("<rss><channel>"+item*2+item.replace(host,"evil.invalid")+"</channel></rss>").encode()


def test_cards(tmp_path,monkeypatch):
    fetch = Mock(side_effect=fixture)
    monkeypatch.setattr(news,"download",fetch)
    path = tmp_path/"db"
    with TestClient(create_app(path,DemoProvider())) as api:
        def ask(key,text):
            return api.post(key+POST,json=payload(text)).json()[1]["news"]
        article = ask(S,"Что нового у тебя в городе?")
        assert article["summary"]=="Текст" and not article["archive"]
        api.post(S+"/advance",json=dict(hours=168,request_id=str(uuid4())))
        assert ask(S,"Какие последние новости?")==article
        assert ask(S,"А что ты думаешь об этом?")==article
        assert fetch.call_count==1
        assert ask(M,"Что происходит в Петербурге?")["id"]!=article["id"]
        assert api.post(M+POST,json=payload("Обсудим")|dict(news_id=article["id"])).status_code==409
    with TestClient(create_app(path,DemoProvider())) as api:
        assert api.get(S+POST).json()[-1]["news"]==article
        assert fetch.call_count==2


def test_cache_failure(client,monkeypatch):
    monkeypatch.setattr(news,"download",fixture)
    data = client.post(M+POST,json=payload("Расскажи какую-нибудь новость")).json()[1]["news"]
    later = news.time.time()+3700
    monkeypatch.setattr(news.time,"time",lambda: later)
    monkeypatch.setattr(news,"download",Mock(side_effect=httpx.ConnectError("offline")))
    cached = client.post(M+POST,json=payload("Какие новости?")).json()[1]["news"]
    assert cached["id"]==data["id"] and cached["stale"]
    assert client.post(S+POST,json=payload("Новости")).json()[1]["news"]["archive"]


def test_bad_id(client,monkeypatch):
    monkeypatch.setattr(news,"download",fixture)
    mock = Mock(return_value=ChatResult(messages=["Выдумка"],news_id=999))
    monkeypatch.setattr(DemoProvider,"generate",mock)
    result = client.post(S+POST,json=payload("Какие новости?")).json()[1]
    assert not result.get("news") and "Выдумка" not in result["text"]
    assert len(mock.call_args.args[0].news)==1 and mock.call_count==1


def test_share_once(client,monkeypatch):
    from social import RULES
    monkeypatch.setitem(RULES,"absence",0)
    monkeypatch.setitem(RULES,"cooldown",0)
    monkeypatch.setattr(Life,"activity",lambda *_:"гуляю")
    monkeypatch.setattr(news,"download",lambda url:fixture(url).replace(b"</channel>",
        fixture(url).split(b"<channel>")[1].split(b"</channel>")[0].replace(b"/example",b"/other")+b"</channel>"))
    client.post(S+POST,json=payload("Новости"))
    client.put(S+"/initiative",json={"enabled":True})
    assert client.post(S+"/initiative").json()
    client.post(S+POST,json=payload("Спасибо"))
    client.post(S+"/initiative")
    ids = [r["news_id"] for r in client.get(S+POST).json() if r.get("news")]
    assert len(ids)==len(set(ids))==2
