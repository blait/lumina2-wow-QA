"""Amazon Bedrock adapter for Freefall's provider contract, plus structured calls for design/judging.

Freefall ships no Bedrock provider; `register()` adds `bedrock:<model>` without patching its source.
"""
import json
import sys
import types
from typing import AsyncIterator, Sequence

import anthropic
import freefall.providers as ffp
from freefall.providers.base import Frame, Message, ProviderError, StreamTiming, ToolSpec
from freefall.providers.anthropic import build_payload

from . import config

_client: anthropic.AsyncAnthropicBedrock | None = None


def _limits():
    from anthropic import _constants
    base = _constants.DEFAULT_CONNECTION_LIMITS
    return type(base)(max_connections=base.max_connections, max_keepalive_connections=base.max_keepalive_connections, keepalive_expiry=240)


def client() -> anthropic.AsyncAnthropicBedrock:
    global _client
    if _client is None:
        # keep the TLS connection open between turns; a new handshake costs several hundred ms
        _client = anthropic.AsyncAnthropicBedrock(aws_region=config.REGION, timeout=60.0, http_client=anthropic.DefaultAsyncHttpxClient(limits=_limits()))
    return _client


def explain(e: Exception) -> str:
    if isinstance(e, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        return "Bedrock 인증 실패: AWS 자격 증명이 만료됐거나 모델 접근 권한이 없습니다"
    if isinstance(e, anthropic.RateLimitError):
        return "Bedrock 요청 한도 초과: 잠시 뒤 다시 시도하세요"
    if isinstance(e, anthropic.APIConnectionError):
        return "Bedrock에 연결할 수 없습니다 (네트워크 확인)"
    return f"{type(e).__name__}: {str(e)[:200]}"


class BedrockProvider:
    supports_images = True
    supports_audio_in = False

    def __init__(self, model: str):
        self.model, self.name, self.timing = model, f"bedrock:{model}", StreamTiming()

    async def stream(self, messages: list[Message], *, images: Sequence[Frame] = (), tools: Sequence[ToolSpec] = (), max_tokens: int = 400) -> AsyncIterator[str]:
        t = self.timing = StreamTiming()
        p = build_payload(self.model, messages, images, max_tokens)
        p.pop("stream")
        p["system"] = [{"type": "text", "text": p["system"], "cache_control": {"type": "ephemeral"}}]
        if "haiku" in self.model:
            p["thinking"] = {"type": "disabled"}  # reflex path: first token matters more than depth
        elif "sonnet-5-5" in self.model:
            p["extra_body"] = {"thinking": {"type": "between_tools"}, "output_config": {"effort": "low"}}  # this model's way to skip thinking
        else:
            p["output_config"], p["max_tokens"] = {"effort": "low"}, max_tokens + 2000
        try:
            async with client().messages.stream(**p) as s:
                t.mark_headers()
                async for text in s.text_stream:
                    if text:
                        t.mark_token()
                        yield text
                m = await s.get_final_message()
                t.input_tokens, t.output_tokens, t.truncated = m.usage.input_tokens, m.usage.output_tokens, m.stop_reason == "max_tokens"
        except anthropic.APIError as e:
            raise ProviderError(explain(e), status=getattr(e, "status_code", None)) from e
        t.mark_done()


def register() -> None:
    mod = types.ModuleType("freefall.providers.bedrock")
    mod.create = lambda model, cfg: BedrockProvider(model)
    sys.modules[mod.__name__] = mod
    ffp.VENDORS["bedrock"] = "bedrock"


async def structured(system: str, content: list | str, schema: dict, effort: str = "low", max_tokens: int = 8000, model: str = "") -> dict:
    """One schema-constrained call, to the smart model unless told otherwise."""
    for attempt in range(2):
        async with client().messages.stream(
            model=model or config.SMART_MODEL, max_tokens=max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": content}],
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        ) as s:
            m = await s.get_final_message()
        if m.stop_reason == "end_turn":
            return json.loads(next(b.text for b in m.content if b.type == "text"))
        if m.stop_reason == "refusal":
            break
    raise RuntimeError(f"모델 응답을 사용할 수 없습니다 (stop_reason={m.stop_reason})")


async def quick(system: str, text: str, schema: dict, model: str = "") -> dict:
    """One short structured answer as fast as possible: a small model, no thinking, no pictures."""
    model = model or config.QUICK_MODEL
    m = await client().messages.create(model=model, max_tokens=300, thinking={"type": "between_tools" if "sonnet" in model else "disabled"}, system=system, messages=[{"role": "user", "content": text}],
                                       output_config={"format": {"type": "json_schema", "schema": schema}})
    if m.stop_reason != "end_turn":
        raise RuntimeError(f"번역하지 못함 (stop_reason={m.stop_reason})")
    return json.loads(next(b.text for b in m.content if b.type == "text"))
