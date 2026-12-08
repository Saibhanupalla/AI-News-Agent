"""Real Gemini implementation of the LLM seam. Only this module talks to Google."""

import json
import logging
import os
import random
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pipeline.config import REPO_ROOT
from pipeline.llm import ClusterAnnotation, EditorialDecision
from pipeline.models import TOPIC_IDS, TOPIC_LABELS, Cluster

logger = logging.getLogger(__name__)

PRIMARY_MODEL = "gemini-3.1-flash-lite"
# A different model family member has separate capacity, so it usually answers while
# the primary is overloaded. The "-latest" alias survives model retirements.
FALLBACK_MODEL = "gemini-flash-latest"

# Gemini's 503 "model is experiencing high demand" spells last minutes, not seconds:
# 3 tries within ~15 s lost 11 editions. Each logical call now retries for up to
# RETRY_BUDGET_SECONDS of sleeping, then moves to FALLBACK_MODEL with a fresh budget.
# Other 4xx (bad schema, auth) never succeed on retry, so they fail immediately.
RETRY_BUDGET_SECONDS = 600.0
BACKOFF_BASE_SECONDS = 10.0
MAX_BACKOFF_SECONDS = 160.0
TRANSIENT_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
# 404 means the model id was retired or renamed; the fallback may still exist.
FALLBACK_STATUS_CODES = TRANSIENT_STATUS_CODES | {404}


def _api_code(error: Exception) -> int | None:
    from google.genai import errors

    return error.code if isinstance(error, errors.APIError) else None


def is_transient(error: Exception) -> bool:
    return _api_code(error) in TRANSIENT_STATUS_CODES


def backoff_delay(attempt: int) -> float:
    delay = min(MAX_BACKOFF_SECONDS, BACKOFF_BASE_SECONDS * 2 ** (attempt - 1))
    return delay + random.uniform(0, BACKOFF_BASE_SECONDS)


def call_with_retry(
    call: Callable[[], Any],
    *,
    budget_seconds: float = RETRY_BUDGET_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
) -> Any:
    """Run `call`, retrying transient Gemini errors with capped exponential backoff.

    Gives up (re-raising the last error) once the next sleep would exceed the budget.
    """
    waited = 0.0
    attempt = 0
    while True:
        attempt += 1
        try:
            return call()
        except Exception as error:
            if not is_transient(error):
                raise
            delay = backoff_delay(attempt)
            if waited + delay > budget_seconds:
                raise
            logger.warning(
                "Gemini transient error (attempt %d, %.0fs waited), retrying in %.1fs: %s",
                attempt,
                waited,
                delay,
                error,
            )
            sleep(delay)
            waited += delay


class MissingApiKeyError(RuntimeError):
    pass


def load_api_key(env_file: Path | None = None) -> str:
    """GEMINI_API_KEY from the environment, falling back to a local .env file."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_file is None:
        env_file = REPO_ROOT / ".env"
    if not key and env_file.exists():
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line.startswith("GEMINI_API_KEY="):
                key = line.split("=", 1)[1].strip().strip("\"'")
                break
    if not key:
        raise MissingApiKeyError(
            "GEMINI_API_KEY is not set. Export it or add it to .env "
            "(see .env.example). Use `run --no-llm` to skip the LLM stage."
        )
    return key


def _cluster_payload(cluster: Cluster) -> dict:
    return {
        "cluster_id": cluster.cluster_id,
        "title": cluster.title,
        "sources": cluster.sources,
        "snippets": [a.snippet[:400] for a in cluster.articles[:4]],
        "freshness": cluster.freshness.value,
        "previous_summary": cluster.previous_summary or None,
    }


ANNOTATE_PROMPT = f"""You are the editor of a daily AI/tech news briefing.
For every cluster below, return one annotation object.

Rules:
- topic_ids: pick 1-3 from exactly this list: {json.dumps(TOPIC_IDS)}
  ({json.dumps(TOPIC_LABELS)})
- summary: 1-2 factual sentences, no hype, based only on the given title/snippets.
- why_it_matters: one short sentence for a busy reader (may be empty for minor items).
- story_type: "news" (something happened), "update" (development in a known story),
  "opinion", or "evergreen" (listicle/how-to/undated content).
