"""LLM providers behind one interface, so the chat backend can switch models from .env.

    provider.run(system, history, user_message, tools, execute) -> iterator of events
        {"type": "text", "delta": str}
        {"type": "tool", "name": str, "args": dict, "result": dict}
        {"type": "error", "message": str}

Each provider runs its own tool loop because the wire formats differ; `execute(name, args)` runs a
tool for the logged-in user and returns a JSON-able dict.

LLM_PROVIDER=anthropic (default model claude-opus-5-5) | openai (any OpenAI-compatible server via
LLM_BASE_URL) | mock (offline rule-based stand-in for tests and demos without an API key).
"""
from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterator

from ..config import get_settings

log = logging.getLogger("khazzan.llm")
MAX_TOOL_ROUNDS = 6
Execute = Callable[[str, dict], dict]


def validate_args(spec: dict, args) -> str | None:
    """Light JSON-schema check of a tool call (types, enums, required). Returns an error or None."""
    if not isinstance(args, dict):
        return "arguments must be a JSON object"
    props = spec["parameters"].get("properties", {})
    for r in spec["parameters"].get("required", []):
        if r not in args:
            return f"missing argument {r}"
    types = {"integer": int, "string": str}
    for k, v in args.items():
        if k not in props:
            return f"unknown argument {k}"
        t = types.get(props[k].get("type"))
        if v is not None and t and (not isinstance(v, t) or isinstance(v, bool)):
            return f"{k} must be {props[k]['type']}"
        if "enum" in props[k] and v not in props[k]["enum"]:
            return f"{k} must be one of {props[k]['enum']}"
    return None


def call_tool(spec_by_name: dict, execute: Execute, name: str, args) -> tuple[dict, bool]:
    """Validate then execute. Returns (result, is_error)."""
    spec = spec_by_name.get(name)
    err = "unknown tool" if spec is None else validate_args(spec, args)
    if err:
        return {"error": err}, True
    try:
        return execute(name, args), False
    except Exception as e:  # tool errors go back to the model, never crash the chat
        log.warning("tool %s failed: %s", name, e)
        return {"error": str(e)}, True


class LLMProvider:
    name = "base"

    def run(self, system: str, history: list[dict], user_message: str, tools: list[dict],
            execute: Execute) -> Iterator[dict]:
        raise NotImplementedError


# ----------------------------------------------------------------------------- Anthropic (Claude)

FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-opus-5", "claude-fable-5-1", "claude-fable-5-2"}


class AnthropicProvider(LLMProvider):
    """Claude through the official SDK: streaming manual tool loop."""

    def __init__(self, model: str, api_key: str):
        import anthropic
        self.anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=api_key or None)   # None: SDK reads env / ant profile
        self.model = model or "claude-opus-5-5"
        self.name = f"anthropic:{self.model}"

    def run(self, system, history, user_message, tools, execute):
        a = self.anthropic
        specs = {t["name"]: t for t in tools}
        api_tools = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"],
                      "eager_input_streaming": True} for t in tools]
        messages = [{"role": m["role"], "content": m["content"]} for m in history]
        messages.append({"role": "user", "content": user_message})
        extra = {}
        if self.model in FALLBACK_MODELS:
            # on a safety-classifier refusal the API re-runs the request on a fallback model
            extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        json_retries = 0
        for _ in range(MAX_TOOL_ROUNDS):
            try:
                with self.client.beta.messages.stream(
                        model=self.model, max_tokens=16000, system=system, messages=messages, tools=api_tools,
                        output_config={"effort": "low"}, **extra) as stream:
                    for event in stream:
                        if event.type == "text":
                            yield {"type": "text", "delta": event.text}
                    response = stream.get_final_message()
                json_retries = 0
            except ValueError:            # tool-input JSON the SDK could not parse: re-issue the turn
                json_retries += 1
                if json_retries > 2:
                    yield {"type": "error", "message": "invalid tool call"}
                    return
                continue
            except a.AuthenticationError:
                yield {"type": "error", "message": "LLM authentication failed: check LLM_API_KEY"}
                return
            except a.RateLimitError:
                yield {"type": "error", "message": "LLM rate limit, try again shortly"}
                return
            except a.APIStatusError as e:
                log.error("anthropic API error %s: %s", e.status_code, e.message)
                yield {"type": "error", "message": f"LLM error {e.status_code}"}
                return
            except a.APIConnectionError:
                yield {"type": "error", "message": "cannot reach the LLM provider"}
                return

            if response.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": response.content})
                continue
            tool_uses = [b for b in response.content if b.type == "tool_use"]
            if response.stop_reason == "refusal":
                yield {"type": "text", "delta": "\n(لا أستطيع المساعدة في هذا الطلب. / I can't help with that.)"}
                return
            if not tool_uses or response.stop_reason == "max_tokens":
                return
            results = []
            for b in tool_uses:
                res, is_err = call_tool(specs, execute, b.name, b.input)
                yield {"type": "tool", "name": b.name, "args": b.input if isinstance(b.input, dict) else {},
                       "result": res}
                results.append({"type": "tool_result", "tool_use_id": b.id, "is_error": is_err,
                                "content": json.dumps(res, ensure_ascii=False, default=str)})
            messages.append({"role": "assistant", "content": response.content})   # keeps thinking blocks
            messages.append({"role": "user", "content": results})
        yield {"type": "error", "message": "too many tool rounds"}


