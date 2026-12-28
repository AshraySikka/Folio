"""Every call to an outside model goes through this file."""
import json
import logging
from dataclasses import dataclass
from functools import lru_cache

import anthropic
import httpx
from django.conf import settings

log = logging.getLogger("folio.ask")


class ProviderError(Exception):
    """The service could not be reached or gave nothing usable."""


class Refused(ProviderError):
    pass


@dataclass
class Spent:
    model: str
    tokens_in: int
    tokens_out: int = 0

    @property
    def cost(self) -> float:
        price_in, price_out = settings.MODEL_PRICES.get(self.model, (5, 25))
        return (self.tokens_in * price_in + self.tokens_out * price_out) / 1_000_000


class Provider:
    """Claude for words, Voyage for vectors."""

    @property
    def can_answer(self) -> bool:
        return bool(settings.ANTHROPIC_API_KEY)

    @property
    def can_embed(self) -> bool:
        return bool(settings.VOYAGE_API_KEY)

    @property
    def claude(self):
        if not hasattr(self, "_claude"):
            self._claude = anthropic.Anthropic(
                api_key=settings.ANTHROPIC_API_KEY, timeout=120, max_retries=2
            )
        return self._claude

    def complete(self, model: str, system: str, prompt: str, schema: dict, max_tokens=8000) -> tuple[dict, Spent]:
        """Returns JSON that follows the schema. Thinking counts towards max_tokens."""
        try:
            reply = self.claude.messages.create(
                model=model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config={"format": {"type": "json_schema", "schema": schema}},
            )
        except anthropic.APIError as error:
            log.warning("claude call failed", extra={"model": model, "kind": type(error).__name__})
            raise ProviderError("The answer service could not be reached.") from error
        spent = Spent(model, reply.usage.input_tokens, reply.usage.output_tokens)
        text = "".join(block.text for block in reply.content if block.type == "text")
        if reply.stop_reason == "refusal":
            raise Refused("refused")
        try:
            return json.loads(text), spent
        except ValueError as error:
            raise ProviderError("The answer service gave an unreadable reply.") from error

    def embed(self, texts: list[str], kind: str) -> tuple[list[list[float]], Spent]:
        """kind is "document" for the book and "query" for a question."""
        try:
            reply = httpx.post(
                settings.VOYAGE_API_URL,
                headers={"Authorization": f"Bearer {settings.VOYAGE_API_KEY}"},
                json={
                    "model": settings.EMBED_MODEL,
                    "input": texts,
                    "input_type": kind,
                    "output_dimension": settings.EMBED_DIMENSIONS,
                },
                timeout=90,
            )
            reply.raise_for_status()
            data = reply.json()
        except (httpx.HTTPError, ValueError) as error:
            log.warning("voyage call failed", extra={"kind": type(error).__name__})
            raise ProviderError("The search service could not be reached.") from error
        rows = sorted(data["data"], key=lambda row: row["index"])
        return [row["embedding"] for row in rows], Spent(settings.EMBED_MODEL, data["usage"]["total_tokens"])


@lru_cache
def get_provider() -> Provider:
    return Provider()
