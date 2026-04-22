"""LLM client wrapper.

Primary: Ollama (local) with gemma4:e4b model.
Fallback: Claude API (Anthropic) when Ollama is unavailable.

All LLM calls in the project go through this module.
"""

import os
import time
from typing import Any

import httpx

from ib_invest_agent.utils.logger import get_logger

log = get_logger(__name__)

OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
DEFAULT_MODEL = os.environ.get("LLM_MODEL", "gemma4:e4b")

_claude_client = None


def _get_claude_client():
    global _claude_client
    if _claude_client is None:
        import anthropic  # pip: anthropic
        _claude_client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    return _claude_client


def chat(
    prompt: str,
    system: str = "",
    model: str = DEFAULT_MODEL,
    temperature: float = 0.0,
    json_mode: bool = False,
    agent_name: str = "unknown",
) -> str:
    """Single LLM call. Returns response text.

    Tries Ollama first, falls back to Claude API on failure.
    Logs token usage and duration for every call.
    """
    start = time.monotonic()
    try:
        response = _call_ollama(prompt, system, model, temperature, json_mode)
        elapsed = int((time.monotonic() - start) * 1000)
        log.info(
            "llm.call",
            agent=agent_name,
            model=model,
            input_tokens=response.get("input_tokens"),
            output_tokens=response.get("output_tokens"),
            duration_ms=elapsed,
        )
        return response["text"]
    except Exception as e:
        log.warning("llm.error", agent=agent_name, model=model, error=str(e))
        log.info("llm.fallback", agent=agent_name, from_model=model, to_model="claude")
        return _call_claude_fallback(prompt, system, temperature, json_mode, agent_name, start)


def _call_ollama(
    prompt: str,
    system: str,
    model: str,
    temperature: float,
    json_mode: bool,
) -> dict[str, Any]:
    """Call Ollama's /api/chat endpoint."""
    messages: list[dict] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": False,
        "options": {"temperature": temperature},
    }
    if json_mode:
        payload["format"] = "json"

    resp = httpx.post(
        f"{OLLAMA_BASE_URL}/api/chat",
        json=payload,
        timeout=180.0,  # local inference can be slow
    )
    resp.raise_for_status()
    data = resp.json()
    return {
        "text": data["message"]["content"],
        "input_tokens": data.get("prompt_eval_count"),
        "output_tokens": data.get("eval_count"),
    }


def _call_claude_fallback(
    prompt: str,
    system: str,
    temperature: float,
    json_mode: bool,
    agent_name: str,
    start: float,
) -> str:
    """Fallback to Claude API when Ollama is unavailable."""
    client = _get_claude_client()
    if json_mode:
        prompt = prompt + "\n\nRespond with valid JSON only."

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        temperature=temperature,
        system=system or "You are a helpful financial analysis assistant.",
        messages=[{"role": "user", "content": prompt}],
    )
    elapsed = int((time.monotonic() - start) * 1000)
    log.info(
        "llm.call",
        agent=agent_name,
        model="claude-sonnet-4-6 (fallback)",
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
        duration_ms=elapsed,
    )
    return response.content[0].text
