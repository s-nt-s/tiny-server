import json as json_module
from urllib.error import HTTPError
from typing import Any, Optional, TypeVar, MutableMapping
from json.decoder import JSONDecodeError
from http.cookiejar import CookieJar
from urllib.request import HTTPCookieProcessor, ProxyHandler, build_opener
from urllib.request import Request
from collections.abc import Mapping
from urllib.parse import urlencode, urlsplit, urlunsplit
from enum import Enum
from functools import cached_property


T = TypeVar("T")


class RequestException(Exception):
    pass


class ResponseEmptyException(RequestException):
    def __init__(self, url: str):
        super().__init__(f"{url} = empty")


class ResponseBadTypeException(RequestException):
    def __init__(self, url: str, obj):
        super().__init__(
            f"{url} = {'None' if obj is None else type(obj)}"
        )


def decode(content: bytes, encoding: str):
    if not content:
        return None
    text = content.decode(encoding or "utf-8")
    text = text.strip()
    if len(text) == 0:
        return None
    return text


class RequestType(Enum):
    JSON = "application/json; charset=utf-8"
    FORM = "application/x-www-form-urlencoded; charset=utf-8"
    UNKNOWN = None


class RequestData:
    def __init__(
        self,
        data: Any,
        typ: RequestType = RequestType.UNKNOWN,
    ):
        if not isinstance(typ, RequestType):
            raise TypeError("'typ' must be a RequestType")
        self.__data = data
        self.__type = typ

    @cached_property
    def content_type(self) -> Optional[str]:
        if isinstance(self.__type.value, str):
            return self.__type.value

    @cached_property
    def body(self) -> Optional[bytes]:
        if isinstance(self.__data, bytes):
            return self.__data

        if self.__type == RequestType.JSON:
            return json_module.dumps(
                self.__data,
                ensure_ascii=False,
            ).encode("utf-8")

        if self.__data is None:
            return None
        if isinstance(self.__data, str):
            return self.__data.encode("utf-8")

        if self.__type == RequestType.FORM:
            if isinstance(self.__data, Mapping) or isinstance(
                self.__data, (list, tuple)
            ):
                return urlencode(self.__data, doseq=True).encode("utf-8")

            raise TypeError(
                "FORM data must be a mapping, sequence, string, or bytes"
            )

        raise TypeError(
            "Structured data requires an explicit JSON or FORM RequestType"
        )


class Req:
    def __init__(
        self,
        headers: Optional[MutableMapping[str, str]] = None,
        proxy: Optional[str] = None
    ):
        handlers = [HTTPCookieProcessor(CookieJar())]
        if proxy is not None:
            handlers.append(ProxyHandler({
                "http": proxy,
                "https": proxy,
            }))
        self.__opener = build_opener(*handlers)
        self.__default_headers = headers or {}

    @staticmethod
    def set_query(url: str, params):
        parts = urlsplit(url)
        query = urlencode(params, doseq=True)
        url = urlunsplit((
            parts.scheme,
            parts.netloc,
            parts.path,
            "&".join(filter(None, (parts.query, query))),
            parts.fragment,
        ))
        return url

    def get(
        self,
        tp: type[T],
        url: str,
        headers: Optional[MutableMapping[str, str]] = None,
        timeout: float = 20,
        raise_if_http_error: bool = True,
    ) -> T:
        return self.requests(
            "GET",
            tp=tp,
            url=url,
            headers=headers,
            timeout=timeout,
            raise_if_http_error=raise_if_http_error,
            data=None
        )

    def post(
        self,
        tp: type[T],
        url: str,
        headers: Optional[MutableMapping[str, str]] = None,
        timeout: float = 20,
        raise_if_http_error: bool = True,
        data=None
    ) -> T:
        return self.requests(
            "POST",
            tp=tp,
            url=url,
            headers=headers,
            timeout=timeout,
            raise_if_http_error=raise_if_http_error,
            data=RequestData(
                data=data,
                typ=RequestType.FORM
            )
        )

    def json(
        self,
        tp: type[T],
        url: str,
        headers: Optional[MutableMapping[str, str]] = None,
        timeout: float = 20,
        raise_if_http_error: bool = True,
        data=None
    ) -> T:
        return self.requests(
            "POST",
            tp=tp,
            url=url,
            headers=headers,
            timeout=timeout,
            raise_if_http_error=raise_if_http_error,
            data=RequestData(
                data=data,
                typ=RequestType.JSON
            )
        )

    def requests(
        self,
        method: str,
        tp: type[T],
        url: str,
        headers: Optional[MutableMapping[str, str]] = None,
        timeout: float = 20,
        raise_if_http_error: bool = True,
        data: Optional[RequestData] = None,
    ) -> T:
        """Send an HTTP request with query, form, JSON, or raw body data."""
        headers = dict(headers or self.__default_headers)

        if data is not None and data.content_type and not any(
            name.lower() == "content-type" for name in headers
        ):
            headers["Content-Type"] = data.content_type

        request = Request(
            url,
            data=data.body if data is not None else None,
            headers=headers,
            method=method,
        )
        content = self.__get_content(
            request,
            timeout,
            raise_if_http_error=raise_if_http_error
        )
        if content is None:
            if tp is type(None):
                return None
            raise ResponseEmptyException(request.full_url)
        if tp == str:
            return content
        try:
            obj = json_module.loads(content)
        except JSONDecodeError as e:
            e.msg = f"{e.msg} {request.full_url}"
            raise
        if obj is None or not isinstance(obj, tp):
            raise ResponseBadTypeException(request.full_url, obj)
        return obj

    def __get_content(
        self,
        request: Request,
        timeout: float = 20,
        raise_if_http_error: bool = True
    ):
        try:
            with self.__opener.open(request, timeout=timeout) as r:
                return decode(
                    r.read(),
                    r.headers.get_content_charset()
                )
        except HTTPError as e:
            text = decode(
                e.read(),
                e.headers.get_content_charset()
            )
            if not raise_if_http_error:
                return text
            e.msg = f"{e.msg} {request.full_url} {text}"
            raise
