"""Checks the exact requests sent to Anthropic and Voyage, without sending them."""
import json

import anthropic
import httpx
import httpx2
import pytest

from apps.ask import prompts
from apps.ask.providers import Provider, ProviderError, Refused


def claude_reply(text, stop="end_turn"):
    return {
        "id": "m", "type": "message", "role": "assistant", "model": "claude-sonnet-5-6", "stop_reason": stop,
        "stop_sequence": None, "content": [{"type": "text", "text": text}],
        "usage": {"input_tokens": 1000, "output_tokens": 100},
    }  # fmt: skip


@pytest.fixture
def wired(settings, monkeypatch):
    settings.ANTHROPIC_API_KEY = "test"
    sent = []

    def build(body, status=200):
        def handle(request):
            sent.append(json.loads(request.content))
            return httpx2.Response(status, json=body)

        provider = Provider()
        provider._claude = anthropic.Anthropic(
            api_key="test", max_retries=0, http_client=httpx2.Client(transport=httpx2.MockTransport(handle))
        )
        return provider

    return build, sent


def test_request_shape_and_cost(wired):
    build, sent = wired
    provider = build(claude_reply('{"answerable": false, "sentences": []}'))
    reply, spent = provider.complete("claude-sonnet-5-6", "sys", "hi", prompts.ANSWER_SCHEMA)
    assert reply == {"answerable": False, "sentences": []}
    assert sent[0]["output_config"]["format"]["type"] == "json_schema"
    assert not {"temperature", "top_p", "tool_choice", "thinking"} & set(sent[0])
    assert spent.cost == pytest.approx(0.003)


def test_refusal_and_errors(wired):
    build, _ = wired
    with pytest.raises(Refused):
        build(claude_reply("", "refusal")).complete("claude-sonnet-5-6", "s", "p", prompts.ANSWER_SCHEMA)
    with pytest.raises(ProviderError):
        build({"type": "error", "error": {"type": "overloaded_error", "message": "x"}}, 529).complete("m", "s", "p", {})
    with pytest.raises(ProviderError):
        build(claude_reply('{"answ', "max_tokens")).complete("claude-sonnet-5-6", "s", "p", {})


def test_voyage_request(settings, monkeypatch):
    settings.VOYAGE_API_KEY = "key"
    sent = {}

    def post(url, headers, json, timeout):
        sent.update(json, url=url)
        data = {"data": [{"index": 1, "embedding": [2]}, {"index": 0, "embedding": [1]}], "usage": {"total_tokens": 9}}
        return httpx.Response(200, json=data, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    vectors, spent = Provider().embed(["a", "b"], "document")
    assert vectors == [[1], [2]] and spent.tokens_in == 9
    assert (sent["model"], sent["input_type"], sent["output_dimension"]) == ("voyage-4", "document", 1024)
