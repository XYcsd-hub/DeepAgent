"""统一响应与分页单元测试。"""

from __future__ import annotations

from app.core.error_codes import ErrorCode
from app.core.response import fail, ok, page_result


def test_ok() -> None:
    payload = ok({"x": 1})
    assert payload == {"code": 0, "message": "success", "data": {"x": 1}}


def test_fail() -> None:
    payload = fail("bad", code=ErrorCode.VALIDATION, data=[{"field": "x"}])
    assert payload["code"] == 42200
    assert payload["data"] == [{"field": "x"}]


def test_page_result() -> None:
    page = page_result(list(range(10)), total=25, page=2, page_size=10)
    assert page.items == list(range(10))
    assert page.total == 25
    assert page.pages == 3


def test_page_result_empty() -> None:
    page = page_result([], total=0, page=1, page_size=10)
    assert page.pages == 0
