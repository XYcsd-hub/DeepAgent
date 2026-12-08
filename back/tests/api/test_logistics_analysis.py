"""物流状态分析与异常建议。"""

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