# ----------------------------------------------------------------------------- OpenAI-compatible

class OpenAIProvider(LLMProvider):
    """OpenAI Chat Completions API, or any server that speaks it (LLM_BASE_URL)."""

    def __init__(self, model: str, api_key: str, base_url: str, reasoning_effort: str = ""):
        import openai
        if not model:
            raise ValueError("LLM_MODEL must be set for LLM_PROVIDER=openai")
        self.openai = openai
        self.client = openai.OpenAI(api_key=api_key or None, base_url=base_url or None)
        self.model = model
        self.name = f"openai:{model}"
        # only sent when set: some OpenAI reasoning models reject tools unless it is "none",
        # while other OpenAI-compatible servers may not know the parameter at all
        self.extra = {"reasoning_effort": reasoning_effort} if reasoning_effort else {}

    def run(self, system, history, user_message, tools, execute):
        specs = {t["name"]: t for t in tools}
        api_tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                       "parameters": t["parameters"]}} for t in tools]
        messages = [{"role": "system", "content": system}, *history, {"role": "user", "content": user_message}]
        for _ in range(MAX_TOOL_ROUNDS):
            calls: dict[int, dict] = {}
            text = ""
            try:
                stream = self.client.chat.completions.create(model=self.model, messages=messages,
                                                             tools=api_tools, stream=True, **self.extra)
                for chunk in stream:
                    if not chunk.choices:
                        continue
                    d = chunk.choices[0].delta
                    if d.content:
                        text += d.content
                        yield {"type": "text", "delta": d.content}
                    for tc in d.tool_calls or []:
                        c = calls.setdefault(tc.index, {"id": "", "name": "", "arguments": ""})
                        c["id"] = tc.id or c["id"]
                        if tc.function:
                            c["name"] += tc.function.name or ""
                            c["arguments"] += tc.function.arguments or ""
            except self.openai.APIError as e:
                log.error("openai-compatible API error: %s", e)
                yield {"type": "error", "message": "LLM error"}
                return
            if not calls:
                return
            ordered = [calls[i] for i in sorted(calls)]
            messages.append({"role": "assistant", "content": text or None, "tool_calls": [
                {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
                for c in ordered]})
            for c in ordered:
                try:
                    args = json.loads(c["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = None
                res, _ = call_tool(specs, execute, c["name"], args)
                yield {"type": "tool", "name": c["name"], "args": args if isinstance(args, dict) else {}, "result": res}
                messages.append({"role": "tool", "tool_call_id": c["id"],
                                 "content": json.dumps(res, ensure_ascii=False, default=str)})
        yield {"type": "error", "message": "too many tool rounds"}


# ----------------------------------------------------------------------------- factory

def get_provider() -> LLMProvider:
    s = get_settings()
    p = s.llm_provider.lower()
    if p == "anthropic":
        return AnthropicProvider(s.llm_model, s.llm_api_key)
    if p == "openai":
        return OpenAIProvider(s.llm_model, s.llm_api_key, s.llm_base_url, s.llm_reasoning_effort)
    if p == "mock":
        from .mock import MockProvider
        return MockProvider()
    raise ValueError(f"unknown LLM_PROVIDER {s.llm_provider!r}")
