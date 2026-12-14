"""SandboxManager 门面单元测试（注入假 provider / runner）。"""

from __future__ import annotations

from app.harness.sandbox.sandbox_config import SandboxConfig
from app.harness.sandbox.sandbox_errors import SandboxError
from app.harness.sandbox.sandbox_manager import SandboxManager
from app.harness.sandbox.sandbox_result import SandboxResult


class FakeProvider:
    def __init__(
        self,
        *,
        available: bool = True,
        image: bool = True,
        running: int = 0,
        cleanup: int = 0,
        cleanup_error: Exception | None = None,
    ) -> None:
        self.available_flag = available
        self.image_flag = image
        self.running = running
        self.requested_images: list[str] = []
        self.cleanup_result = cleanup
        self.cleanup_error = cleanup_error
        self.cleanup_calls = 0

    def available(self) -> tuple[bool, str]:
        return self.available_flag, "fake-daemon"

    def image_exists(self, image: str) -> bool:
        self.requested_images.append(image)
        return self.image_flag

    def running_count(self, label: str = "harness.sandbox=true") -> int:
        return self.running

    def cleanup_orphans(self, label: str = "harness.sandbox=true") -> int:
        self.cleanup_calls += 1
        if self.cleanup_error is not None:
            raise self.cleanup_error
        return self.cleanup_result


class FakeRunner:
    def __init__(
        self, result: SandboxResult | None = None, error: Exception | None = None
    ) -> None:
        self.result = result
        self.error = error
        self.calls: list[tuple[str, int]] = []
        self.kwargs: dict = {}

    def run(self, code: str, timeout_seconds: int, **kwargs) -> SandboxResult:
        self.calls.append((code, timeout_seconds))
        self.kwargs = kwargs
        if self.error is not None:
            raise self.error
        return self.result or SandboxResult(
            success=True, exit_code=0, stdout="ok\n", image="img"
        )


class BusySemaphore:
    def acquire(self, timeout: float | None = None) -> bool:
        return False

    def release(self) -> None:  # pragma: no cover - 不应被调用
        raise AssertionError("busy 时不能 release")


def _manager(
    config: SandboxConfig | None = None,
    provider: FakeProvider | None = None,
    runner: FakeRunner | None = None,
) -> SandboxManager:
    return SandboxManager(
        config=config or SandboxConfig(),
        provider=provider or FakeProvider(),
        runner=runner or FakeRunner(),
    )


def test_disabled_returns_error_without_running() -> None:
    runner = FakeRunner()
    manager = _manager(config=SandboxConfig(enabled=False), runner=runner)

    result = manager.execute("print(1)")

    assert result.success is False
    assert result.error_code == "SANDBOX_DISABLED"
    assert runner.calls == []


def test_empty_code_is_invalid() -> None:
    result = _manager().execute("   ")
    assert result.success is False
    assert result.error_code == "INVALID_CODE"


def test_oversized_code_is_invalid() -> None:
    config = SandboxConfig(max_code_bytes=10)
    result = _manager(config=config).execute("print('this is too long')")

    assert result.success is False
    assert result.error_code == "INVALID_CODE"


def test_invalid_timeout_is_rejected() -> None:
    runner = FakeRunner()
    result = _manager(runner=runner).execute("print(1)", timeout_seconds=0)

    assert result.success is False
    assert result.error_code == "INVALID_TIMEOUT"
    assert runner.calls == []


def test_docker_unavailable() -> None:
    result = _manager(provider=FakeProvider(available=False)).execute("print(1)")

    assert result.success is False
    assert result.error_code == "SANDBOX_UNAVAILABLE"


def test_image_missing() -> None:
    result = _manager(provider=FakeProvider(image=False)).execute("print(1)")

    assert result.success is False
    assert result.error_code == "IMAGE_MISSING"


def test_success_passes_through_and_clamps_timeout() -> None:
    runner = FakeRunner(
        result=SandboxResult(success=True, stdout="42\n", exit_code=0, image="img")
    )
    config = SandboxConfig(max_timeout_seconds=30)
    result = _manager(config=config, runner=runner).execute(
        "print(42)", timeout_seconds=99
    )

    assert result.success is True
    assert result.stdout == "42\n"
    assert runner.calls == [("print(42)", 30)]


