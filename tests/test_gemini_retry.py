"""Gemini retry: transient 5xx/429 are re-attempted, other 4xx fail fast. No network."""

from types import SimpleNamespace

import pytest
from google.genai import errors

from pipeline.gemini import MAX_ATTEMPTS, GeminiClient
from pipeline.llm import EditorialDecision
from tests.test_harness import make_cluster


def server_error(code: int = 503, status: str = "UNAVAILABLE") -> errors.APIError:
    # Payload shape copied from the failed daily runs' logs.
    body = {"error": {"code": code, "message": "high demand", "status": status}}
    cls = errors.ServerError if code >= 500 else errors.ClientError
    return cls(code, body)


class FakeModels:
    """Stands in for client.models: raises the planted errors in order, then succeeds."""

    def __init__(self, failures: list[Exception], parsed: object) -> None:
        self._failures = list(failures)
        self._parsed = parsed
        self.calls: list[dict] = []

    def generate_content(self, **kwargs: object) -> SimpleNamespace:
        self.calls.append(kwargs)
        if self._failures:
            raise self._failures.pop(0)
        return SimpleNamespace(parsed=self._parsed)


def make_client(
    failures: list[Exception], parsed: object
) -> tuple[GeminiClient, FakeModels, list[float]]:
    models = FakeModels(failures, parsed)
    sleeps: list[float] = []
    client = GeminiClient(client=SimpleNamespace(models=models), sleep=sleeps.append)
    return client, models, sleeps


DECISION = EditorialDecision(intro="Hi.", must_know_cluster_ids=["c1"], section_order=[])


def test_503_then_success_retries_same_request() -> None:
    client, models, sleeps = make_client([server_error(503)], DECISION)
    assert client.editorial([make_cluster()]) == DECISION
    assert len(models.calls) == 2
    assert models.calls[0] == models.calls[1]
    assert len(sleeps) == 1


@pytest.mark.parametrize("code", [429, 500, 502, 503, 504])
def test_transient_codes_are_retried(code: int) -> None:
    client, models, _ = make_client([server_error(code, "X")], DECISION)
    client.editorial([make_cluster()])
    assert len(models.calls) == 2


def test_gives_up_after_max_attempts_and_raises_original_error() -> None:
    client, models, sleeps = make_client([server_error(503)] * 5, DECISION)
    with pytest.raises(errors.ServerError) as info:
        client.annotate_clusters([make_cluster()])
    assert info.value.code == 503
    assert len(models.calls) == MAX_ATTEMPTS == 3
    assert len(sleeps) == MAX_ATTEMPTS - 1


def test_backoff_grows_exponentially_with_jitter() -> None:
    client, _, sleeps = make_client([server_error(503)] * 2, DECISION)
    client.editorial([make_cluster()])
    first, second = sleeps
    assert 5.0 <= first < 10.0
    assert 10.0 <= second < 15.0


@pytest.mark.parametrize(
    "code,status",
    [
        (400, "INVALID_ARGUMENT"),
        (401, "UNAUTHENTICATED"),
        (403, "PERMISSION_DENIED"),
        (404, "NOT_FOUND"),
    ],
)
def test_client_errors_fail_immediately(code: int, status: str) -> None:
    client, models, sleeps = make_client([server_error(code, status)], DECISION)
    with pytest.raises(errors.ClientError):
        client.editorial([make_cluster()])
    assert len(models.calls) == 1
    assert sleeps == []


def test_non_api_errors_are_not_retried() -> None:
    client, models, sleeps = make_client([ValueError("bad schema")], DECISION)
    with pytest.raises(ValueError):
        client.editorial([make_cluster()])
    assert len(models.calls) == 1
    assert sleeps == []


def test_happy_path_makes_exactly_one_call_per_stage() -> None:
    client, models, sleeps = make_client([], DECISION)
    client.editorial([make_cluster()])
    assert len(models.calls) == 1
    assert sleeps == []
