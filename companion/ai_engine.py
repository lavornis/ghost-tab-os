#!/usr/bin/env python3
"""
Ghost-Tab OS v2.0 — Local-First AI Analysis & Structural Organizer
Zero external dependencies (pure Python stdlib).

Supports:
  - Local OpenAI-compatible servers (oMLX, Ollama, LM Studio, llama.cpp, vLLM) — 100% private on-device
  - Cloud APIs when explicitly configured (Google Gemini, OpenAI, Anthropic Claude, Ollama Cloud / OpenRouter)

Privacy guarantees:
  - Raw API keys are stored only in ~/.tab-os/config.json and are ALWAYS masked in HTTP responses.
  - Sensitive query tokens (token, key, auth, code, session, etc.) are scrubbed before any LLM call.
  - Default privacy mode ("metadata") sends only title, domain, folder, tags & short excerpt — never full URLs.
  - Respects `obsidian_exclude_domains` from config.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

import obsidian_sync
import vault

AI_PROVIDERS: dict[str, dict[str, Any]] = {
    "omlx": {
        "id": "omlx",
        "label": "oMLX (Local · Apple Silicon MLX)",
        "protocol": "openai",
        "default_base_url": "http://127.0.0.1:8000/v1",
        "default_model": "",
        "local": True,
        "requires_key": False,
        "recommended_models": ["Qwen4-35B-A3B", "Qwen3-8B", "Gemma-3-12B"],
    },
    "ollama": {
        "id": "ollama",
        "label": "Ollama (Local · OpenAI-compatible)",
        "protocol": "openai",
        "default_base_url": "http://127.0.0.1:11434/v1",
        "default_model": "qwen3:8b",
        "local": True,
        "requires_key": False,
        "recommended_models": ["qwen3:8b", "qwen3:4b", "gemma3:4b", "llama3.2:3b"],
    },
    "lmstudio": {
        "id": "lmstudio",
        "label": "LM Studio (Local · OpenAI-compatible)",
        "protocol": "openai",
        "default_base_url": "http://127.0.0.1:1234/v1",
        "default_model": "",
        "local": True,
        "requires_key": False,
        "recommended_models": ["qwen3-8b", "gemma-3-4b"],
    },
    "openai": {
        "id": "openai",
        "label": "OpenAI API (Cloud)",
        "protocol": "openai",
        "default_base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "local": False,
        "requires_key": True,
        "recommended_models": ["gpt-4o-mini", "gpt-4.1-mini"],
    },
    "gemini": {
        "id": "gemini",
        "label": "Google Gemini API (Cloud)",
        "protocol": "gemini",
        "default_base_url": "https://generativelanguage.googleapis.com/v1beta",
        "default_model": "gemini-2.5-flash",
        "local": False,
        "requires_key": True,
        "recommended_models": ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
    },
    "anthropic": {
        "id": "anthropic",
        "label": "Anthropic Claude API (Cloud)",
        "protocol": "anthropic",
        "default_base_url": "https://api.anthropic.com/v1",
        "default_model": "claude-3-5-haiku-latest",
        "local": False,
        "requires_key": True,
        "recommended_models": ["claude-3-5-haiku-latest", "claude-sonnet-4-20250514"],
    },
    "custom": {
        "id": "custom",
        "label": "Custom / Ollama Cloud / OpenRouter (OpenAI-compatible)",
        "protocol": "openai",
        "default_base_url": "https://openrouter.ai/api/v1",
        "default_model": "",
        "local": False,
        "requires_key": False,
        "recommended_models": [],
    },
}

_THINK_RE = re.compile(r"<think>.*?</think>", re.S | re.I)
_TTS_MODEL_RE = re.compile(r"(tts|whisper|embed|rerank|bge-|e5-|nomic-embed)", re.I)


def is_local_endpoint(base_url: str) -> bool:
    """Returns True if base_url targets localhost / loopback / .local LAN host."""
    try:
        host = (urllib.parse.urlsplit(base_url.strip()).hostname or "").lower()
        return host in ("127.0.0.1", "localhost", "::1", "0.0.0.0") or host.endswith(".local")
    except Exception:
        return False


def _mask_secret(secret: str) -> str:
    s = str(secret or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "••••"
    return f"{s[:3]}••••{s[-4:]}"


def _validate_base_url(url: str, fallback: str) -> str:
    u = str(url or "").strip().rstrip("/")
    if not u:
        return fallback
    parsed = urllib.parse.urlsplit(u)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Base URL must start with http:// or https://")
    return u


def resolve_ai_settings(cfg: dict[str, Any] | None = None, override: dict[str, Any] | None = None) -> dict[str, Any]:
    base = dict(vault.load_config() if cfg is None else cfg)
    ov = override if isinstance(override, dict) else {}

    provider = str(ov.get("ai_provider", base.get("ai_provider") or "omlx")).strip().lower()
    if provider not in AI_PROVIDERS:
        provider = "custom"
    preset = AI_PROVIDERS[provider]

    raw_url = ov.get("ai_base_url") if "ai_base_url" in ov else base.get("ai_base_url")
    base_url = _validate_base_url(str(raw_url or ""), preset["default_base_url"])

    model = str(ov.get("ai_model") if "ai_model" in ov else (base.get("ai_model") or preset["default_model"])).strip()
    if ov.get("clear_api_key"):
        api_key = ""
    elif "ai_api_key" in ov and str(ov.get("ai_api_key") or "").strip():
        api_key = str(ov.get("ai_api_key") or "").strip()
    else:
        api_key = str(base.get("ai_api_key") or "").strip()

    privacy_mode = str(ov.get("ai_privacy_mode", base.get("ai_privacy_mode") or "metadata")).strip().lower()
    if privacy_mode not in ("metadata", "full"):
        privacy_mode = "metadata"

    max_items = max(15, min(200, int(ov.get("ai_max_items", base.get("ai_max_items") or 80))))
    timeout_sec = max(10, min(180, int(ov.get("ai_timeout_sec", base.get("ai_timeout_sec") or 90))))
    enabled = bool(ov.get("ai_enabled", base.get("ai_enabled", False)))

    return {
        "ai_enabled": enabled,
        "ai_provider": provider,
        "protocol": preset["protocol"],
        "ai_base_url": base_url,
        "ai_model": model,
        "ai_api_key": api_key,
        "ai_privacy_mode": privacy_mode,
        "ai_max_items": max_items,
        "ai_timeout_sec": timeout_sec,
        "is_local": is_local_endpoint(base_url),
        "requires_key": bool(preset["requires_key"]),
        "configured": bool(base_url and (not preset["requires_key"] or api_key)),
    }


def get_public_ai_config(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    s = resolve_ai_settings(cfg)
    return {
        "ai_enabled": s["ai_enabled"],
        "ai_provider": s["ai_provider"],
        "protocol": s["protocol"],
        "ai_base_url": s["ai_base_url"],
        "ai_model": s["ai_model"],
        "has_api_key": bool(s["ai_api_key"]),
        "api_key_masked": _mask_secret(s["ai_api_key"]),
        "ai_privacy_mode": s["ai_privacy_mode"],
        "ai_max_items": s["ai_max_items"],
        "ai_timeout_sec": s["ai_timeout_sec"],
        "is_local": s["is_local"],
        "requires_key": s["requires_key"],
        "configured": s["configured"],
        "providers": list(AI_PROVIDERS.values()),
    }


def save_ai_config(payload: dict[str, Any]) -> dict[str, Any]:
    cfg = vault.load_config()
    resolved = resolve_ai_settings(cfg, payload)
    cfg["ai_enabled"] = resolved["ai_enabled"]
    cfg["ai_provider"] = resolved["ai_provider"]
    cfg["ai_base_url"] = resolved["ai_base_url"]
    cfg["ai_model"] = resolved["ai_model"]
    cfg["ai_api_key"] = resolved["ai_api_key"]
    cfg["ai_privacy_mode"] = resolved["ai_privacy_mode"]
    cfg["ai_max_items"] = resolved["ai_max_items"]
    cfg["ai_timeout_sec"] = resolved["ai_timeout_sec"]
    vault.save_config(cfg)
    return get_public_ai_config(cfg)


def _http_json(
    url: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    req_headers = {"Accept": "application/json", "User-Agent": "Ghost-Tab-OS/2.0"}
    if headers:
        req_headers.update(headers)
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req_headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")[:400]
        except Exception:
            pass
        raise RuntimeError(f"HTTP {exc.code}: {body or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Connection failed ({exc.reason})") from exc


def list_models(override: dict[str, Any] | None = None) -> dict[str, Any]:
    s = resolve_ai_settings(override=override)
    proto = s["protocol"]
    base_url = s["ai_base_url"]
    key = s["ai_api_key"]
    preset = AI_PROVIDERS.get(s["ai_provider"], AI_PROVIDERS["custom"])

    if proto == "openai":
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        data = _http_json(f"{base_url}/models", method="GET", headers=headers, timeout=12)
        raw_ids = [
            str(m.get("id") or "").strip()
            for m in (data.get("data") or [])
            if isinstance(m, dict) and m.get("id")
        ]
        chat_models = [m for m in raw_ids if not _TTS_MODEL_RE.search(m)]
        other_models = [m for m in raw_ids if _TTS_MODEL_RE.search(m)]
        models = chat_models + other_models
        return {
            "ok": True,
            "reachable": True,
            "models": models,
            "default_model": s["ai_model"] or (chat_models[0] if chat_models else (models[0] if models else "")),
            "is_local": s["is_local"],
        }

    if proto == "gemini":
        if not key:
            return {
                "ok": True,
                "reachable": False,
                "models": list(preset["recommended_models"]),
                "default_model": s["ai_model"] or preset["default_model"],
                "is_local": False,
            }
        try:
            data = _http_json(f"{base_url}/models", method="GET", headers={"x-goog-api-key": key}, timeout=12)
            models = [
                str(m.get("name", "")).removeprefix("models/")
                for m in (data.get("models") or [])
                if "generateContent" in (m.get("supportedGenerationMethods") or [])
            ]
            models = [m for m in models if "gemini" in m.lower()][:25]
            return {
                "ok": True,
                "reachable": True,
                "models": models or list(preset["recommended_models"]),
                "default_model": s["ai_model"] or (models[0] if models else preset["default_model"]),
                "is_local": False,
            }
        except Exception:
            return {
                "ok": True,
                "reachable": False,
                "models": list(preset["recommended_models"]),
                "default_model": s["ai_model"] or preset["default_model"],
                "is_local": False,
            }

    return {
        "ok": True,
        "reachable": bool(key),
        "models": list(preset["recommended_models"]),
        "default_model": s["ai_model"] or preset["default_model"],
        "is_local": False,
    }


def _call_llm(
    system_prompt: str,
    user_prompt: str,
    s: dict[str, Any],
    max_tokens: int = 1600,
    temperature: float = 0.2,
) -> tuple[str, str]:
    """Calls configured LLM backend and returns (raw_text, model_used)."""
    proto = s["protocol"]
    base_url = s["ai_base_url"]
    key = s["ai_api_key"]
    model = s["ai_model"]
    timeout = s["ai_timeout_sec"]

    if s["requires_key"] and not key:
        raise RuntimeError(f"API-Key erforderlich für {s['ai_provider']}.")

    if proto == "openai":
        if not model:
            discovered = list_models(override=s)
            model = discovered.get("default_model") or ""
        if not model:
            raise RuntimeError("Kein Modell angegeben oder auf dem Server gefunden.")
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        body: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        res = _http_json(f"{base_url}/chat/completions", method="POST", headers=headers, payload=body, timeout=timeout)
        choices = res.get("choices") or []
        if not choices:
            raise RuntimeError("Leere Antwort vom OpenAI-kompatiblen Server.")
        msg = choices[0].get("message") or {}
        content = msg.get("content") or ""
        if isinstance(content, list):
            content = "\n".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
        return str(content).strip(), str(res.get("model") or model)

    if proto == "gemini":
        model = model or "gemini-2.5-flash"
        url = f"{base_url}/models/{urllib.parse.quote(model, safe='')}:generateContent"
        body = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        res = _http_json(url, method="POST", headers={"x-goog-api-key": key}, payload=body, timeout=timeout)
        cands = res.get("candidates") or []
        parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
        text = "\n".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()
        if not text:
            raise RuntimeError("Leere Antwort von Google Gemini.")
        return text, model

    if proto == "anthropic":
        model = model or "claude-3-5-haiku-latest"
        body = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        res = _http_json(
            f"{base_url}/messages",
            method="POST",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
            payload=body,
            timeout=timeout,
        )
        parts = res.get("content") or []
        text = "\n".join(str(p.get("text") or "") for p in parts if isinstance(p, dict) and p.get("type") == "text").strip()
        if not text:
            raise RuntimeError("Leere Antwort von Anthropic Claude.")
        return text, str(res.get("model") or model)

    raise RuntimeError(f"Unbekanntes Protokoll: {proto}")


def _extract_json_object(raw: str) -> dict[str, Any]:
    cleaned = _THINK_RE.sub("", str(raw or "")).strip()
    if "```" in cleaned:
        m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.S | re.I)
        if m:
            cleaned = m.group(1).strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(cleaned[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return {"summary": cleaned[:1200]}


def test_connection(override: dict[str, Any] | None = None) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        s = resolve_ai_settings(override=override)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    models: list[str] = []
    try:
        mres = list_models(override=s)
        models = mres.get("models") or []
        if not s["ai_model"] and mres.get("default_model"):
            s["ai_model"] = mres["default_model"]
    except Exception as exc:
        if s["protocol"] == "openai":
            return {
                "ok": False,
                "reachable": False,
                "is_local": s["is_local"],
                "base_url": s["ai_base_url"],
                "error": f"Server nicht erreichbar: {exc}",
            }

    try:
        reply, used_model = _call_llm(
            "You are a concise health check assistant.",
            "Reply with exactly: OK",
            s,
            max_tokens=24,
            temperature=0.0,
        )
        reply_clean = _THINK_RE.sub("", reply).strip()[:80]
        return {
            "ok": True,
            "reachable": True,
            "is_local": s["is_local"],
            "provider": s["ai_provider"],
            "base_url": s["ai_base_url"],
            "model": used_model,
            "models": models,
            "reply": reply_clean or "OK",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        }
    except Exception as exc:
        return {
            "ok": False,
            "reachable": bool(models),
            "is_local": s["is_local"],
            "provider": s["ai_provider"],
            "base_url": s["ai_base_url"],
            "model": s["ai_model"],
            "models": models,
            "error": str(exc),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        }


def _collect_candidates(
    scope: str = "ghost",
    query: str = "",
    days: int = 30,
    max_items: int = 80,
    extra_tabs: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    cfg = vault.load_config()
    excludes = [d.strip().lower() for d in (cfg.get("obsidian_exclude_domains") or []) if d.strip()]

    def excluded(dom: str) -> bool:
        d = (dom or "").lower()
        return bool(d and any(d == ex or d.endswith("." + ex) for ex in excludes))

    candidates: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    def push(item: dict[str, Any]) -> None:
        url = str(item.get("url") or "").strip()
        if not url or url in seen_urls:
            return
        dom = str(item.get("domain") or vault.extract_domain(url)).lower()
        if excluded(dom):
            return
        seen_urls.add(url)
        candidates.append(
            {
                "id": str(item.get("id") or ""),
                "numericId": item.get("numericId"),
                "source": str(item.get("source") or "local"),
                "title": str(item.get("title") or dom or url)[:140],
                "url": obsidian_sync.sanitize_url_for_markdown(url),
                "domain": dom,
                "folder": str(item.get("folder") or item.get("workspaceName") or "")[:60],
                "tags": item.get("tags") if isinstance(item.get("tags"), list) else [x for x in str(item.get("tags") or "").split() if x],
                "excerpt": str(item.get("excerpt") or item.get("notes") or "").replace("\n", " ").strip()[:140],
                "frozenAt": int(item.get("frozenAt") or item.get("frozen_at") or 0),
                "pinned": bool(item.get("pinned", False)),
            }
        )

    cutoff_ms = (int(time.time()) - days * 86400) * 1000 if days > 0 else 0
    if isinstance(extra_tabs, list):
        q_tokens = [tok.lower() for tok in re.findall(r"[A-Za-z0-9ÄÖÜäöüß]{2,}", query or "")]

        def score_local(it: dict[str, Any]) -> tuple[int, int]:
            hay = " ".join(
                [
                    str(it.get("title") or ""),
                    str(it.get("domain") or ""),
                    str(it.get("workspaceName") or it.get("folder") or ""),
                    str(it.get("notes") or ""),
                    str(it.get("excerpt") or ""),
                    " ".join(it.get("tags") or []) if isinstance(it.get("tags"), list) else str(it.get("tags") or ""),
                ]
            ).lower()
            hits = sum(1 for tok in q_tokens if tok in hay)
            ts = int(it.get("frozenAt") or it.get("lastAccessed") or 0)
            return (hits * 10 + (2 if it.get("pinned") else 0), ts)

        filtered_local = []
        for it in extra_tabs:
            if not isinstance(it, dict):
                continue
            ts = int(it.get("frozenAt") or 0)
            if scope != "live" and cutoff_ms > 0 and ts > 0 and ts < cutoff_ms and not it.get("pinned"):
                continue
            filtered_local.append(it)
        filtered_local.sort(key=score_local, reverse=True)
        for it in filtered_local[:max_items]:
            push({**it, "source": "live" if scope == "live" else str(it.get("source") or "local")})

    if scope != "live" and len(candidates) < max_items:
        remaining = max_items - len(candidates)
        kind = "all" if scope == "all" else ("bookmark" if scope == "bookmarks" else "ghost_tab")
        if query and query.strip():
            hits, _ = vault.search_items(query.strip(), kind=kind, limit=min(remaining, max_items))
            for r in hits:
                push(
                    {
                        "id": f"cmp_{r['id']}",
                        "numericId": r["id"],
                        "source": "companion",
                        "title": r.get("title"),
                        "url": r.get("url"),
                        "domain": r.get("domain"),
                        "folder": r.get("folder"),
                        "tags": r.get("tags"),
                        "excerpt": r.get("notes") or r.get("excerpt"),
                        "frozenAt": (r.get("frozen_at") or 0) * 1000,
                        "pinned": bool(r.get("pinned")),
                    }
                )
        if len(candidates) < max_items:
            conn = vault.get_conn()
            cutoff_s = int(time.time()) - days * 86400 if days > 0 else 0
            sql = (
                "SELECT id, title, url, domain, folder, tags, excerpt, notes, frozen_at, pinned "
                "FROM items WHERE status != 'trashed' "
            )
            params: list[Any] = []
            if kind != "all":
                sql += "AND kind = ? "
                params.append(kind)
            if cutoff_s > 0:
                sql += "AND (frozen_at >= ? OR pinned = 1) "
                params.append(cutoff_s)
            sql += "ORDER BY pinned DESC, frozen_at DESC LIMIT ?"
            params.append(max_items * 2)
            rows = conn.execute(sql, params).fetchall()
            conn.close()
            for r in rows:
                if len(candidates) >= max_items:
                    break
                push(
                    {
                        "id": f"cmp_{r['id']}",
                        "numericId": r["id"],
                        "source": "companion",
                        "title": r["title"],
                        "url": r["url"],
                        "domain": r["domain"],
                        "folder": r["folder"],
                        "tags": r["tags"],
                        "excerpt": r["notes"] or r["excerpt"],
                        "frozenAt": (r["frozen_at"] or 0) * 1000,
                        "pinned": bool(r["pinned"]),
                    }
                )

    return candidates[:max_items]


def _serialize_candidates_for_llm(candidates: list[dict[str, Any]], privacy_mode: str) -> str:
    compact = []
    for idx, c in enumerate(candidates, start=1):
        row: dict[str, Any] = {
            "i": idx,
            "t": c["title"][:100],
            "d": c["domain"],
        }
        if c["folder"]:
            row["f"] = c["folder"][:40]
        if c["tags"]:
            row["g"] = c["tags"][:5]
        if c["excerpt"]:
            row["x"] = c["excerpt"][:100]
        if privacy_mode == "full":
            row["u"] = c["url"][:150]
        compact.append(row)
    return json.dumps(compact, ensure_ascii=False)


def analyze_tabs(
    query: str,
    scope: str = "ghost",
    days: int = 30,
    max_items: int | None = None,
    extra_tabs: list[dict[str, Any]] | None = None,
    lang: str = "de",
) -> dict[str, Any]:
    t0 = time.perf_counter()
    s = resolve_ai_settings()
    if not query or not query.strip():
        return {"ok": False, "error": "Bitte gib eine Frage oder Analyse-Aufgabe ein."}
    if not s["configured"]:
        return {"ok": False, "error": "KI-Anbieter noch nicht konfiguriert (Einstellungen → KI-Anbindung)."}

    limit = max(15, min(200, int(max_items or s["ai_max_items"])))
    candidates = _collect_candidates(scope=scope, query=query, days=days, max_items=limit, extra_tabs=extra_tabs)
    if not candidates:
        return {
            "ok": True,
            "summary": "Keine passenden Tabs im gewählten Bereich gefunden." if lang == "de" else "No matching tabs in selected scope.",
            "matches": [],
            "matched_ids": [],
            "suggested_actions": [],
            "suggested_workspace": "",
            "total_candidates": 0,
            "model": s["ai_model"],
            "is_local": s["is_local"],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    lang_hint = "Antworte ausschließlich auf Deutsch." if lang == "de" else "Reply exclusively in English."
    sys_prompt = (
        "You are Ghost-Tab OS AI, a precise personal browser tab analyst. "
        f"{lang_hint} "
        "Return ONLY valid JSON matching this schema (no markdown prose outside JSON): "
        '{"summary":"2-4 concise sentences answering the user request",'
        '"matched":[{"i":1,"reason":"short reason","topic":"short label"}],'
        '"suggested_workspace":"short workspace name if grouping makes sense",'
        '"suggested_actions":["short concrete next step"]}. '
        "Only reference valid integer indices `i` from the provided tab list."
    )
    user_prompt = (
        f"User request: {query.strip()}\n\n"
        f"Tabs ({len(candidates)} candidates, keys: i=index, t=title, d=domain, f=folder, g=tags, x=excerpt):\n"
        f"{_serialize_candidates_for_llm(candidates, s['ai_privacy_mode'])}"
    )

    raw, used_model = _call_llm(sys_prompt, user_prompt, s, max_tokens=1600, temperature=0.2)
    parsed = _extract_json_object(raw)

    by_idx = {idx: item for idx, item in enumerate(candidates, start=1)}
    matches = []
    seen_match_ids: set[str] = set()
    for entry in parsed.get("matched") or []:
        if isinstance(entry, int):
            idx, reason, topic = entry, "", ""
        elif isinstance(entry, dict):
            try:
                idx = int(entry.get("i"))
            except Exception:
                continue
            reason = str(entry.get("reason") or "")[:180]
            topic = str(entry.get("topic") or "")[:40]
        else:
            continue
        item = by_idx.get(idx)
        if not item or item["id"] in seen_match_ids:
            continue
        seen_match_ids.add(item["id"])
        matches.append({**item, "reason": reason, "topic": topic})

    return {
        "ok": True,
        "summary": str(parsed.get("summary") or "").strip(),
        "matches": matches,
        "matched_ids": [m["id"] for m in matches],
        "suggested_workspace": str(parsed.get("suggested_workspace") or "").strip()[:60],
        "suggested_actions": [str(a).strip()[:140] for a in (parsed.get("suggested_actions") or []) if str(a).strip()][:5],
        "total_candidates": len(candidates),
        "model": used_model,
        "is_local": s["is_local"],
        "privacy_mode": s["ai_privacy_mode"],
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
    }


def organize_tabs(
    scope: str = "ghost",
    days: int = 30,
    max_items: int | None = None,
    extra_tabs: list[dict[str, Any]] | None = None,
    lang: str = "de",
    instruction: str = "",
) -> dict[str, Any]:
    t0 = time.perf_counter()
    s = resolve_ai_settings()
    if not s["configured"]:
        return {"ok": False, "error": "KI-Anbieter noch nicht konfiguriert (Einstellungen → KI-Anbindung)."}

    limit = max(15, min(200, int(max_items or s["ai_max_items"])))
    candidates = _collect_candidates(scope=scope, query=instruction, days=days, max_items=limit, extra_tabs=extra_tabs)
    if not candidates:
        return {
            "ok": True,
            "summary": "Keine Tabs zum Strukturieren vorhanden." if lang == "de" else "No tabs to organize.",
            "clusters": [],
            "cleanup": [],
            "cleanup_reason": "",
            "total_candidates": 0,
            "model": s["ai_model"],
            "is_local": s["is_local"],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    lang_hint = "Antworte ausschließlich auf Deutsch." if lang == "de" else "Reply exclusively in English."
    sys_prompt = (
        "You are Ghost-Tab OS Structural Organizer. "
        f"{lang_hint} "
        "Group the provided browser tabs into 3 to 10 clear, practical thematic Workspaces with 1-3 short lowercase tags each. "
        "Also optionally flag obviously temporary/search/obsolete tabs in `cleanup_indices`. "
        "Return ONLY valid JSON matching this schema: "
        '{"summary":"Brief overview of the proposed structure",'
        '"clusters":[{"name":"Clear Workspace Name","tags":["tag1","tag2"],"rationale":"1 short sentence","indices":[1,2,3]}],'
        '"cleanup_indices":[4,9],"cleanup_reason":"Why these can likely be closed or archived"}. '
        "Every index must come from the provided list; do not invent indices."
    )
    extra_note = f"\nAdditional user preference: {instruction.strip()}\n" if instruction.strip() else ""
    user_prompt = (
        f"Organize these {len(candidates)} browser tabs into clean workspaces.{extra_note}\n"
        f"Tabs:\n{_serialize_candidates_for_llm(candidates, s['ai_privacy_mode'])}"
    )

    raw, used_model = _call_llm(sys_prompt, user_prompt, s, max_tokens=2000, temperature=0.2)
    parsed = _extract_json_object(raw)

    by_idx = {idx: item for idx, item in enumerate(candidates, start=1)}
    clusters = []
    assigned_ids: set[str] = set()
    for cl in parsed.get("clusters") or []:
        if not isinstance(cl, dict):
            continue
        name = str(cl.get("name") or "").strip()[:60]
        if not name:
            continue
        tags = [
            re.sub(r"[^a-z0-9äöüß_-]", "", str(tg).strip().lower().lstrip("#"))
            for tg in (cl.get("tags") or [])
        ]
        tags = [tg for tg in tags if tg][:4]
        items = []
        for raw_idx in cl.get("indices") or []:
            try:
                idx = int(raw_idx)
            except Exception:
                continue
            it = by_idx.get(idx)
            if not it or it["id"] in assigned_ids:
                continue
            assigned_ids.add(it["id"])
            items.append(it)
        if items:
            clusters.append(
                {
                    "name": name,
                    "tags": tags,
                    "rationale": str(cl.get("rationale") or "").strip()[:180],
                    "items": items,
                    "ids": [x["id"] for x in items],
                    "count": len(items),
                }
            )

    cleanup = []
    seen_cln: set[str] = set()
    for raw_idx in parsed.get("cleanup_indices") or []:
        try:
            idx = int(raw_idx)
        except Exception:
            continue
        it = by_idx.get(idx)
        if it and it["id"] not in seen_cln:
            seen_cln.add(it["id"])
            cleanup.append(it)

    return {
        "ok": True,
        "summary": str(parsed.get("summary") or "").strip(),
        "clusters": clusters,
        "cleanup": cleanup,
        "cleanup_ids": [c["id"] for c in cleanup],
        "cleanup_reason": str(parsed.get("cleanup_reason") or "").strip()[:220],
        "total_candidates": len(candidates),
        "model": used_model,
        "is_local": s["is_local"],
        "privacy_mode": s["ai_privacy_mode"],
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
    }


def apply_companion_organization(clusters: list[dict[str, Any]]) -> dict[str, Any]:
    """Applies workspace folder + tags to Companion SQLite items (`cmp_<id>` or numeric IDs)."""
    if not isinstance(clusters, list) or not clusters:
        return {"ok": True, "updated": 0}
    conn = vault.get_conn()
    updated = 0
    with conn:
        for cl in clusters:
            if not isinstance(cl, dict):
                continue
            name = str(cl.get("name") or "").strip()[:80]
            new_tags = [
                re.sub(r"[^a-z0-9äöüß_-]", "", str(tg).strip().lower().lstrip("#"))
                for tg in (cl.get("tags") or [])
            ]
            new_tags = [tg for tg in new_tags if tg]
            if not name:
                continue
            for raw_id in cl.get("ids") or []:
                sid = str(raw_id or "")
                num_str = sid[4:] if sid.startswith("cmp_") else sid
                if not num_str.isdigit():
                    continue
                iid = int(num_str)
                row = conn.execute("SELECT tags FROM items WHERE id = ?", (iid,)).fetchone()
                if not row:
                    continue
                existing = [x for x in str(row["tags"] or "").split() if x]
                merged_tags = " ".join(dict.fromkeys(existing + new_tags))
                conn.execute(
                    "UPDATE items SET folder = ?, tags = ? WHERE id = ?",
                    (name, merged_tags, iid),
                )
                updated += 1
    conn.close()
    return {"ok": True, "updated": updated}