- novelty: 0-1, how new this is versus the previous_summary if one is given.
- reader_value: 0-1, how much a reader who chose AI/tech news would want this today.
- event_key: lowercase-hyphenated slug for the underlying event, e.g. "openai-gpt6-launch".
  If previous_summary is given, keep the event it describes in mind: the same event
  must get the same slug on every day it is covered.
- update_delta: ONLY for clusters with freshness "possible_update": one sentence stating
  the genuinely new fact versus previous_summary. If there is no new fact, return "".

Clusters:
"""

EDITORIAL_PROMPT = """You are the front-page editor of a daily AI/tech briefing.
Given the annotated stories below, return:
- headline: the headline of the day. ONE sentence, at most 25 words, stating the most
  important thing that happened, like a newspaper splash: subject, verb, fact.
  Example: "OpenAI ships GPT-6 as Brussels signs off on AI liability rules."
  Never open with "Today", "Today's", "This week", "In AI news" or similar framing,
  never address the reader, no hype words, no hashtags, no emoji.
- must_know_cluster_ids: the 1-3 genuinely important cluster_ids, most important first.
  Pick fewer on a quiet day; never pad the list with minor stories.
- section_order: the topic_ids present, ordered by today's importance.

Stories:
"""


class GeminiClient:
    """Implements the LLMClient protocol with two batched structured-output calls."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        client: Any = None,
        sleep: Callable[[float], None] = time.sleep,
        model: str = PRIMARY_MODEL,
        fallback_model: str | None = FALLBACK_MODEL,
    ) -> None:
        if client is None:
            from google import genai

            client = genai.Client(api_key=api_key or load_api_key(REPO_ROOT / ".env"))
        self._client = client
        self._sleep = sleep
        self.model = model
        self._fallback_model = fallback_model
        self.models_used: list[str] = []

    def _call_model(self, model: str, kwargs: dict[str, Any]) -> Any:
        response = call_with_retry(
            lambda: self._client.models.generate_content(model=model, **kwargs),
            sleep=self._sleep,
        )
        self.models_used.append(model)
        return response

    def _generate(self, **kwargs: Any) -> Any:
        try:
            return self._call_model(self.model, kwargs)
        except Exception as error:
            fallback = self._fallback_model
            if not fallback or fallback == self.model:
                raise
            if _api_code(error) not in FALLBACK_STATUS_CODES:
                raise
            logger.warning(
                "Gemini %s unavailable (%s); switching to %s", self.model, error, fallback
            )
            # Sticky for the rest of the run: the second call should not re-wait
            # ten minutes on a model that just failed.
            self.model = fallback
            self._fallback_model = None
            return self._call_model(fallback, kwargs)

    def annotate_clusters(self, clusters: list[Cluster]) -> list[ClusterAnnotation]:
        payload = json.dumps([_cluster_payload(c) for c in clusters], indent=1)
        response = self._generate(
            contents=ANNOTATE_PROMPT + payload,
            config={
                "response_mime_type": "application/json",
                "response_schema": list[ClusterAnnotation],
            },
        )
        annotations: list[ClusterAnnotation] = response.parsed or []
        by_id = {a.cluster_id: a for a in annotations}
        return [by_id[c.cluster_id] for c in clusters if c.cluster_id in by_id]

    def editorial(self, clusters: list[Cluster], feedback: str = "") -> EditorialDecision:
        stories = [
            {
                "cluster_id": c.cluster_id,
                "title": c.title,
                "summary": c.summary,
                "topic_ids": c.topic_ids,
                "story_type": c.story_type.value if c.story_type else "news",
                "reader_value": c.reader_value,
            }
            for c in clusters
        ]
        contents = EDITORIAL_PROMPT + json.dumps(stories, indent=1)
        if feedback:
            contents += f"\n\nYour previous headline was rejected: {feedback} Write a new one."
        response = self._generate(
            contents=contents,
            config={
                "response_mime_type": "application/json",
                "response_schema": EditorialDecision,
            },
        )
        decision = response.parsed
        if decision is None:
            raise RuntimeError("Gemini editorial call returned no parseable decision")
        return decision
