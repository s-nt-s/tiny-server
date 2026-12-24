import json
import os

from tiny_server import Body, Server, ServerException
from http import HTTPStatus


def request(app, path="/", method="GET", query=""):
    status, headers, body = request_raw(app, path, method, query)
    return status, headers, json.loads(body or b"{}")


def request_raw(app, path="/", method="GET", query=""):
    captured = {}

    def start_response(status, headers):
        captured["status"] = status
        captured["headers"] = dict(headers)

    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": query,
    }
    body = b"".join(app(environ, start_response))
    return captured["status"], captured["headers"], body


def test_route_receives_named_query_parameter():
    server = Server("127.0.0.1:8080")

    @server.route("hello")
    def hello(name="mundo"):
        return {"message": f"Hola, {name}"}

    status, headers, body = request(
        server.create_app(), "/hello", query="name=Ana"
    )

    assert status == "200 OK"
    assert headers["Content-Type"] == "application/json; charset=utf-8"
    assert body == {"message": "Hola, Ana"}


def test_route_not_found():
    server = Server("127.0.0.1:8080")

    status, _, body = request(server.create_app(), "/missing")

    assert status == "404 Not Found"
    assert body == {"msg": "Not Found: /missing"}


def test_server_exception():
    server = Server("127.0.0.1:8080")

    @server.route("/error")
    def error():
        raise ServerException(
            HTTPStatus.BAD_REQUEST,
            "Solicitud inválida",
            code=1001
        )

    status, _, body = request(server.create_app(), "/error")

    assert status == "400 Bad Request"
    assert body == {"code": 1001, "msg": "Solicitud inválida"}


def test_method_not_allowed():
    server = Server("127.0.0.1:8080")

    status, headers, body = request(server.create_app(), "/", method="POST")

    assert status == "405 Method Not Allowed"
    assert headers["Allow"] == "GET, OPTIONS"
    assert body == {"msg": "Method Not Allowed"}


def test_options():
    server = Server("127.0.0.1:8080")

    status, headers, body = request(server.create_app(), "/", method="OPTIONS")

    assert status == "204 No Content"
    assert headers["Access-Control-Allow-Origin"] == "*"
    assert body == {}


def test_duplicate_route():
    server = Server("127.0.0.1:8080")

    @server.route("/same")
    def first():
        return None

    try:
        @server.route("/same")
        def second():
            return None
    except ValueError as exception:
        assert "already registered" in str(exception)
    else:
        raise AssertionError("duplicate route did not raise ValueError")


def test_route_returns_file(tmp_path):
    file_path = tmp_path / "greeting.txt"
    file_path.write_bytes(b"hello file")
    server = Server("127.0.0.1:8080")

    @server.route("/file")
    def file_response():
        return file_path

    status, headers, body = request_raw(server.create_app(), "/file")

    assert status == "200 OK"
    assert headers["Content-Type"] == "text/plain"
    assert headers["Content-Length"] == "10"
    assert headers["Access-Control-Allow-Origin"] == "*"
    assert body == b"hello file"


def test_route_returns_file_with_unknown_mime_type(tmp_path):
    file_path = tmp_path / "payload.unknownextension"
    file_path.write_bytes(b"\x00\x01\xff")
    server = Server("127.0.0.1:8080")

    @server.route("/file")
    def file_response():
        return file_path

    status, headers, body = request_raw(server.create_app(), "/file")

    assert status == "200 OK"
    assert headers["Content-Type"] == "application/octet-stream"
    assert headers["Content-Length"] == "3"
    assert body == b"\x00\x01\xff"


def test_route_returns_not_found_for_missing_file(tmp_path):
    missing_path = tmp_path / "missing.txt"
    server = Server("127.0.0.1:8080")

    @server.route("/file")
    def file_response():
        return missing_path

    status, _, body = request(server.create_app(), "/file")

    assert status == "404 Not Found"
    assert body == {"code": 404, "msg": "Path not found"}


def test_custom_headers_replace_cors_headers():
    server = Server(
        "127.0.0.1:8080",
        headers=(("X-Custom", "enabled"),),
    )

    status, headers, body = request(
        server.create_app(), "/missing"
    )

    assert status == "404 Not Found"
    assert headers["X-Custom"] == "enabled"
    assert "Access-Control-Allow-Origin" not in headers
    assert headers["Content-Type"] == "application/json; charset=utf-8"
    assert body["msg"] == "Not Found: /missing"


def test_duplicate_header_names_are_kept():
    server = Server(
        "127.0.0.1:8080",
        headers=(
            ("Set-Cookie", "session=abc; HttpOnly"),
            ("Set-Cookie", "theme=dark"),
        ),
    )

    captured = {}

    def start_response(status, response_headers):
        captured["status"] = status
        captured["headers"] = response_headers

    environ = {
        "REQUEST_METHOD": "GET",
        "PATH_INFO": "/missing",
        "QUERY_STRING": "",
    }

    b"".join(server.create_app()(environ, start_response))

    assert ("Set-Cookie", "session=abc; HttpOnly") in captured["headers"]
    assert ("Set-Cookie", "theme=dark") in captured["headers"]


def test_route_returns_public_body():
    server = Server("127.0.0.1:8080")

    @server.route("/body")
    def body_response():
        return Body(content=b"raw body", content_type="text/plain")

    status, headers, body = request_raw(
        server.create_app(), "/body"
    )

    assert status == "200 OK"
    assert headers["Content-Type"] == "text/plain"
    assert headers["Content-Length"] == "8"
    assert body == b"raw body"


def test_route_returns_path_last_modified(tmp_path):
    file_path = tmp_path / "greeting.txt"
    file_path.write_bytes(b"hello file")
    os.utime(file_path, (1_700_000_000, 1_700_000_000))
    server = Server("127.0.0.1:8080")

    @server.route("/file")
    def file_response():
        return file_path

    status, headers, body = request_raw(server.create_app(), "/file")

    assert status == "200 OK"
    assert headers["Last-Modified"] == "Tue, 14 Nov 2023 22:13:20 GMT"
    assert body == b"hello file"
