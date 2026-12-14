"""DockerClientProvider 残留容器回收测试（假 Docker 客户端）。"""

from __future__ import annotations

from app.harness.sandbox.docker_client import DockerClientProvider


class FakeContainer:
    def __init__(self, remove_error: Exception | None = None) -> None:
        self.remove_error = remove_error
        self.removed = False

    def remove(self, force: bool = False) -> None:
        if self.remove_error is not None:
            raise self.remove_error
        self.removed = True


class FakeContainers:
    def __init__(
        self,
        containers: list[FakeContainer] | None = None,
        list_error: Exception | None = None,
    ) -> None:
        self._containers = list(containers or [])
        self.list_error = list_error
        self.list_calls: list[dict] = []

    def list(self, all: bool = False, filters: dict | None = None):
        self.list_calls.append({"all": all, "filters": filters})
        if self.list_error is not None:
            raise self.list_error
        return self._containers


class FakeClient:
    def __init__(self, containers: FakeContainers) -> None:
        self.containers = containers


def _provider(containers: FakeContainers) -> DockerClientProvider:
    return DockerClientProvider(client_factory=lambda: FakeClient(containers))


def test_cleanup_orphans_removes_labelled_containers() -> None:
    first, second = FakeContainer(), FakeContainer()
    containers = FakeContainers([first, second])
    provider = _provider(containers)

    removed = provider.cleanup_orphans()

    assert removed == 2
    assert first.removed is True
    assert second.removed is True
    assert containers.list_calls == [
        {"all": True, "filters": {"label": "harness.sandbox=true"}}
    ]


def test_cleanup_orphans_continues_after_single_remove_failure() -> None:
    broken = FakeContainer(remove_error=RuntimeError("container busy"))
    healthy = FakeContainer()
    provider = _provider(FakeContainers([broken, healthy]))

    removed = provider.cleanup_orphans()

    assert removed == 1
    assert healthy.removed is True


def test_cleanup_orphans_returns_zero_when_listing_fails() -> None:
    provider = _provider(FakeContainers(list_error=RuntimeError("docker down")))

    assert provider.cleanup_orphans() == 0
