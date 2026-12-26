"""Saved AI provider, model, voice, and key status for Gotchu.

The API key stays in the local data folder. Callers of this module must never
print the key.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from app.store import data_dir

PROVIDERS = {"gemini", "openai"}
GEMINI_MODELS = (
    "gemini-live-1",
    "gemini-3.8-live",
    "gemini-3.8-live-extended-thinking",
)
OPENAI_MODELS = ("gpt-realtime-2.1", "gpt-realtime-2.1-mini")
GEMINI_VOICES = ("Kore", "Puck", "Zephyr", "Charon", "Aoede", "Leda")
OPENAI_VOICES = ("marin", "cedar", "alloy", "ash", "coral", "sage")
LANGUAGES = ("Auto", "English", "Hindi", "Hinglish", "Marathi")


@dataclass(frozen=True)
class AiSettings:
    provider: str
    model: str
    voice: str
    language: str
    gemini_key: str
    openai_key: str
    gemini_status: str
    openai_status: str

    def key_for(self, provider: str) -> str:
        if provider == "openai":
            return self.openai_key
        return self.gemini_key

    def status_for(self, provider: str) -> str:
        if provider == "openai":
            return self.openai_status
        return self.gemini_status


def settings_path() -> Path:
    return data_dir() / "ai-settings.json"


def _defaults() -> dict:
    return {
        "provider": "gemini",
        "model": "gemini-live-1",
        "voice": "Kore",
        "language": "Auto",
        "gemini_key": "",
        "openai_key": "",
        "gemini_status": "",
        "openai_status": "",
        "gemini_ignore_env": False,
        "openai_ignore_env": False,
    }


def _read() -> dict:
    path = settings_path()
    data = _defaults()
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            loaded = {}
        if isinstance(loaded, dict):
            data.update({key: loaded.get(key, data[key]) for key in data})
    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    if (
        not data.get("gemini_ignore_env")
        and not str(data.get("gemini_key", "")).strip()
        and env_key
    ):
        data["gemini_key"] = env_key
        if not data.get("gemini_status"):
            data["gemini_status"] = "saved"
    openai_env = os.getenv("OPENAI_API_KEY", "").strip()
    if (
        not data.get("openai_ignore_env")
        and not str(data.get("openai_key", "")).strip()
        and openai_env
    ):
        data["openai_key"] = openai_env
        if not data.get("openai_status"):
            data["openai_status"] = "saved"
    return data


def _write(data: dict) -> None:
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = settings_path()
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


def load_ai_settings() -> AiSettings:
    data = _read()
    provider = str(data.get("provider") or "gemini").strip().lower()
    if provider not in PROVIDERS:
        provider = "gemini"
    return AiSettings(
        provider=provider,
        model=str(data.get("model") or "gemini-live-1").strip(),
        voice=str(data.get("voice") or "Kore").strip(),
        language=str(data.get("language") or "Auto").strip() or "Auto",
        gemini_key=str(data.get("gemini_key") or "").strip(),
        openai_key=str(data.get("openai_key") or "").strip(),
        gemini_status=str(data.get("gemini_status") or "").strip(),
        openai_status=str(data.get("openai_status") or "").strip(),
    )


def public_ai_settings() -> dict:
    settings = load_ai_settings()
    provider = settings.provider
    key = settings.key_for(provider)
    return {
        "provider": "OpenAI" if provider == "openai" else "Gemini",
        "model": settings.model,
        "voice": settings.voice,
        "language": settings.language,
        "key_present": bool(key),
        "key_last4": key[-4:] if len(key) >= 4 else "",
        "key_status": settings.status_for(provider) or ("saved" if key else "missing"),
        "gemini_key_present": bool(settings.gemini_key),
        "openai_key_present": bool(settings.openai_key),
        "gemini_last4": settings.gemini_key[-4:] if len(settings.gemini_key) >= 4 else "",
        "openai_last4": settings.openai_key[-4:] if len(settings.openai_key) >= 4 else "",
        "gemini_status": settings.gemini_status or ("saved" if settings.gemini_key else "missing"),
        "openai_status": settings.openai_status or ("saved" if settings.openai_key else "missing"),
    }


def save_ai_choice(provider: str, model: str, voice: str, language: str) -> dict:
    data = _read()
    chosen = provider.strip().lower()
    if chosen not in PROVIDERS:
        raise ValueError("Choose Gemini or OpenAI.")
    data["provider"] = chosen
    data["model"] = model.strip() or ("gpt-realtime-2.1-mini" if chosen == "openai" else "gemini-live-1")
    data["voice"] = voice.strip() or ("marin" if chosen == "openai" else "Kore")
    data["language"] = language.strip() if language.strip() in LANGUAGES else "Auto"
    _write(data)
    return public_ai_settings()


def save_api_key(provider: str, key: str, status: str) -> dict:
    data = _read()
    chosen = provider.strip().lower()
    cleaned = key.strip()
    if chosen not in PROVIDERS:
        raise ValueError("Choose Gemini or OpenAI.")
    if not cleaned:
        raise ValueError("Paste an API key first.")
    if chosen == "openai":
        data["openai_key"] = cleaned
        data["openai_status"] = status
        data["openai_ignore_env"] = False
    else:
        data["gemini_key"] = cleaned
        data["gemini_status"] = status
        data["gemini_ignore_env"] = False
    _write(data)
    return public_ai_settings()


def remove_api_key(provider: str) -> dict:
    data = _read()
    chosen = provider.strip().lower()
    if chosen == "openai":
        data["openai_key"] = ""
        data["openai_status"] = "missing"
        data["openai_ignore_env"] = True
    else:
        data["gemini_key"] = ""
        data["gemini_status"] = "missing"
        data["gemini_ignore_env"] = True
    _write(data)
    return public_ai_settings()


def mark_key_status(provider: str, status: str) -> None:
    data = _read()
    if provider.strip().lower() == "openai":
        data["openai_status"] = status
    else:
        data["gemini_status"] = status
    _write(data)


def test_api_key(provider: str, key: str) -> tuple[bool, str]:
    chosen = provider.strip().lower()
    cleaned = key.strip()
    if chosen not in PROVIDERS:
        return False, "Choose a provider first."
    if not cleaned:
        return False, f"Paste your {provider} key first."
    if chosen == "openai":
        request = urllib.request.Request(
            "https://api.openai.com/v1/models",
            headers={"Authorization": f"Bearer {cleaned}"},
        )
        fail = "OpenAI did not accept this key."
    else:
        request = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
            headers={"x-goog-api-key": cleaned},
        )
        fail = "Gemini did not accept this key."
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            ok = 200 <= response.status < 300
    except urllib.error.HTTPError:
        return False, fail
    except (urllib.error.URLError, TimeoutError, OSError):
        return False, "Could not reach the AI service to test this key."
    if ok:
        return True, "This key works."
    return False, fail
