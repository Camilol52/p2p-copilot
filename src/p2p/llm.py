"""Minimal client for a local Ollama server (no API keys, no data leaves the machine)."""
from __future__ import annotations

import json
import time
from typing import Any

import httpx

from p2p.config import settings

_client = httpx.Client(base_url=settings.ollama_url, timeout=httpx.Timeout(600.0, connect=5.0))


class LLMError(RuntimeError):
    pass


def chat(messages: list[dict], *, model: str | None = None, tools: list[dict] | None = None,
         schema: dict | None = None, temperature: float = 0.0, think: bool = False,
         num_ctx: int | None = None, max_tokens: int = 2048) -> dict:
    """Returns the assistant message dict (content, optional tool_calls) plus timing/usage under '_meta'."""
    body: dict[str, Any] = {
        "model": model or settings.llm_model,
        "messages": messages,
        "stream": False,
        "think": think,
        "options": {"temperature": temperature, "num_ctx": num_ctx or settings.llm_num_ctx,
                    "num_predict": max_tokens, "seed": 7},
        "keep_alive": "30m",
    }
    if tools:
        body["tools"] = tools
    if schema:
        body["format"] = schema
    t0 = time.perf_counter()
    try:
        r = _client.post("/api/chat", json=body)
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise LLMError(f"Ollama request failed: {e}") from e
    data = r.json()
    msg = data.get("message", {})
    msg["_meta"] = {"model": body["model"], "seconds": round(time.perf_counter() - t0, 2),
                    "prompt_tokens": data.get("prompt_eval_count"), "output_tokens": data.get("eval_count")}
    return msg


def chat_json(messages: list[dict], schema: dict, **kw) -> tuple[dict, dict]:
    """Structured output: the server constrains decoding to `schema`; we still parse defensively."""
    msg = chat(messages, schema=schema, **kw)
    try:
        return json.loads(msg.get("content") or ""), msg["_meta"]
    except json.JSONDecodeError as e:
        raise LLMError(f"Model returned invalid JSON: {e}") from e


def embed(texts: list[str], model: str | None = None, batch: int = 16) -> list[list[float]]:
    out: list[list[float]] = []
    for i in range(0, len(texts), batch):
        r = _client.post("/api/embed", json={"model": model or settings.embed_model, "input": texts[i:i + batch],
                                             "keep_alive": "30m"})
        r.raise_for_status()
        out.extend(r.json()["embeddings"])
    return out


def available_models() -> list[str]:
    r = _client.get("/api/tags")
    r.raise_for_status()
    return [m["name"] for m in r.json().get("models", [])]
