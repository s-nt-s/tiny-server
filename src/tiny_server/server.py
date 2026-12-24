import json
import logging
import mimetypes
from dataclasses import asdict, is_dataclass
from enum import Enum
from http import HTTPStatus
from inspect import Parameter, signature
from pathlib import Path
from typing import Callable, NamedTuple, Optional
from urllib.parse import parse_qs
from wsgiref.types import StartResponse, WSGIEnvironment
from datetime import datetime, timezone
from email.utils import format_datetime


logger = logging.getLogger(__name__)

_JSON_CONTENT_TYPE_ = "application/json; charset=utf-8"
CORS_HEADERS = (
    ("Access-Control-Allow-Origin", "*"),
    ("Access-Control-Allow-Methods", "GET, OPTIONS"),
    ("Access-Control-Allow-Headers", "*"),
)


class ServerException(Exception):
    """An application error that is rendered as a JSON HTTP response."""

    def __init__(
        self,
        http_status: HTTPStatus,
        msg: str,
        code: Optional[int] = None,
    ):
        self.__http_status = http_status
        self.__code = http_status.value if code is None else code
        self.__msg = msg
        super().__init__(f"{self.__code} {msg}")

    @property
    def http_status(self) -> HTTPStatus:
        return self.__http_status

    @property
    def code(self) -> int:
        return self.__code

    @property
    def msg(self) -> str:
        return self.__msg


class _Rq(NamedTuple):
    method: str
    path: str
    query: dict


class Body(NamedTuple):
    content: Optional[bytes] = None
    content_type: Optional[str] = None
    last_modified: Optional[datetime] = None

    def size(self):
        if self.content is None:
            return 0
        return len(self.content)


class RouteFunction:
    def __init__(self, function: Callable[..., object]):
        self.__function = function
        self.__accepts_extra = False
        _keys = []
        for k, v in signature(function).parameters.items():
            if v.kind is Parameter.VAR_KEYWORD:
                self.__accepts_extra = True
            elif v.kind in (
                Parameter.POSITIONAL_OR_KEYWORD,
                Parameter.KEYWORD_ONLY
            ):
                _keys.append(k)
        self.__keys = frozenset(_keys)

    def __call__(self, query: dict):
        kwargs = {
            key: values[0]
            for key, values in query.items()
            if self.__accepts_extra or key in self.__keys
        }
        return self.__function(**kwargs)


class Server:
    """A small WSGI-compatible JSON HTTP server."""

    def __init__(
        self,
        listen: str,
        headers: tuple[tuple[str, str], ...] = CORS_HEADERS,
    ):
        host, port = listen.rsplit(":", 1)
        self.__host = host or "127.0.0.1"
        self.__port = int(port)
        self.__routes: dict[str, RouteFunction] = {}
        self.__headers = headers

    def parse_obj(self, value):
        """Convert common Python objects into JSON-serializable values."""
        if value is None:
            return value

        if isinstance(value, Enum):
            return self.parse_obj(value.value)
        if isinstance(value, bytes):
            return value.decode("utf-8")

        if hasattr(value, "_asdict"):
            return self.parse_obj(value._asdict())
        if is_dataclass(value):
            return self.parse_obj(asdict(value))

        if isinstance(value, dict):
            return {key: self.parse_obj(item) for key, item in value.items()}
        if isinstance(value, set):
            return sorted(map(self.parse_obj, value))
        if isinstance(value, (list, tuple)):
            return [self.parse_obj(item) for item in value]

        return value

    def route(self, path: str):
        """Register a GET endpoint using Flask-style decorator syntax."""
        if not path.startswith("/"):
            path = f"/{path}"

        def decorator(function: Callable[..., object]):
            if path in self.__routes:
                raise ValueError(
                    f"A route is already registered for {path!r}."
                )
            self.__routes[path] = RouteFunction(function)
            return function

        return decorator

    def __response(
        self,
        start_response: StartResponse,
        status: HTTPStatus,
        payload=None,
    ):
        data = self.__read_data(payload)
        headers = list(self.__headers)
        if status == HTTPStatus.METHOD_NOT_ALLOWED:
            headers.append(("Allow", "GET, OPTIONS"))
        headers.append(("Content-Length", str(data.size())))
        if data.content_type:
            headers.append(("Content-Type", data.content_type))
        if data.last_modified is not None:
            headers.append((
                "Last-Modified",
                format_datetime(data.last_modified, usegmt=True),
            ))

        start_response(
            f"{status.value} {status.phrase}",
            headers
        )
        if data.content:
            return [data.content]
        return []

    def __read_data(self, data) -> Optional[Body]:
        if data is None:
            return Body()

        if isinstance(data, Body):
            return data

        if not isinstance(data, Path):
            body = json.dumps(
                self.parse_obj(data),
                ensure_ascii=False
            ).encode("utf-8")
            return Body(
                content=body,
                content_type=_JSON_CONTENT_TYPE_
            )

        if not data.is_file():
            raise ServerException(
                HTTPStatus.NOT_FOUND,
                "Path not found"
            )

        last_modified = datetime.fromtimestamp(
            data.stat().st_mtime,
            tz=timezone.utc,
        )

        if data.suffix.lower() == ".json":
            body = json.dumps(
                json.loads(data.read_text(encoding="utf-8")),
                ensure_ascii=False
            ).encode("utf-8")
            return Body(
                content=body,
                content_type=_JSON_CONTENT_TYPE_,
                last_modified=last_modified,
            )

        body = data.read_bytes()
        content_type, _ = mimetypes.guess_type(data.absolute().name)
        content_type = (
            (content_type or "").strip()
            or "application/octet-stream"
        )
        return Body(
            content=body,
            content_type=content_type,
            last_modified=last_modified,
        )

    def create_app(self):
        """Build and return a WSGI application callable."""

        def application(
            ev: WSGIEnvironment,
            start_response: StartResponse,
        ):
            rq = _Rq(
                method=ev.get("REQUEST_METHOD", ""),
                path=ev.get("PATH_INFO", "/"),
                query=parse_qs(ev.get("QUERY_STRING", "")),
            )
            if rq.method == "OPTIONS":
                return self.__response(
                    start_response,
                    HTTPStatus.NO_CONTENT,
                )
            if rq.method != "GET":
                return self.__response(
                    start_response,
                    HTTPStatus.METHOD_NOT_ALLOWED,
                    {"msg": "Method Not Allowed"},
                )

            function = self.__routes.get(rq.path)
            if function is None:
                return self.__response(
                    start_response,
                    HTTPStatus.NOT_FOUND,
                    {"msg": f"Not Found: {rq.path}"},
                )

            try:
                result = function(rq.query)
                return self.__response(
                    start_response,
                    HTTPStatus.OK,
                    result
                )
            except ServerException as exception:
                return self.__response(
                    start_response,
                    exception.http_status,
                    {"code": exception.code, "msg": exception.msg},
                )
            except Exception as exception:
                logger.exception("Error while processing route %s", rq.path)
                return self.__response(
                    start_response,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"msg": str(exception)},
                )

        return application

    def start(self):
        """Start the server using Waitress."""
        logger.info("Available routes:")
        for path in self.__routes:
            logger.info("GET %s", path)
        try:
            from waitress import serve
        except ImportError as exception:
            raise RuntimeError(
                "Waitress is required to start the server"
            ) from exception
        serve(
            self.create_app(),
            host=self.__host,
            port=self.__port
        )
