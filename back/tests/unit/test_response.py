"""统一响应与分页单元测试。

核心流程：
1. 成功响应（test_ok）
验证统一成功结构
调用 ok({"x": 1}) 断言返回 code=0、message=success 与 data。

2. 失败响应（test_fail）
验证错误码与附加数据
调用 fail 并传入 ErrorCode.VALIDATION 与 data，断言 code=42200 且 data 原样返回。

3. 分页结果（test_page_result / test_page_result_empty）
验证分页计算
构造 10 条数据、total=25、page=2、page_size=10 断言 items、total 与 pages=3，空数据集时 pages=0。
"""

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
