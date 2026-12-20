"""Swappable LLM provider: ollama (local) | gemini (Render / cloud free tier)."""

from __future__ import annotations

import asyncio
import base64
import json
import re
import uuid
from dataclasses import dataclass
from typing import Any, Union

import httpx

import config


@dataclass
class FinalAnswer:
    text: str


@dataclass
class ToolCall:
    name: str
    arguments: dict[str, Any]
    call_id: str | None = None


class LLMProviderError(Exception):
    """Raised when a cloud LLM returns quota or availability errors."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


ToolResponse = Union[FinalAnswer, ToolCall]

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"


class LLMProvider:
    async def complete(self, system: str, user: str, json_mode: bool = False) -> str:
        raise NotImplementedError

    async def complete_pdf(self, data: bytes) -> str:
        return ""

    async def complete_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict],
    ) -> ToolResponse:
        raise NotImplementedError


def _parse_json_tool_fallback(text: str) -> ToolResponse | None:
    """Parse Ollama / plain-text JSON tool responses."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    if data.get("type") == "tool_call":
        return ToolCall(
            name=data.get("name", ""),
            arguments=data.get("arguments") or {},
            call_id=data.get("call_id"),
        )
    if data.get("type") == "final":
        return FinalAnswer(text=data.get("text", ""))
    if "name" in data and "arguments" in data:
        return ToolCall(name=data["name"], arguments=data.get("arguments") or {})
    return None


def _parse_openai_message(msg: dict) -> ToolResponse:
    tool_calls = msg.get("tool_calls") or []
    if tool_calls:
        tc = tool_calls[0]
        fn = tc.get("function", {})
        args_raw = fn.get("arguments", "{}")
        try:
            args = json.loads(args_raw) if isinstance(args_raw, str) else (args_raw or {})
        except json.JSONDecodeError:
            args = {}
        return ToolCall(
            name=fn.get("name", ""),
            arguments=args,
            call_id=tc.get("id") or str(uuid.uuid4()),
        )
    content = msg.get("content") or ""
    parsed = _parse_json_tool_fallback(content)
    return parsed or FinalAnswer(text=content)


def _openai_tools_to_gemini(tools: list[dict]) -> list[dict]:
    decls: list[dict] = []
    for tool in tools:
        fn = tool.get("function", {})
        decls.append({
            "name": fn.get("name", ""),
            "description": fn.get("description", ""),
            "parameters": fn.get("parameters") or {"type": "object", "properties": {}},
        })
    return [{"functionDeclarations": decls}] if decls else []


def _messages_to_gemini_contents(messages: list[dict[str, Any]]) -> tuple[str, list[dict]]:
    system = ""
    contents: list[dict] = []
    for message in messages:
        role = message.get("role")
        content = message.get("content", "")
        if role == "system":
            system = content if isinstance(content, str) else str(content)
        elif role == "user":
            if content:
                contents.append({"role": "user", "parts": [{"text": str(content)}]})
        elif role == "assistant":
            parts: list[dict] = []
            if content:
                parts.append({"text": str(content)})
            for tc in message.get("tool_calls") or []:
                fn = tc.get("function", {})
                args_raw = fn.get("arguments", "{}")
                try:
                    args = json.loads(args_raw) if isinstance(args_raw, str) else (args_raw or {})
                except json.JSONDecodeError:
                    args = {}
                parts.append({"functionCall": {"name": fn.get("name", ""), "args": args}})
            if parts:
                contents.append({"role": "model", "parts": parts})
        elif role == "tool":
            tool_name = message.get("name", "tool")
            response_payload: Any = content
            if isinstance(response_payload, str):
                try:
                    response_payload = json.loads(response_payload)
                except json.JSONDecodeError:
                    response_payload = {"result": response_payload}
            contents.append({
                "role": "user",
                "parts": [{"functionResponse": {"name": tool_name, "response": response_payload}}],
            })
    return system, contents


def _gemini_error_payload(response: httpx.Response) -> tuple[str, str]:
    message = "Gemini API request failed."
    status = ""
    try:
        err = response.json().get("error", {})
        message = err.get("message") or message
        status = str(err.get("status") or "")
    except Exception:
        pass
    return message, status


def _gemini_model_unavailable(response: httpx.Response) -> bool:
    message, status = _gemini_error_payload(response)
    blob = f"{message} {status}".lower()
    if response.status_code in (404, 400, 403) and any(
        h in blob
        for h in ("no longer available", "not found", "not supported", "is not available")
    ):
        return True
    return False


