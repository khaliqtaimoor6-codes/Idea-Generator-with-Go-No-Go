"""Tests for M4 Scouts: no real internet, all via httpx.MockTransport."""
from __future__ import annotations

import json

import httpx
from fastapi.testclient import TestClient

from src.config import Settings
from src.main import create_app


def settings() -> Settings:
    return Settings(
        stub_mode=False, service_name="scouts", version="0.2.0",
        tools_url="http://tools:8000", request_timeout=5.0,
    )


class FakeM5:
    """Simulates M5 /fetch; returns bodies for each source URL."""

    def __init__(self) -> None:
        self.urls: list[str] = []
        self.hn_ids = [101, 102]
        self.gh_pages: list[int] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        url = req.url.path
        if url == "/fetch":
            body = json.loads(req.content)["url"]
            self.urls.append(body)
            return httpx.Response(200, json={"body": self._body(body)})
        return httpx.Response(404)

    def _body(self, url: str) -> str:
        if url.endswith("topstories.json"):
            return json.dumps(self.hn_ids)
        if "/item/" in url:
            iid = url.rsplit("/", 1)[-1].split(".")[0]
            return json.dumps({"title": f"HN idea {iid}", "text": f"pain with {iid}",
                               "url": f"https://example.org/{iid}", "by": "alice"})
        if "api.github.com/search/repositories" in url:
            page = int(url.split("page=")[-1].split("&")[0]) if "page=" in url else 1
            self.gh_pages.append(page)
            return json.dumps({"items": [{"full_name": f"user/tool-{page}",
                                          "description": f"a startup tool page {page}",
                                          "html_url": f"https://github.com/user/tool-{page}",
                                          "owner": {"login": "bob"}}]})
        if "hn.algolia.com" in url:
            return json.dumps({"hits": [{"title": "Show HN: a self-hosted time tracker", "story_text": None,
                                         "url": "https://example.org/tt", "objectID": "9"}, {"title": None}]})
        if "api.stackexchange.com" in url:
            return json.dumps({"items": [
                {"title": "StackExchange idea", "body": "need a study partner",
                 "link": "https://stackoverflow.com/questions/1/x"},
            ], "has_more": False})
        return ""


def client(net: FakeM5) -> TestClient:
    return TestClient(create_app(settings=settings(), transport=httpx.MockTransport(net)))


def test_health_ready():
    c = client(FakeM5())
    assert c.get("/health").json() == {"status": "ok"}
    assert c.get("/ready").json()["status"] == "ready"


def test_hn_output_shape_no_username():
    net = FakeM5()
    res = client(net).post("/scout", json={"sources": ["hackernews"]}).json()
    items = res["results"][0]["items"]
    assert len(items) == 2
    for it in items:
        assert set(it) == {"name", "summary", "url", "source"}
        assert it["source"] == "hackernews"
        assert "by" not in it and "title" not in it


def test_github_paging():
    net = FakeM5()
    res = client(net).post("/scout", json={"sources": ["github"], "pages": 3}).json()
    items = res["results"][0]["items"]
    assert len(items) == 3  # one per page
    assert net.gh_pages == [1, 2, 3]


def test_stackexchange_output_no_username():
    net = FakeM5()
    res = client(net).post("/scout", json={"sources": ["stackexchange"]}).json()
    items = res["results"][0]["items"]
    assert len(items) == 1
    assert items[0]["source"] == "stackexchange"
    assert "author" not in items[0] and "by" not in items[0]


def test_per_source_failure_isolation():
    class Partial(FakeM5):
        def _body(self, url: str) -> str:
            if "github" in url:
                raise RuntimeError("upstream down")
            return super()._body(url)

    net = Partial()
    res = client(net).post("/scout", json={"sources": ["hackernews", "github"]}).json()
    by = {r["source"]: r for r in res["results"]}
    assert by["github"]["error"] is not None
    assert by["hackernews"]["error"] is None


def test_stackexchange_uses_softwarerecs_not_startup_tag():
    """Taimoor: the stackoverflow 'startup' tag means app start-up errors."""
    net = FakeM5()
    fetched = []
    orig = net.__call__

    def capture(req):
        if req.url.path == "/fetch":
            fetched.append(json.loads(req.content)["url"])
        return orig(req)

    import httpx as hx
    c = TestClient(create_app(settings=settings(), transport=hx.MockTransport(capture)))
    c.post("/scout", json={"sources": ["stackexchange"]})
    url = next(u for u in fetched if "api.stackexchange.com" in u)
    assert "site=softwarerecs" in url
    assert "tagged=startup" not in url


def test_query_uses_each_sources_search_api():
    """An on-demand scout about one idea searches each site instead of reading its generic feed."""
    net = FakeM5()
    res = client(net).post("/scout", json={"query": "self-hosted time tracker", "per_page": 20}).json()
    urls = " ".join(net.urls)
    assert "hn.algolia.com/api/v1/search" in urls and "optionalWords=self-hosted+time+tracker" in urls
    assert "topstories" not in urls  # the HN feed is not read for a query
    assert "search/repositories?q=self-hosted+OR+time+OR+tracker" in urls and "startup+tool" not in urls
    assert "/search/advanced" in urls and "q=self-hosted+time&" in urls
    hn = next(r for r in res["results"] if r["source"] == "hackernews")
    assert [i["name"] for i in hn["items"]] == ["Show HN: a self-hosted time tracker"]  # untitled hit dropped