def test_sandbox_error_is_mapped() -> None:
    runner = FakeRunner(error=SandboxError("SANDBOX_INTERNAL", "boom"))
    result = _manager(runner=runner).execute("print(1)")

    assert result.success is False
    assert result.error_code == "SANDBOX_INTERNAL"


def test_unexpected_exception_becomes_internal_error() -> None:
    runner = FakeRunner(error=RuntimeError("unexpected"))
    result = _manager(runner=runner).execute("print(1)")

    assert result.success is False
    assert result.error_code == "SANDBOX_INTERNAL"


def test_busy_when_semaphore_unavailable() -> None:
    runner = FakeRunner()
    manager = _manager(runner=runner)
    manager._semaphore = BusySemaphore()  # type: ignore[assignment]

    result = manager.execute("print(1)")

    assert result.success is False
    assert result.error_code == "SANDBOX_BUSY"
    assert runner.calls == []


def test_stats_track_success_failure_and_timeout() -> None:
    manager = _manager()
    manager._runner = FakeRunner(
        result=SandboxResult(success=True, exit_code=0)
    )
    manager.execute("print(1)")

    manager._runner = FakeRunner(
        result=SandboxResult(success=False, exit_code=1, error="fail")
    )
    manager.execute("raise SystemExit(1)")

    manager._runner = FakeRunner(
        result=SandboxResult(
            success=False, timed_out=True, error="执行超时", error_code="SANDBOX_TIMEOUT"
        )
    )
    manager.execute("while True: pass")

    stats = manager.stats()
    assert stats["total"] == 3
    assert stats["success"] == 1
    assert stats["failure"] == 2
    assert stats["timeout"] == 1


def test_workspace_exec_forwards_path_and_image(tmp_path) -> None:
    runner = FakeRunner()
    provider = FakeProvider()
    manager = _manager(provider=provider, runner=runner)

    result = manager.execute(
        "print(1)",
        workspace_path=tmp_path,
        image="harness-sandbox:p1",
    )

    assert result.success is True
    assert runner.kwargs["workspace_path"] == tmp_path
    assert runner.kwargs["image"] == "harness-sandbox:p1"
    assert provider.requested_images[-1] == "harness-sandbox:p1"


def test_workspace_disabled_returns_error(tmp_path) -> None:
    runner = FakeRunner()
    manager = _manager(
        config=SandboxConfig(workspace_enabled=False), runner=runner
    )

    result = manager.execute("print(1)", workspace_path=tmp_path)

    assert result.success is False
    assert result.error_code == "WORKSPACE_DISABLED"
    assert runner.calls == []


def test_workspace_image_missing(tmp_path) -> None:
    manager = _manager(provider=FakeProvider(image=False))

    result = manager.execute(
        "print(1)", workspace_path=tmp_path, image="harness-sandbox:p1"
    )

    assert result.success is False
    assert result.error_code == "IMAGE_MISSING"


def test_status_reports_workspace_config() -> None:
    provider = FakeProvider(image=True)
    status = _manager(provider=provider).status()

    assert status["workspace"]["enabled"] is True
    assert status["workspace"]["image"] == "harness-sandbox:p1"
    assert status["workspace"]["present"] is True
    assert status["workspace"]["max_bytes"] == 104857600


def test_cleanup_orphans_returns_provider_count() -> None:
    provider = FakeProvider(cleanup=3)

    removed = _manager(provider=provider).cleanup_orphans()

    assert removed == 3
    assert provider.cleanup_calls == 1


def test_cleanup_orphans_swallows_provider_error() -> None:
    provider = FakeProvider(cleanup_error=RuntimeError("docker down"))

    assert _manager(provider=provider).cleanup_orphans() == 0


def test_status_reports_docker_image_and_running() -> None:
    provider = FakeProvider(available=True, image=True, running=1)
    status = _manager(provider=provider).status()

    assert status["enabled"] is True
    assert status["docker"]["available"] is True
    assert status["image"]["name"] == "python:3.12.16-bookworm"
    assert status["image"]["present"] is True
    assert status["running"] == 1
    assert status["max_concurrency"] == 2
    assert "stats" in status