def _gemini_retryable(response: httpx.Response) -> bool:
    if response.status_code in (429, 500, 503):
        return True
    message, status = _gemini_error_payload(response)
    blob = f"{message} {status}".lower()
    hints = ("high demand", "overloaded", "unavailable", "try again later", "capacity", "resource_exhausted")
    return any(h in blob for h in hints)


def _raise_gemini_error(response: httpx.Response) -> None:
    if response.is_success:
        return
    message, status = _gemini_error_payload(response)
    status_code = 502
    if response.status_code == 429 or status == "RESOURCE_EXHAUSTED":
        status_code = 429
        if "limit: 0" in message:
            message = (
                "Gemini API quota is unavailable for this project (limit: 0). "
                "Enable the Generative Language API in Google Cloud, confirm billing/free tier "
                "for your API key, or wait and retry."
            )
        else:
            message = (
                "Gemini free-tier limit reached. Wait a minute and try again, "
                "or check your remaining Peggy hourly quota."
            )
    elif _gemini_retryable(response):
        message = (
            "Gemini is at capacity. Peggy retried other Flash models. "
            "Wait a minute and try again, or set your own key in Peggy AI settings."
        )
    raise LLMProviderError(message, status_code=status_code)


async def _gemini_post(api_key: str, body: dict[str, Any]) -> httpx.Response:
    last: httpx.Response | None = None
    async with httpx.AsyncClient(timeout=120) as client:
        for model in config.gemini_model_candidates():
            url = f"{GEMINI_API_BASE}/models/{model}:generateContent?key={api_key}"
            for attempt in range(3):
                response = await client.post(url, json=body)
                if response.is_success:
                    return response
                last = response
                if _gemini_model_unavailable(response):
                    break
                if not _gemini_retryable(response):
                    _raise_gemini_error(response)
                await asyncio.sleep(1.2 * (attempt + 1))
    if last is not None:
        _raise_gemini_error(last)
    raise LLMProviderError("Gemini API request failed.", status_code=502)


def _parse_gemini_response(data: dict) -> ToolResponse:
    candidates = data.get("candidates") or []
    if not candidates:
        return FinalAnswer(text="No response from Gemini.")
    parts = candidates[0].get("content", {}).get("parts") or []
    for part in parts:
        if "functionCall" in part:
            fc = part["functionCall"]
            return ToolCall(
                name=fc.get("name", ""),
                arguments=fc.get("args") or {},
                call_id=str(uuid.uuid4()),
            )
    text = "".join(part.get("text", "") for part in parts if "text" in part)
    parsed = _parse_json_tool_fallback(text)
    return parsed or FinalAnswer(text=text)


class GeminiProvider(LLMProvider):
    def __init__(self, api_key: str | None = None):
        self._api_key = api_key or config.GEMINI_API_KEY

    def _url(self) -> str:
        model = config.normalize_gemini_model(config.GEMINI_MODEL)
        return f"{GEMINI_API_BASE}/models/{model}:generateContent?key={self._api_key}"

    async def complete(self, system: str, user: str, json_mode: bool = False) -> str:
        if not self._api_key:
            return _fallback_response(system, user, json_mode)
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0.3},
        }
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        response = await _gemini_post(self._api_key, body)
        return _parse_gemini_response(response.json()).text

    async def complete_pdf(self, data: bytes) -> str:
        if not self._api_key or not data or len(data) > 15_000_000:
            return ""
        body: dict[str, Any] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "inline_data": {
                                "mime_type": "application/pdf",
                                "data": base64.b64encode(data).decode("ascii"),
                            }
                        },
                        {
                            "text": (
                                "Extract all readable text from this PDF. "
                                "Return plain text only, preserving headings and paragraphs."
                            )
                        },
                    ],
                }
            ],
            "generationConfig": {"temperature": 0},
        }
        response = await _gemini_post(self._api_key, body)
        return (_parse_gemini_response(response.json()).text or "").strip()

    async def complete_with_tools(self, messages: list[dict], tools: list[dict]) -> ToolResponse:
        if not self._api_key:
            return FinalAnswer(text=_fallback_response("", messages[-1].get("content", ""), False))
        system, contents = _messages_to_gemini_contents(messages)
        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": 0.3},
        }
        gemini_tools = _openai_tools_to_gemini(tools)
        if gemini_tools:
            body["tools"] = gemini_tools
            body["toolConfig"] = {"functionCallingConfig": {"mode": "AUTO"}}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        response = await _gemini_post(self._api_key, body)
        return _parse_gemini_response(response.json())


