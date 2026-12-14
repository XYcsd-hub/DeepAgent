"""沙箱配置单元测试。"""

from __future__ import annotations

import pytest

from app.harness.sandbox.sandbox_config import SandboxConfig, SandboxConfigError


def test_default_config_is_enabled_with_local_image() -> None:
    config = SandboxConfig()
    assert config.enabled is True
    assert config.image == "python:3.12.16-bookworm"
    assert config.timeout_seconds == 10
    assert config.max_timeout_seconds == 30
    assert config.max_concurrency == 2
    assert config.network_enabled is False


def test_from_settings_reads_sandbox_fields() -> None:
    class _Stub:
        sandbox_enabled = False
        sandbox_image = "python:3.11-slim"
        sandbox_timeout_seconds = 7
        sandbox_max_timeout_seconds = 20
        sandbox_memory_mb = 128
        sandbox_cpus = 1.0
        sandbox_pids_limit = 32
        sandbox_max_code_bytes = 1024
        sandbox_max_output_bytes = 2048
        sandbox_max_concurrency = 1
        sandbox_network_enabled = True

    config = SandboxConfig.from_settings(_Stub())
    assert config.enabled is False
    assert config.image == "python:3.11-slim"
    assert config.timeout_seconds == 7
    assert config.max_timeout_seconds == 20
    assert config.memory_mb == 128
    assert config.cpus == 1.0
    assert config.pids_limit == 32
    assert config.max_code_bytes == 1024
    assert config.max_output_bytes == 2048
    assert config.max_concurrency == 1
    assert config.network_enabled is True


def test_from_settings_falls_back_on_invalid_values() -> None:
    class _Stub:
        sandbox_enabled = True
        sandbox_image = "  "
        sandbox_timeout_seconds = 0
        sandbox_max_timeout_seconds = -1
        sandbox_memory_mb = 0
        sandbox_cpus = 0
        sandbox_pids_limit = 0
        sandbox_max_code_bytes = 0
        sandbox_max_output_bytes = 0
        sandbox_max_concurrency = 0
        sandbox_network_enabled = False

    config = SandboxConfig.from_settings(_Stub())
    assert config.image == SandboxConfig().image
    assert config.timeout_seconds == SandboxConfig().timeout_seconds
    assert config.max_timeout_seconds == SandboxConfig().max_timeout_seconds
    assert config.memory_mb == SandboxConfig().memory_mb
    assert config.max_concurrency == SandboxConfig().max_concurrency


def test_resolve_timeout_defaults_and_clamps() -> None:
    config = SandboxConfig(timeout_seconds=10, max_timeout_seconds=30)
    assert config.resolve_timeout(None) == 10
    assert config.resolve_timeout(5) == 5
    assert config.resolve_timeout(99) == 30


@pytest.mark.parametrize("value", [0, -1, 1.5, "5", True])
def test_resolve_timeout_rejects_invalid_values(value: object) -> None:
    config = SandboxConfig(timeout_seconds=10, max_timeout_seconds=30)
    with pytest.raises(SandboxConfigError):
        config.resolve_timeout(value)  # type: ignore[arg-type]


def test_workspace_defaults() -> None:
    config = SandboxConfig()
    assert config.workspace_enabled is True
    assert config.workspace_image == "harness-sandbox:p1"
    assert config.workspace_dir == "data/sandboxes"
    assert config.workspace_ttl_days == 7
    assert config.workspace_max_bytes == 104857600
    assert config.workspace_max_file_bytes == 20971520
    assert config.workspace_max_files == 1000


def test_workspace_root_resolves_absolute_dir(tmp_path) -> None:
    config = SandboxConfig(workspace_dir=str(tmp_path / "ws"))
    assert config.workspace_root == (tmp_path / "ws")


def test_workspace_ttl_seconds() -> None:
    config = SandboxConfig(workspace_ttl_days=2)
    assert config.workspace_ttl_seconds == 2 * 24 * 3600


def test_from_settings_reads_workspace_fields() -> None:
    class _Stub:
        sandbox_workspace_enabled = False
        sandbox_workspace_image = "custom-sandbox:latest"
        sandbox_workspace_dir = "data/custom"
        sandbox_workspace_ttl_days = 3
        sandbox_workspace_max_bytes = 1000
        sandbox_workspace_max_file_bytes = 100
        sandbox_workspace_max_files = 10

    config = SandboxConfig.from_settings(_Stub())
    assert config.workspace_enabled is False
    assert config.workspace_image == "custom-sandbox:latest"
    assert config.workspace_dir == "data/custom"
    assert config.workspace_ttl_days == 3
    assert config.workspace_max_bytes == 1000
    assert config.workspace_max_file_bytes == 100
    assert config.workspace_max_files == 10
