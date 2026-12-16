"""容器执行器单元测试（使用假 Docker 客户端，不依赖真实 Docker）。

核心流程：
1. 构造假 Docker 环境（_runner / FakeContainer）
注入可控容器行为
通过 FakeProvider/FakeClient/FakeContainers 返回预设状态的 FakeContainer，并支持配置错误与资源参数。

2. 正常执行与清理（test_run_returns_stdout_and_removes_container / test_run_applies_security_limits）
验证执行结果与沙箱隔离
运行代码断言 stdout、退出码、未超时、容器已删除与超时参数，并检查禁网、只读、非 root、能力丢弃、内存/CPU/PID 限制与标签。

3. 失败与超时处理（test_run_non_zero_exit_is_failure_but_keeps_output / test_run_timeout_kills_and_removes_container / test_wrapped_timeout_connection_error_is_detected）
验证异常分支
覆盖非零退出保留输出、wait 超时及包装的 ConnectionError 超时，断言 SANDBOX_TIMEOUT 并杀除容器。

4. 输出截断与清理容错（test_run_truncates_output / test_run_removes_container_even_if_remove_fails）
验证输出上限与清理健壮性
配置 max_output_bytes 断言截断标记与长度，模拟 remove 抛错仍断言执行成功。

5. 创建失败与镜像缺失（test_create_failure_raises_sandbox_error / test_image_not_found_maps_to_image_missing）
验证 Docker 异常映射
模拟 run 抛出普通异常与 ImageNotFound，断言抛出 SandboxError 并映射为 SANDBOX_UNAVAILABLE 与 IMAGE_MISSING。

6. 工作区挂载与配额（test_run_with_workspace_mounts_and_sets_workdir / test_run_without_workspace_has_no_volumes / test_run_with_workspace_uses_custom_image / test_run_returns_quota_error_when_workspace_exceeds）
验证工作区参数与配额
断言挂载 volumes 与 working_dir=/workspace、无工作区时无 volumes 且工作目录 /tmp、自定义镜像生效，以及超配额返回 WORKSPACE_QUOTA_EXCEEDED 并清理容器。
"""

from __future__ import annotations

import pytest

from app.harness.sandbox.container_runner import ContainerRunner
from app.harness.sandbox.sandbox_config import SandboxConfig
from app.harness.sandbox.sandbox_errors import SandboxError


class FakeContainer:
    def __init__(
        self,
        status_code: int = 0,
        stdout: bytes = b"",
        stderr: bytes = b"",
        wait_error: Exception | None = None,
        remove_error: Exception | None = None,
    ) -> None:
        self.status_code = status_code
        self._stdout = stdout
        self._stderr = stderr
        self.wait_error = wait_error
        self.remove_error = remove_error
        self.wait_timeout: float | None = None
        self.killed = False
        self.removed = False

    def wait(self, timeout: float | None = None) -> dict:
        self.wait_timeout = timeout
        if self.wait_error is not None:
            raise self.wait_error
        return {"StatusCode": self.status_code}

    def logs(self, stdout: bool = False, stderr: bool = False) -> bytes:
        if stdout and not stderr:
            return self._stdout
        if stderr and not stdout:
            return self._stderr
        return self._stdout + self._stderr

    def kill(self) -> None:
        self.killed = True

    def remove(self, force: bool = False) -> None:
        if self.remove_error is not None:
            raise self.remove_error
        self.removed = True


class FakeContainers:
    def __init__(self, container: FakeContainer | None, run_error: Exception | None = None):
        self.container = container
        self.run_error = run_error
        self.run_args: tuple | None = None
        self.run_kwargs: dict | None = None

    def run(self, image: str, command: list[str] | None = None, **kwargs):
        self.run_args = (image, command)
        self.run_kwargs = kwargs
        if self.run_error is not None:
            raise self.run_error
        return self.container


class FakeClient:
    def __init__(self, containers: FakeContainers) -> None:
        self.containers = containers


class FakeProvider:
    def __init__(self, client: FakeClient) -> None:
        self._client = client

    def client(self) -> FakeClient:
        return self._client


def _runner(container: FakeContainer | None, **config_kwargs) -> tuple[ContainerRunner, FakeContainers]:
    containers = FakeContainers(container, run_error=config_kwargs.pop("run_error", None))
    provider = FakeProvider(FakeClient(containers))
    return ContainerRunner(provider, SandboxConfig(**config_kwargs)), containers


def test_run_returns_stdout_and_removes_container() -> None:
    container = FakeContainer(status_code=0, stdout=b"42\n")
    runner, containers = _runner(container)

    result = runner.run("print(42)", timeout_seconds=5)

    assert result.success is True
    assert result.exit_code == 0
    assert result.stdout == "42\n"
    assert result.stderr == ""
    assert result.timed_out is False
    assert result.error_code is None
    assert container.removed is True
    assert container.killed is False
    assert container.wait_timeout == 5
    assert containers.run_args == ("python:3.12.16-bookworm", ["python", "-I", "-c", "print(42)"])


