"""知识库接口测试（knowledge_documents / knowledge_chunks）。

核心流程：
1. 文本入库与删除（test_ingest_list_search_delete）
验证知识文档生命周期
POST /knowledge/documents/text 入库唯一标题文档，断言 success、db_persisted、document_id 与 chunk_count；再查询文档列表与统计、执行搜索，最后 DELETE 文档并断言统计数量减一。

2. 更新重建索引（test_update_document_rebuilds_index）
验证版本与检索更新
入库旧内容文档后 PUT /knowledge/documents/{id} 更新标题、内容与分类，断言 version=2 且 chunk_count≥1，列表与搜索命中新内容，并验证空更新 422 与不存在文档 404。

3. 上传安全校验（test_upload_rejects_invalid_extension / test_upload_sanitizes_path_traversal_filename / test_upload_rejects_oversize_file）
验证文件上传防护
上传 .exe 断言 422，上传带 ../../ 路径的文件断言 200 且返回 path 不含 ..，上传超过 20MB 文件断言 422。

4. 客户读写权限（test_customer_can_read_but_not_write）
验证知识库 RBAC
注册 customer 账号，GET 文档列表与 POST 搜索均 200，而 POST 入库、DELETE 与 PUT 更新均 403。"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient


def test_ingest_list_search_delete(client: TestClient, auth_headers: dict) -> None:
    suffix = uuid.uuid4().hex[:8]
    title = f"测试知识-{suffix}"
    content = (
        f"退款政策测试文档 {suffix}：签收后 7 天内支持无理由退货；"
        "退款审核通过后 1-3 个工作日原路退回。"
    )

    ingested = client.post(
        "/api/v1/knowledge/documents/text",
        headers=auth_headers,
        json={
            "title": title,
            "text": content,
            "metadata": {"category": "退款", "type": "policy"},
        },
    )
    assert ingested.status_code == 200, ingested.text
    data = ingested.json()["data"]
    assert data["success"] is True
    assert data["db_persisted"] is True
    assert data["document_id"]
    assert data["result"]["chunk_count"] >= 1

    listing = client.get("/api/v1/knowledge/documents", headers=auth_headers)
    assert listing.status_code == 200
    items = listing.json()["data"]["items"]
    target = next(item for item in items if item["title"] == title)
    assert int(target["chunk_count"]) >= 1
    assert target["category"] == "退款"

    stats = client.get("/api/v1/knowledge/stats", headers=auth_headers)
    assert stats.status_code == 200
    stats_data = stats.json()["data"]
    assert stats_data["document_count"] >= 1
    assert stats_data["chunk_count"] >= 1
    assert stats_data["source"] == "postgres"

    search = client.post(
        "/api/v1/knowledge/search",
        headers=auth_headers,
        json={"query": f"退款到账 {suffix}", "top_k": 5},
    )
    assert search.status_code == 200
    assert isinstance(search.json()["data"]["items"], list)
    assert search.json()["data"]["items"]

    deleted = client.delete(
        f"/api/v1/knowledge/documents/{target['id']}", headers=auth_headers
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"]["db_deleted"] is True

    after = client.get("/api/v1/knowledge/stats", headers=auth_headers)
    assert after.json()["data"]["document_count"] == stats_data["document_count"] - 1


def test_update_document_rebuilds_index(
    client: TestClient, auth_headers: dict
) -> None:
    suffix = uuid.uuid4().hex[:8]
    ingested = client.post(
        "/api/v1/knowledge/documents/text",
        headers=auth_headers,
        json={
            "title": f"待更新知识-{suffix}",
            "text": f"旧内容 {suffix}：退款将在 7 天内处理。",
            "metadata": {"category": "退款", "type": "policy"},
        },
    )
    assert ingested.status_code == 200, ingested.text
    doc_id = ingested.json()["data"]["document_id"]

    new_title = f"已更新知识-{suffix}"
    new_content = f"新内容 {suffix}：物流延迟超过 72 小时可申请补偿。"
    updated = client.put(
        f"/api/v1/knowledge/documents/{doc_id}",
        headers=auth_headers,
        json={"title": new_title, "content": new_content, "category": "物流"},
    )
    assert updated.status_code == 200, updated.text
    data = updated.json()["data"]
    assert data["success"] is True
    assert data["document_id"] == doc_id
    document = data["document"]
    assert document["title"] == new_title
    assert document["content"] == new_content
    assert document["category"] == "物流"
    assert document["version"] == 2
    assert int(document["chunk_count"]) >= 1

    listing = client.get("/api/v1/knowledge/documents", headers=auth_headers)
    target = next(
        item for item in listing.json()["data"]["items"] if item["id"] == str(doc_id)
    )
    assert target["title"] == new_title
    assert target["category"] == "物流"
    assert target["version"] == 2

    search = client.post(
        "/api/v1/knowledge/search",
        headers=auth_headers,
        json={"query": f"{suffix} 物流延迟补偿", "top_k": 5},
    )
    assert search.status_code == 200
    assert search.json()["data"]["items"]

    empty = client.put(
        f"/api/v1/knowledge/documents/{doc_id}", headers=auth_headers, json={}
    )
    assert empty.status_code == 422

    missing = client.put(
        "/api/v1/knowledge/documents/999999999",
        headers=auth_headers,
        json={"title": "不存在"},
    )
    assert missing.status_code == 404


def test_upload_rejects_invalid_extension(
    client: TestClient, auth_headers: dict
) -> None:
    response = client.post(
        "/api/v1/knowledge/documents/upload",
        headers=auth_headers,
        files={"file": ("evil.exe", b"MZ-test", "application/octet-stream")},
    )
    assert response.status_code == 422, response.text


def test_upload_sanitizes_path_traversal_filename(
    client: TestClient, auth_headers: dict
) -> None:
    suffix = uuid.uuid4().hex[:8]
    response = client.post(
        "/api/v1/knowledge/documents/upload",
        headers=auth_headers,
        files={
            "file": (
                f"../../evil_{suffix}.txt",
                f"路径穿越测试 {suffix}".encode("utf-8"),
                "text/plain",
            )
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["success"] is True
    assert ".." not in data["path"]
    assert f"evil_{suffix}.txt" in data["path"]
    if data.get("document_id"):
        client.delete(
            f"/api/v1/knowledge/documents/{data['document_id']}",
            headers=auth_headers,
        )


def test_upload_rejects_oversize_file(
    client: TestClient, auth_headers: dict
) -> None:
    response = client.post(
        "/api/v1/knowledge/documents/upload",
        headers=auth_headers,
        files={
            "file": (
                "too-large.txt",
                b"x" * (20 * 1024 * 1024 + 1),
                "text/plain",
            )
        },
    )
    assert response.status_code == 422, response.text


def test_customer_can_read_but_not_write(
    client: TestClient, auth_headers: dict
) -> None:
    suffix = uuid.uuid4().hex[:8]
    register = client.post(
        "/api/v1/auth/register",
        json={
            "username": f"kb_{suffix}",
            "email": f"kb_{suffix}@example.com",
            "password": "customer123",
        },
    )
    token = register.json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    listing = client.get("/api/v1/knowledge/documents", headers=headers)
    assert listing.status_code == 200
    search = client.post(
        "/api/v1/knowledge/search",
        headers=headers,
        json={"query": "退款", "top_k": 3},
    )
    assert search.status_code == 200

    ingest = client.post(
        "/api/v1/knowledge/documents/text",
        headers=headers,
        json={"title": "越权", "text": "越权写入"},
    )
    assert ingest.status_code == 403
    delete = client.delete("/api/v1/knowledge/documents/1", headers=headers)
    assert delete.status_code == 403
    update = client.put(
        "/api/v1/knowledge/documents/1",
        headers=headers,
        json={"title": "越权更新"},
    )
    assert update.status_code == 403
