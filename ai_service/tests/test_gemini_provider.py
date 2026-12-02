"""Kiểm request gửi sang Gemini mà không gọi API thật (không cần key, không tốn tiền)."""

import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

pytest.importorskip("google.genai")

from google.genai import errors, types  # noqa: E402

from ai_service.config import Settings  # noqa: E402
from ai_service.llm import (GeminiProvider, MediaInput, ProviderCall, ProviderFailed, ProviderRefused,  # noqa: E402
                            ProviderTimeout, build_provider)


class Out(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str


class StubClient:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.kwargs = response, error, None
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return self.response


def _call():
    return ProviderCall(feature="f", system="hệ thống", user_message="câu hỏi",
                        schema={"type": "object", "properties": {"answer": {"type": "string"}}},
                        output_model=Out, max_output_tokens=1000, timeout_s=8.0, untrusted={})


def _response(finish=types.FinishReason.STOP, block=None):
    return SimpleNamespace(
        text=json.dumps({"answer": "ok"}),
        candidates=[SimpleNamespace(finish_reason=finish)],
        prompt_feedback=SimpleNamespace(block_reason=block) if block else None,
        usage_metadata=SimpleNamespace(prompt_token_count=120, candidates_token_count=20, thoughts_token_count=10),
        model_version="gemini-3.5-flash-lite",
    )


def test_request_asks_for_json_schema_with_timeout_and_no_sdk_retry():
    stub = StubClient(_response())
    res = GeminiProvider(model="gemini-3.5-flash-lite", client=stub).complete(_call())
    assert stub.kwargs["model"] == "gemini-3.5-flash-lite"
    assert stub.kwargs["contents"] == "câu hỏi"
    cfg = stub.kwargs["config"]
    assert cfg.system_instruction == "hệ thống"
    assert cfg.response_mime_type == "application/json"
    assert cfg.response_json_schema == _call().schema
    assert cfg.max_output_tokens == 1000
    assert cfg.http_options.timeout == 8000  # mili giây
    assert cfg.http_options.retry_options.attempts == 1
    assert (res.text, res.input_tokens, res.output_tokens, res.model) == (
        '{"answer": "ok"}', 120, 30, "gemini-3.5-flash-lite")


def test_multimodal_request_sends_pdf_as_inline_media_part():
    call = _call()
    call = ProviderCall(**{**call.__dict__, "media": (MediaInput(b"%PDF-sample", "application/pdf"),)})
    stub = StubClient(_response())
    GeminiProvider(model="gemini-3.5-flash-lite", client=stub).complete(call)
    contents = stub.kwargs["contents"]
    assert contents[0] == "câu hỏi"
    assert contents[1].inline_data.mime_type == "application/pdf"
    assert contents[1].inline_data.data == b"%PDF-sample"


@pytest.mark.parametrize("response", [
    _response(finish=types.FinishReason.SAFETY),
    _response(block=types.BlockedReason.SAFETY),
])
def test_blocked_output_is_reported_as_refusal(response):
    with pytest.raises(ProviderRefused):
        GeminiProvider(model="m", client=StubClient(response)).complete(_call())


@pytest.mark.parametrize("error,expected", [
    (httpx.ReadTimeout("chậm"), ProviderTimeout),
    (errors.ClientError(429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}}),
     ProviderFailed),
    (errors.ServerError(503, {"error": {"code": 503, "message": "busy", "status": "UNAVAILABLE"}}),
     ProviderFailed),
    (httpx.ConnectError("mất mạng"), ProviderFailed),
])
def test_errors_are_mapped(error, expected):
    with pytest.raises(expected) as exc:
        GeminiProvider(model="m", client=StubClient(error=error)).complete(_call())
    if isinstance(error, errors.ClientError):
        assert str(exc.value) == "RATE_LIMITED"


def test_build_provider_from_settings_without_network():
    provider = build_provider(Settings(llm_provider="gemini", gemini_api_key="khoa-gia"))
    assert isinstance(provider, GeminiProvider) and provider.model == "gemini-3.5-flash-lite"
    with pytest.raises(ValueError):
        build_provider(Settings(llm_provider="anthropic"))