def test_run_applies_security_limits() -> None:
    container = FakeContainer()
    runner, containers = _runner(container, memory_mb=128, cpus=0.25, pids_limit=32)

    runner.run("print(1)", timeout_seconds=3)

    kwargs = containers.run_kwargs or {}
    assert kwargs["network_disabled"] is True
    assert kwargs["read_only"] is True
    assert kwargs["user"] == "65534:65534"
    assert kwargs["cap_drop"] == ["ALL"]
    assert kwargs["security_opt"] == ["no-new-privileges:true"]
    assert kwargs["mem_limit"] == "128m"
    assert kwargs["memswap_limit"] == "128m"
    assert kwargs["nano_cpus"] == 250_000_000
    assert kwargs["pids_limit"] == 32
    assert "/tmp" in kwargs["tmpfs"]
    assert kwargs["labels"] == {"harness.sandbox": "true"}
    assert kwargs["detach"] is True


def test_run_non_zero_exit_is_failure_but_keeps_output() -> None:
    container = FakeContainer(status_code=1, stdout=b"partial", stderr=b"boom\n")
    runner, _ = _runner(container)

    result = runner.run("raise SystemExit(1)", timeout_seconds=5)

    assert result.success is False
    assert result.exit_code == 1
    assert result.stdout == "partial"
    assert result.stderr == "boom\n"
    assert "exit_code=1" in (result.error or "")


def test_run_timeout_kills_and_removes_container() -> None:
    container = FakeContainer(stdout=b"working\n", wait_error=TimeoutError("timed out"))
    runner, _ = _runner(container)

    result = runner.run("while True: pass", timeout_seconds=1)

    assert result.success is False
    assert result.timed_out is True
    assert result.error_code == "SANDBOX_TIMEOUT"
    assert container.killed is True
    assert container.removed is True
    assert "working" in result.stdout


def test_wrapped_timeout_connection_error_is_detected() -> None:
    """docker-py 会把 wait 超时包装成 ConnectionError(ReadTimeoutError)。"""
    import requests

    container = FakeContainer(
        wait_error=requests.exceptions.ConnectionError(
            "NpipeHTTPConnectionPool: Read timed out."
        )
    )
    runner, _ = _runner(container)

    result = runner.run("while True: pass", timeout_seconds=1)

    assert result.timed_out is True
    assert result.error_code == "SANDBOX_TIMEOUT"
    assert container.killed is True
    assert container.removed is True


def test_run_truncates_output() -> None:
    container = FakeContainer(stdout=b"x" * 100)
    runner, _ = _runner(container, max_output_bytes=10)

    result = runner.run("print('x')", timeout_seconds=5)

    assert result.truncated is True
    assert len(result.stdout.encode("utf-8")) == 10


def test_run_removes_container_even_if_remove_fails() -> None:
    container = FakeContainer(remove_error=RuntimeError("daemon busy"))
    runner, _ = _runner(container)

    result = runner.run("print(1)", timeout_seconds=5)

    assert result.success is True


def test_create_failure_raises_sandbox_error() -> None:
    runner, _ = _runner(FakeContainer(), run_error=RuntimeError("daemon offline"))

    with pytest.raises(SandboxError) as exc_info:
        runner.run("print(1)", timeout_seconds=5)

    assert exc_info.value.code == "SANDBOX_UNAVAILABLE"


def test_run_with_workspace_mounts_and_sets_workdir(tmp_path) -> None:
    container = FakeContainer()
    runner, containers = _runner(container)

    runner.run("print(1)", timeout_seconds=5, workspace_path=tmp_path)

    kwargs = containers.run_kwargs or {}
    assert kwargs["volumes"] == {
        str(tmp_path.resolve()): {"bind": "/workspace", "mode": "rw"}
    }
    assert kwargs["working_dir"] == "/workspace"


def test_run_without_workspace_has_no_volumes() -> None:
    container = FakeContainer()
    runner, containers = _runner(container)

    runner.run("print(1)", timeout_seconds=5)

    kwargs = containers.run_kwargs or {}
    assert "volumes" not in kwargs
    assert kwargs["working_dir"] == "/tmp"


def test_run_with_workspace_uses_custom_image() -> None:
    container = FakeContainer()
    runner, containers = _runner(container)

    runner.run(
        "print(1)",
        timeout_seconds=5,
        workspace_path=None,
        image="harness-sandbox:p1",
    )

    assert containers.run_args[0] == "harness-sandbox:p1"


def test_run_returns_quota_error_when_workspace_exceeds(tmp_path) -> None:
    (tmp_path / "big.bin").write_bytes(b"x" * 100)
    container = FakeContainer()
    runner, _ = _runner(
        container, workspace_max_bytes=10, workspace_max_files=100
    )

    result = runner.run(
        "print(1)", timeout_seconds=5, workspace_path=tmp_path
    )

    assert result.success is False
    assert result.error_code == "WORKSPACE_QUOTA_EXCEEDED"
    assert result.timed_out is False
    assert container.killed is True
    assert container.removed is True


def test_image_not_found_maps_to_image_missing() -> None:
    class ImageNotFound(RuntimeError):
        pass

    runner, _ = _runner(FakeContainer(), run_error=ImageNotFound("no such image"))

    with pytest.raises(SandboxError) as exc_info:
        runner.run("print(1)", timeout_seconds=5)

    assert exc_info.value.code == "IMAGE_MISSING"
