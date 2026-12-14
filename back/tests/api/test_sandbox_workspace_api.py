"""沙箱工作区文件接口测试。"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient


def _session() -> str:
    return f"pytest-{uuid.uuid4().hex[:8]}"


def test_upload_list_download_delete_flow(
    client: TestClient, auth_headers: dict
) -> None:
    session_id = _session()
    base = f"/api/v1/sandbox/workspaces/{session_id}"

    upload = client.post(
        f"{base}/files",
        headers=auth_headers,
        params={"path": "input/data.csv"},
        files={"file": ("data.csv", b"name,age\nalice,30\n", "text/csv")},
    )
    assert upload.status_code == 200, upload.text
    assert upload.json()["data"]["size"] == 18

    info = client.get(base, headers=auth_headers)
    assert info.status_code == 200, info.text
    assert info.json()["data"]["file_count"] == 1

    listing = client.get(
        f"{base}/files",
        headers=auth_headers,
        params={"path": "input", "recursive": "true"},
    )
    assert listing.status_code == 200, listing.text
    paths = {item["path"] for item in listing.json()["data"]["items"]}
    assert "input/data.csv" in paths

    download = client.get(
        f"{base}/files/download",
        headers=auth_headers,
        params={"path": "input/data.csv"},
    )
    assert download.status_code == 200, download.text
    assert download.content == b"name,age\nalice,30\n"

    deleted = client.delete(
        f"{base}/files",
        headers=auth_headers,
        params={"path": "input/data.csv"},
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"]["deleted"] is True

    info2 = client.get(base, headers=auth_headers)
    assert info2.json()["data"]["file_count"] == 0


def test_upload_defaults_to_input_filename(
    client: TestClient, auth_headers: dict
) -> None:
    session_id = _session()
    base = f"/api/v1/sandbox/workspaces/{session_id}"

    upload = client.post(
        f"{base}/files",
        headers=auth_headers,
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert upload.status_code == 200, upload.text
    assert upload.json()["data"]["path"] == "input/notes.txt"


def test_upload_rejects_path_traversal(
    client: TestClient, auth_headers: dict
) -> None:
    session_id = _session()
    base = f"/api/v1/sandbox/workspaces/{session_id}"

    upload = client.post(
        f"{base}/files",
        headers=auth_headers,
        params={"path": "../../evil.txt"},
        files={"file": ("evil.txt", b"x", "text/plain")},
    )
    assert upload.status_code == 400, upload.text


def test_download_missing_file_returns_404(
    client: TestClient, auth_headers: dict
) -> None:
    session_id = _session()
    base = f"/api/v1/sandbox/workspaces/{session_id}"

    response = client.get(
        f"{base}/files/download",
        headers=auth_headers,
        params={"path": "nope.txt"},
    )
    assert response.status_code == 404, response.text


def test_invalid_session_id_returns_400(
    client: TestClient, auth_headers: dict
) -> None:
    response = client.get(
        "/api/v1/sandbox/workspaces/bad.session", headers=auth_headers
    )
    assert response.status_code == 400, response.text


def test_workspace_requires_staff(
    client: TestClient, customer_headers: dict
) -> None:
    response = client.get(
        "/api/v1/sandbox/workspaces/s1", headers=customer_headers
    )
    assert response.status_code == 403, response.text


def test_delete_workspace(client: TestClient, auth_headers: dict) -> None:
    session_id = _session()
    base = f"/api/v1/sandbox/workspaces/{session_id}"

    upload = client.post(
        f"{base}/files",
        headers=auth_headers,
        files={"file": ("a.txt", b"x", "text/plain")},
    )
    assert upload.status_code == 200, upload.text

    deleted = client.delete(base, headers=auth_headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"]["deleted"] is True

    info = client.get(base, headers=auth_headers)
    assert info.json()["data"]["exists"] is False
