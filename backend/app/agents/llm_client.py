from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.config import get_settings


def _extract_json_block(text: str) -> dict[str, Any] | None:
    if not text:
        return None
    text = text.strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            return None
    return None


def call_free_llm_json(
    system_prompt: str,
    user_prompt: str,
    *,
    tier: str = "fast",  # fast | balanced | pro
    execution_mode: str = "MOCK",
) -> tuple[dict[str, Any] | None, str]:
    """Failover chain: Gemini Free -> Groq Free -> OpenRouter :free -> Ollama local -> None (deterministic mock fallback)."""
    if execution_mode == "MOCK":
        return None, "deterministic_mock"

    s = get_settings()

    # 1. Google AI Studio — Gemini Free Tier
    if s.gemini_api_key:
        model = s.gemini_model_fast if tier == "fast" else (s.gemini_model_pro if tier == "pro" else s.gemini_model_balanced)
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            payload = {
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"parts": [{"text": user_prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3},
            }
            with httpx.Client(timeout=20.0) as client:
                r = client.post(url, params={"key": s.gemini_api_key}, json=payload)
                if r.status_code == 200:
                    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                    parsed = _extract_json_block(txt)
                    if parsed is not None:
                        return parsed, f"gemini:{model}"
                # Automatic fallback to fast Gemini 3.5 Flash-Lite if Pro/Flash spikes 503
                if model != "gemini-3.5-flash-lite":
                    r2 = client.post(
                        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent",
                        params={"key": s.gemini_api_key},
                        json=payload,
                    )
                    if r2.status_code == 200:
                        txt = r2.json()["candidates"][0]["content"]["parts"][0]["text"]
                        parsed = _extract_json_block(txt)
                        if parsed is not None:
                            return parsed, "gemini:gemini-3.5-flash-lite"
        except Exception:
            pass

    # 2. Groq Free Tier
    if s.groq_api_key:
        try:
            with httpx.Client(timeout=20.0) as client:
                r = client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {s.groq_api_key}"},
                    json={
                        "model": s.groq_model,
                        "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
                        "response_format": {"type": "json_object"},
                        "temperature": 0.3,
                    },
                )
                if r.status_code == 200:
                    parsed = _extract_json_block(r.json()["choices"][0]["message"]["content"])
                    if parsed is not None:
                        return parsed, f"groq:{s.groq_model}"
        except Exception:
            pass

    # 3. OpenRouter :free models
    if s.openrouter_api_key:
        try:
            with httpx.Client(timeout=25.0) as client:
                r = client.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={"Authorization": f"Bearer {s.openrouter_api_key}"},
                    json={
                        "model": s.openrouter_model,
                        "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
                        "temperature": 0.3,
                    },
                )
                if r.status_code == 200:
                    parsed = _extract_json_block(r.json()["choices"][0]["message"]["content"])
                    if parsed is not None:
                        return parsed, f"openrouter:{s.openrouter_model}"
        except Exception:
            pass

    # 4. Local Ollama ($0 offline)
    if s.ollama_base_url:
        try:
            with httpx.Client(timeout=25.0) as client:
                r = client.post(
                    f"{s.ollama_base_url.rstrip('/')}/api/chat",
                    json={
                        "model": "llama3.2",
                        "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
                        "format": "json",
                        "stream": False,
                    },
                )
                if r.status_code == 200:
                    parsed = _extract_json_block(r.json()["message"]["content"])
                    if parsed is not None:
                        return parsed, "ollama:llama3.2"
        except Exception:
            pass

    return None, "deterministic_fallback"
