"""物流状态分析与异常建议。

核心流程：
1. 准备物流夹具（seeded_logistics_stale / seeded_logistics_normal）
提供分析样本
pytest 通过两个物流夹具分别预制停滞与正常物流记录，并注入 client 与 auth_headers。

2. 异常物流分析（test_logistics_analysis_detects_stale）
验证停滞检测
使用 seeded_logistics_stale 夹具，携带认证头 GET /api/v1/logistics/{id}/analysis，断言 analysis.is_abnormal 为 True、abnormal_type 属于 stale/delay/exception 且 suggestions 非空。

3. 正常物流分析（test_logistics_analysis_normal）
验证常规返回结构
使用 seeded_logistics_normal 夹具调用同一分析接口，断言 is_abnormal 为布尔值且 suggestions 为列表。"""

from fastapi.testclient import TestClient


def test_logistics_analysis_detects_stale(
    client: TestClient, auth_headers: dict, seeded_logistics_stale: dict
):
    response = client.get(
        f"/api/v1/logistics/{seeded_logistics_stale['id']}/analysis",
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["analysis"]["is_abnormal"] is True
    assert data["analysis"]["abnormal_type"] in {"stale", "delay", "exception"}
    assert data["suggestions"]


def test_logistics_analysis_normal(
    client: TestClient, auth_headers: dict, seeded_logistics_normal: dict
):
    data = client.get(
        f"/api/v1/logistics/{seeded_logistics_normal['id']}/analysis",
        headers=auth_headers,
    ).json()["data"]
    assert data["analysis"]["is_abnormal"] in {False, True}
    assert isinstance(data["suggestions"], list)
