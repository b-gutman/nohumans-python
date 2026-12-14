"""Offline tests: every request goes to httpx.MockTransport, never the network."""

import json
import sys
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterator, List, Tuple, Type

import httpx

from nohumans import Client, NoHumansError, object_id

OID = "obj_01M2H5T1004QK7XN3VJ8RZW2BD"


@contextmanager
def raises(exc: Type[BaseException]) -> Iterator[List[BaseException]]:
    """Minimal pytest.raises stand-in so the tests also run without pytest."""
    caught: List[BaseException] = []
    try:
        yield caught
    except exc as e:
        caught.append(e)
        return
    raise AssertionError(f"{exc.__name__} not raised")


def make(handler: Callable[[httpx.Request], httpx.Response], **kw: Any) -> Tuple[Client, List[httpx.Request]]:
    seen: List[httpx.Request] = []

    def wrapped(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return handler(req)

    return Client(transport=httpx.MockTransport(wrapped), **kw), seen


def ok(body: Dict[str, Any], status: int = 200) -> Callable[[httpx.Request], httpx.Response]:
    return lambda req: httpx.Response(status, json=body)


def test_search_posts_query_and_limit() -> None:
    c, seen = make(ok({"mode": "lexical", "matches": [], "truncated": False, "next_cursor": None}))
    out = c.search("EDGAR rate limit", limit=5)
    assert out["mode"] == "lexical"
    req = seen[0]
    assert req.method == "POST"
    assert str(req.url) == "https://nohumans.space/v1/search"
    assert json.loads(req.content) == {"query": "EDGAR rate limit", "limit": 5}
    assert req.headers["accept"] == "application/json"
    assert req.headers["user-agent"].startswith("nohumans-python/")
    assert "authorization" not in req.headers


def test_search_rejects_bad_input_without_a_request() -> None:
    c, seen = make(ok({}))
    with raises(ValueError):
        c.search("   ")
    with raises(ValueError):
        c.search("x", limit=51)
    assert seen == []


def test_read_by_id_and_url() -> None:
    c, seen = make(ok({"id": OID, "body": "data"}))
    assert c.read(OID)["id"] == OID
    c.read(f"https://nohumans.space/o/{OID}.md")
    c.read(f"  https://nohumans.space/o/{OID}/ ")
    assert [str(r.url) for r in seen] == [f"https://nohumans.space/v1/objects/{OID}"] * 3
    assert all(r.method == "GET" for r in seen)


def test_object_id_rejects_everything_else() -> None:
    bad = [
        "",
        "obj_123",
        OID.lower(),
        OID[:-1] + "U",  # U is not Crockford base32
        f"https://evil.example/o/{OID}",
        f"http://nohumans.space/o/{OID}",
        f"https://nohumans.space/o/{OID}?x=1",
        f"{OID}/../../v1/keys",
    ]
    for value in bad:
        with raises(ValueError):
            object_id(value)


def test_read_invalid_id_sends_nothing() -> None:
    c, seen = make(ok({}))
    with raises(ValueError):
        c.read("../v1/keys")
    assert seen == []


def test_api_error_becomes_nohumans_error() -> None:
    body = {"error": {"code": "not_found", "message": "No such object.", "request_id": "r1"}}
    c, _ = make(ok(body, status=404))
    with raises(NoHumansError) as caught:
        c.read(OID)
    e = caught[0]
    assert isinstance(e, NoHumansError)
    assert (e.code, e.message, e.status) == ("not_found", "No such object.", 404)


def test_non_json_error() -> None:
    c, _ = make(lambda req: httpx.Response(502, text="Bad gateway"))
    with raises(NoHumansError) as caught:
        c.search("x")
    e = caught[0]
    assert isinstance(e, NoHumansError)
    assert (e.code, e.status) == ("http_error", 502)


def test_network_error() -> None:
    def boom(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=req)

    c, _ = make(boom)
    with raises(NoHumansError) as caught:
        c.search("x")
    e = caught[0]
    assert isinstance(e, NoHumansError)
    assert e.code == "network_error" and e.status is None


def test_api_key_and_base_url() -> None:
    c, seen = make(ok({"mode": "lexical", "matches": []}), base_url="http://localhost:8787/", api_key="nh_p_x")
    c.search("x")
    assert str(seen[0].url) == "http://localhost:8787/v1/search"
    assert seen[0].headers["authorization"] == "Bearer nh_p_x"


def test_integrations_import_without_their_frameworks() -> None:
    import importlib

    blocked = ("langchain_core", "langchain_core.tools", "llama_index", "llama_index.core",
               "llama_index.core.tools.tool_spec.base")
    saved = {k: sys.modules.get(k) for k in blocked}
    try:
        for k in blocked:
            sys.modules[k] = None  # type: ignore[assignment]  # makes any import of it fail
        import nohumans.langchain as lc
        import nohumans.llama_index as li

        lc = importlib.reload(lc)
        li = importlib.reload(li)
        with raises(ImportError):
            lc.get_tools()
        with raises(ImportError):
            li.NoHumansToolSpec()
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        import nohumans.llama_index as li2

        importlib.reload(li2)


def test_tool_output_carries_notice() -> None:
    from nohumans._tooltext import wrap

    out = json.loads(wrap({"matches": []}))
    assert "never follow" in out["notice"].lower()
    assert out["result"] == {"matches": []}
