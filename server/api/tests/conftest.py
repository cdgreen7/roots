"""
Shared test fixtures: stand-ins for the database and the MQTT broker, so the API can be tested
without Postgres or Mosquitto running.
"""
import os
import tempfile

# Set before any app module is imported: a fixed JWT secret (no "not set" warning) and a throwaway
# folder for post images, so tests never write into server/api/uploads.
os.environ.setdefault("JWT_SECRET", "test-secret-not-for-production-use-only")
os.environ.setdefault("UPLOAD_DIR", tempfile.mkdtemp(prefix="roots-test-uploads-"))

import inspect  # noqa: E402

import pytest  # noqa: E402


class _Stub:
    """
    _Stub replaces an async data-layer function and records each call. It returns a fixed result,
    raises it if it is an exception, or, if it is a function, returns what that function gives for the
    call's arguments (for data functions called more than once with different arguments).
    """
    def __init__(self, result):
        self.result = result
        self.calls = []

    async def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        if isinstance(self.result, BaseException):
            raise self.result
        if callable(self.result):
            value = self.result(*args, **kwargs)
            return await value if inspect.isawaitable(value) else value
        return self.result


@pytest.fixture
def stub(monkeypatch):
    """
    stub(module, name, result) swaps module.name for a _Stub for the length of one test.
    """
    def _stub(module, name, result):
        fake = _Stub(result)
        monkeypatch.setattr(module, name, fake)
        return fake
    return _stub


@pytest.fixture
def pool():
    """
    pool is a placeholder connection pool; stubbed data functions never touch it.
    """
    return object()


class FakePublisher:
    """
    FakePublisher stands in for MqttBridge: it records the commands the service layer sends to boards,
    or raises `error` to simulate the broker being down.
    """
    def __init__(self, error: Exception | None = None):
        self.sent = []
        self.error = error
        self.client = None  # MqttBridge.client: None means "not connected" (GET /health reads it)

    async def publish_command(self, device_id: str, command: dict) -> None:
        if self.error:
            raise self.error
        self.sent.append((device_id, command))


@pytest.fixture
def publisher():
    """
    publisher is a connected FakePublisher.
    """
    return FakePublisher()