class OllamaProvider(LLMProvider):
    async def complete(self, system: str, user: str, json_mode: bool = False) -> str:
        async with httpx.AsyncClient(timeout=300) as client:
            try:
                r = await client.post(
                    f"{config.OLLAMA_URL.rstrip('/')}/v1/chat/completions",
                    json={
                        "model": config.OLLAMA_MODEL,
                        "messages": [
                            {"role": "system", "content": system},
                            {"role": "user", "content": user},
                        ],
                        "temperature": 0.3,
                    },
                )
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"]
            except Exception:
                return _fallback_response(system, user, json_mode)

    async def complete_with_tools(self, messages: list[dict], tools: list[dict]) -> ToolResponse:
        body = {
            "model": config.OLLAMA_MODEL,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": 0.3,
        }
        async with httpx.AsyncClient(timeout=300) as client:
            try:
                r = await client.post(
                    f"{config.OLLAMA_URL.rstrip('/')}/v1/chat/completions",
                    json=body,
                )
                r.raise_for_status()
                msg = r.json()["choices"][0]["message"]
                parsed = _parse_openai_message(msg)
                if isinstance(parsed, ToolCall) or (isinstance(parsed, FinalAnswer) and parsed.text):
                    return parsed
            except Exception:
                pass
        system = next((m["content"] for m in messages if m.get("role") == "system"), "")
        tool_desc = json.dumps([t["function"] for t in tools])
        user_parts = [m.get("content", "") for m in messages if m.get("role") in ("user", "assistant", "tool")]
        prompt = (
            f"Tools:\n{tool_desc}\n\n"
            'Reply JSON only: {"type":"final","text":"..."} or {"type":"tool_call","name":"...","arguments":{}}\n\n'
            f"{chr(10).join(str(p) for p in user_parts[-6:])}"
        )
        raw = await self.complete(system, prompt)
        parsed = _parse_json_tool_fallback(raw)
        return parsed or FinalAnswer(text=raw)


def _fallback_response(system: str, user: str, json_mode: bool) -> str:
    """Template response when no LLM API is configured (local dev)."""
    if json_mode:
        return json.dumps({
            "gaps": [{
                "topic": "Sample gap (configure LLM for real analysis)",
                "status": "understudied",
                "evidence_for": "Retrieved corpus excerpts support further investigation.",
                "evidence_against": "Limited direct comparisons in ingested papers.",
                "suggested_study": "Prospective cohort with matched controls.",
            }],
            "summary": "Configure LLM: run Ollama locally or set GEMINI_API_KEY on Render.",
        })
    return (
        "Peggy could not reach a configured LLM. For local dev: run Ollama (LLM_PROVIDER=ollama). "
        "On Render: set GEMINI_API_KEY from Google AI Studio. "
        f"Your question was: {user[:200]}"
    )


