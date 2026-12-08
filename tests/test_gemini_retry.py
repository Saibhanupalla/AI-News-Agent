"""Gemini retry: transient 5xx/429 back off for minutes, then a fallback model. No network."""

from types import SimpleNamespace

import pytest
from google.genai import errors

from pipeline.gemini import (
    FALLBACK_MODEL,
    MAX_BACKOFF_SECONDS,
    PRIMARY_MODEL,
    RETRY_BUDGET_SECONDS,
    GeminiClient,
)
from pipeline.llm import EditorialDecision
from tests.test_harness import make_cluster


def server_error(code: int = 503, status: str = "UNAVAILABLE") -> errors.APIError:
    # Payload shape copied from the failed daily runs' logs.
    body = {"error": {"code": code, "message": "high demand", "status": status}}
    cls = errors.ServerError if code >= 500 else errors.ClientError
    return cls(code, body)


class FakeModels:
    """Stands in for client.models: raises planted errors per model, then succeeds.

    `failures[model]` is a list consumed in order; `always_fail` models never succeed.
    """

    def __init__(
        self,
        failures: dict[str, list[Exception]] | None = None,
        parsed: object = None,
        always_fail: dict[str, Exception] | None = None,
    ) -> None:
        self._failures = {k: list(v) for k, v in (failures or {}).items()}
        self._always_fail = always_fail or {}
        self._parsed = parsed
        self.calls: list[dict] = []

    def generate_content(self, **kwargs: object) -> SimpleNamespace:
        self.calls.append(kwargs)
        model = str(kwargs["model"])
        if model in self._always_fail:
            raise self._always_fail[model]
        planted = self._failures.get(model)
        if planted:
            raise planted.pop(0)
        return SimpleNamespace(parsed=self._parsed)

    def models_called(self) -> list[str]:
        return [str(c["model"]) for c in self.calls]


def make_client(models: FakeModels) -> tuple[GeminiClient, list[float]]:
    sleeps: list[float] = []
    client = GeminiClient(client=SimpleNamespace(models=models), sleep=sleeps.append)
    return client, sleeps


DECISION = EditorialDecision(
    headline="A launch and a ruling.", must_know_cluster_ids=["c1"], section_order=[]
)


def test_503_then_success_retries_same_request() -> None:
    models = FakeModels({PRIMARY_MODEL: [server_error(503)]}, DECISION)
    client, sleeps = make_client(models)
    assert client.editorial([make_cluster()]) == DECISION
    assert len(models.calls) == 2
    assert models.calls[0] == models.calls[1]
    assert len(sleeps) == 1


def test_503_many_times_then_success_stays_on_primary() -> None:
    models = FakeModels({PRIMARY_MODEL: [server_error(503)] * 5}, DECISION)
    client, sleeps = make_client(models)
    client.editorial([make_cluster()])
    assert models.models_called() == [PRIMARY_MODEL] * 6
    assert len(sleeps) == 5
    assert client.models_used == [PRIMARY_MODEL]


@pytest.mark.parametrize("code", [429, 500, 502, 503, 504])
def test_transient_codes_are_retried(code: int) -> None:
    models = FakeModels({PRIMARY_MODEL: [server_error(code, "X")]}, DECISION)
    client, _ = make_client(models)
    client.editorial([make_cluster()])
    assert len(models.calls) == 2


def test_retries_span_minutes_within_the_budget() -> None:
    models = FakeModels(
        parsed=DECISION,
        always_fail={PRIMARY_MODEL: server_error(503)},
    )
    client, sleeps = make_client(models)
    client.editorial([make_cluster()])
    primary_sleeps = sleeps[: models.models_called().count(PRIMARY_MODEL) - 1]
    assert sum(primary_sleeps) > 5 * 60  # minutes, not the old ~15 s
    assert sum(primary_sleeps) <= RETRY_BUDGET_SECONDS
    assert max(primary_sleeps) <= MAX_BACKOFF_SECONDS + 10


def test_503_forever_falls_back_to_second_model() -> None:
    models = FakeModels(parsed=DECISION, always_fail={PRIMARY_MODEL: server_error(503)})
    client, _ = make_client(models)
    assert client.editorial([make_cluster()]) == DECISION
    called = models.models_called()
    assert called[-1] == FALLBACK_MODEL
    assert called.count(FALLBACK_MODEL) == 1
    assert client.models_used == [FALLBACK_MODEL]


def test_fallback_is_sticky_for_the_second_call() -> None:
    models = FakeModels(parsed=DECISION, always_fail={PRIMARY_MODEL: server_error(503)})
    client, _ = make_client(models)
    client.editorial([make_cluster()])
    calls_before = len(models.calls)
    client.editorial([make_cluster()])
    assert models.models_called()[calls_before:] == [FALLBACK_MODEL]


def test_retired_primary_model_404_falls_back() -> None:
    models = FakeModels(
        parsed=DECISION, always_fail={PRIMARY_MODEL: server_error(404, "NOT_FOUND")}
    )
    client, sleeps = make_client(models)
    client.editorial([make_cluster()])
    assert models.models_called() == [PRIMARY_MODEL, FALLBACK_MODEL]
    assert sleeps == []


def test_both_models_down_raises_original_error() -> None:
    models = FakeModels(
        always_fail={
            PRIMARY_MODEL: server_error(503),
            FALLBACK_MODEL: server_error(503),
        }
    )
    client, _ = make_client(models)
    with pytest.raises(errors.ServerError) as info:
        client.annotate_clusters([make_cluster()])
    assert info.value.code == 503
    assert FALLBACK_MODEL in models.models_called()


def test_backoff_grows_exponentially_with_jitter() -> None:
    models = FakeModels({PRIMARY_MODEL: [server_error(503)] * 3}, DECISION)
    client, sleeps = make_client(models)
    client.editorial([make_cluster()])
    first, second, third = sleeps
    assert 10.0 <= first < 20.0
    assert 20.0 <= second < 30.0
    assert 40.0 <= third < 50.0


@pytest.mark.parametrize(
    "code,status",
    [
        (400, "INVALID_ARGUMENT"),
        (401, "UNAUTHENTICATED"),
        (403, "PERMISSION_DENIED"),
    ],
)
def test_client_errors_fail_immediately(code: int, status: str) -> None:
    models = FakeModels(always_fail={PRIMARY_MODEL: server_error(code, status)})
    client, sleeps = make_client(models)
    with pytest.raises(errors.ClientError):
        client.editorial([make_cluster()])
    assert len(models.calls) == 1
    assert sleeps == []


def test_non_api_errors_are_not_retried() -> None:
    models = FakeModels(always_fail={PRIMARY_MODEL: ValueError("bad schema")})
    client, sleeps = make_client(models)
    with pytest.raises(ValueError):
        client.editorial([make_cluster()])
    assert len(models.calls) == 1
    assert sleeps == []


def test_editorial_prompt_bans_formulaic_openings_and_carries_retry_feedback() -> None:
    models = FakeModels(parsed=DECISION)
    client, _ = make_client(models)
    client.editorial([make_cluster()])
    client.editorial([make_cluster()], feedback='"Today\'s news" - banned opening.')
    first, retry = (str(c["contents"]) for c in models.calls)
    assert "Never open with \"Today\"" in first
    assert "rejected" not in first
    assert "Today's news\" - banned opening." in retry


def test_happy_path_makes_exactly_one_call_per_stage() -> None:
    models = FakeModels(parsed=DECISION)
    client, sleeps = make_client(models)
    client.editorial([make_cluster()])
    assert len(models.calls) == 1
    assert sleeps == []
