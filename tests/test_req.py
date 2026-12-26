import json
from email.message import Message

import pytest

from tiny_server.req import (
    Req,
    RequestData,
    RequestType,
    ResponseEmptyException,
)


class FakeResponse:
    def __init__(self, content):
        self.content = content
        self.headers = Message()
        self.headers["Content-Type"] = "application/json; charset=utf-8"

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return self.content


class FakeOpener:
    def __init__(self, response):
        self.response = response
        self.request = None

    def open(self, request, timeout):
        self.request = request
        return self.response


def make_client(content=b"{}"):
    client = Req()
    opener = FakeOpener(FakeResponse(content))
    client._Req__opener = opener
    return client, opener


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_sends_form_body_with_non_get_methods(method):
    client, opener = make_client()

    assert client.requests(
        method,
        dict,
        "https://example.test/items",
        data=RequestData(
            {"name": "café", "tag": ["a", "b"]},
            RequestType.FORM,
        ),
    ) == {}

    assert opener.request.get_method() == method
    assert opener.request.data == b"name=caf%C3%A9&tag=a&tag=b"
    assert opener.request.get_header("Content-type") == (
        "application/x-www-form-urlencoded; charset=utf-8"
    )


def test_encodes_json_body_and_preserves_custom_content_type():
    client, opener = make_client()
    payload = {"saludo": "hola"}

    client.requests(
        "POST",
        dict,
        "https://example.test/items",
        headers={"content-type": "application/vnd.example+json"},
        data=RequestData(payload, RequestType.JSON),
    )

    assert opener.request.data == json.dumps(
        payload, ensure_ascii=False
    ).encode("utf-8")
    assert opener.request.get_header("Content-type") == (
        "application/vnd.example+json"
    )


def test_adds_query_params_to_existing_url_query():
    client, opener = make_client()
    url = Req.set_query(
        "https://example.test/items?existing=1",
        {"tag": ["a", "b"], "space": "a b"},
    )

    client.requests(
        "GET",
        dict,
        url,
    )

    assert opener.request.full_url == (
        "https://example.test/items?existing=1&tag=a&tag=b&space=a+b"
    )
    assert opener.request.data is None


def test_sends_raw_body():
    client, opener = make_client()

    client.requests(
        "PUT",
        dict,
        "https://example.test/items",
        data=RequestData(b"raw payload"),
    )

    assert opener.request.data == b"raw payload"


def test_empty_response_can_be_requested_as_none():
    client, _ = make_client(b"")

    assert client.requests(
        "DELETE",
        type(None),
        "https://example.test/items/1",
    ) is None


def test_empty_response_still_raises_for_other_response_types():
    client, _ = make_client(b"")

    with pytest.raises(ResponseEmptyException):
        client.requests("GET", dict, "https://example.test/items")


def test_json_request_data_serializes_none_as_json_null():
    request_data = RequestData(None, RequestType.JSON)

    assert request_data.body == b"null"
    assert request_data.content_type == "application/json; charset=utf-8"


def test_unknown_type_rejects_structured_data():
    request_data = RequestData({"name": "Ana"})

    with pytest.raises(TypeError, match="explicit JSON or FORM"):
        _ = request_data.body


def test_form_type_accepts_pre_encoded_text():
    request_data = RequestData("name=Ana", RequestType.FORM)

    assert request_data.body == b"name=Ana"
    assert request_data.content_type == (
        "application/x-www-form-urlencoded; charset=utf-8"
    )


def test_uses_proxy_when_configured():
    from urllib.request import ProxyHandler

    client = Req(proxy="http://proxy.test:8080")
    proxy_handlers = [
        handler for handler in client._Req__opener.handlers
        if isinstance(handler, ProxyHandler)
    ]

    assert len(proxy_handlers) == 1
    assert proxy_handlers[0].proxies == {
        "http": "http://proxy.test:8080",
        "https": "http://proxy.test:8080",
    }


def test_does_not_use_proxy_when_proxy_is_none():
    from urllib.request import ProxyHandler

    client = Req()

    assert not any(
        isinstance(handler, ProxyHandler)
        for handler in client._Req__opener.handlers
    )