class PolicyWrappedProvider(LLMProvider):
    def __init__(self, inner: LLMProvider):
        self._inner = inner

    async def complete(self, system: str, user: str, json_mode: bool = False) -> str:
        from core.ai_event_log import record_blocked_llm, record_llm_event
        from core.limits import enforce_daily_llm_tokens
        from core.safety.policy import PolicyDenied, assert_llm_allowed, policy_user_id

        chars = len(system) + len(user)
        try:
            assert_llm_allowed()
        except PolicyDenied:
            await record_blocked_llm(action="complete", char_count=chars)
            raise
        await enforce_daily_llm_tokens(policy_user_id(), max(1, chars // 4))
        out = await self._inner.complete(system, user, json_mode)
        model = getattr(self._inner, "_model", None) or type(self._inner).__name__
        await record_llm_event(char_count=chars, model=str(model))
        return out

    async def complete_with_tools(self, messages: list[dict], tools: list[dict]) -> ToolResponse:
        from core.safety.policy import assert_llm_allowed

        assert_llm_allowed()
        from core.limits import enforce_daily_llm_tokens
        from core.safety.policy import policy_user_id

        n = sum(len(str(m.get("content") or "")) for m in messages if isinstance(m, dict))
        await enforce_daily_llm_tokens(policy_user_id(), max(1, n // 4))
        return await self._inner.complete_with_tools(messages, tools)


class OpenAICompatibleProvider(LLMProvider):
    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        extra_headers: dict[str, str] | None = None,
    ):
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._extra_headers = extra_headers or {}

    def _headers(self) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            **self._extra_headers,
        }
        return headers

    async def complete(self, system: str, user: str, json_mode: bool = False) -> str:
        if not self._api_key:
            return _fallback_response(system, user, json_mode)
        body: dict[str, Any] = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.3,
            "store": False,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                f"{self._base_url}/chat/completions",
                headers=self._headers(),
                json=body,
            )
            if not response.is_success:
                raise LLMProviderError(response.text[:400], status_code=response.status_code)
            return response.json()["choices"][0]["message"]["content"]

    async def complete_with_tools(self, messages: list[dict], tools: list[dict]) -> ToolResponse:
        body: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": 0.3,
            "store": False,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                f"{self._base_url}/chat/completions",
                headers=self._headers(),
                json=body,
            )
            if not response.is_success:
                raise LLMProviderError(response.text[:400], status_code=response.status_code)
            msg = response.json()["choices"][0]["message"]
            return _parse_openai_message(msg)


class ClaudeProvider(LLMProvider):
    def __init__(self, api_key: str):
        self._api_key = api_key

    async def complete(self, system: str, user: str, json_mode: bool = False) -> str:
        if not self._api_key:
            return _fallback_response(system, user, json_mode)
        body: dict[str, Any] = {
            "model": config.CLAUDE_MODEL,
            "max_tokens": 2048,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": self._api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json=body,
            )
            if not response.is_success:
                raise LLMProviderError(response.text[:400], status_code=response.status_code)
            parts = response.json().get("content") or []
            return "".join(p.get("text", "") for p in parts if p.get("type") == "text")

    async def complete_with_tools(self, messages: list[dict], tools: list[dict]) -> ToolResponse:
        system = next((m.get("content") or "" for m in messages if m.get("role") == "system"), "")
        user_parts = [str(m.get("content") or "") for m in messages if m.get("role") in ("user", "assistant", "tool")]
        tool_desc = json.dumps([t.get("function") for t in tools])
        prompt = (
            f"Tools:\n{tool_desc}\n\n"
            'Reply JSON only: {"type":"final","text":"..."} or {"type":"tool_call","name":"...","arguments":{}}\n\n'
            f"{chr(10).join(user_parts[-6:])}"
        )
        raw = await self.complete(system, prompt)
        parsed = _parse_json_tool_fallback(raw)
        return parsed or FinalAnswer(text=raw)


def _user_provider(provider: str, api_key: str) -> LLMProvider:
    if provider == "claude":
        return ClaudeProvider(api_key)
    if provider == "chatgpt":
        return OpenAICompatibleProvider(api_key, "https://api.openai.com/v1", config.CHATGPT_MODEL)
    if provider == "groq":
        return OpenAICompatibleProvider(api_key, "https://api.groq.com/openai/v1", config.GROQ_MODEL)
    if provider == "openrouter":
        return OpenAICompatibleProvider(
            api_key,
            "https://openrouter.ai/api/v1",
            config.OPENROUTER_MODEL,
            extra_headers={"HTTP-Referer": "https://peggy-ra.vercel.app", "X-Title": "Peggy"},
        )
    return GeminiProvider(api_key=api_key)


def _platform_provider() -> LLMProvider:
    providers = {
        "ollama": OllamaProvider,
        "gemini": GeminiProvider,
    }
    cls = providers.get(config.LLM_PROVIDER, OllamaProvider)
    return cls()


async def get_llm() -> LLMProvider:
    from core.safety.policy import policy_user_id
    from core.store import catalog

    user_id = policy_user_id()
    inner: LLMProvider | None = None
    if user_id:
        try:
            row = await catalog.get_llm_settings(user_id)
        except Exception:
            row = None
        cipher = (row or {}).get("api_key_ciphertext") if row else None
        if cipher:
            try:
                from core.secrets import decrypt_secret

                key = decrypt_secret(cipher)
            except Exception:
                key = ""
            if key:
                inner = _user_provider((row or {}).get("provider") or "gemini", key)
    if inner is None:
        inner = _platform_provider()
    return PolicyWrappedProvider(inner)
