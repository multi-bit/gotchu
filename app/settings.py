"""Environment-backed settings for the Phase 2 voice session."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from app.ai_settings import load_ai_settings
from app.knowledge import build_receptionist_instructions, load_agent_profile

ROOT = Path(__file__).resolve().parent.parent


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    provider: str
    gemini_api_key: str
    gemini_live_model: str
    input_device: str
    output_device: str
    language: str
    record_call_audio: bool
    save_transcripts: bool
    max_call_seconds: int
    voice_name: str
    instructions: str
    business_name: str
    greeting: str
    knowledge_file: str

    @property
    def has_api_key(self) -> bool:
        return bool(self.gemini_api_key.strip())


def load_settings(env_file: Path | None = None) -> Settings:
    load_dotenv(env_file or (ROOT / ".env"), override=False)
    max_seconds = int(os.getenv("MAX_CALL_SECONDS", "180"))
    if max_seconds < 15:
        raise ValueError("MAX_CALL_SECONDS must be at least 15.")
    profile = load_agent_profile()
    saved = load_ai_settings()
    extra = os.getenv("AI_INSTRUCTIONS", "").strip()
    language = os.getenv("AI_LANGUAGE", "").strip() or saved.language or "auto"
    if language.lower() not in {"", "auto"}:
        extra = (extra + "\n" if extra else "") + f"Speak in {language} unless the caller clearly uses another language."
    return Settings(
        provider=os.getenv("AI_PROVIDER", saved.provider or "gemini").strip().lower(),
        gemini_api_key=saved.gemini_key or os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_live_model=os.getenv("GEMINI_LIVE_MODEL", saved.model or "gemini-live-1").strip(),
        input_device=os.getenv("AUDIO_INPUT_DEVICE", "BlackHole 2ch").strip(),
        output_device=os.getenv("AUDIO_OUTPUT_DEVICE", "BlackHole 16ch").strip(),
        language=language or "auto",
        record_call_audio=_env_bool("RECORD_CALL_AUDIO", False),
        save_transcripts=_env_bool("SAVE_TRANSCRIPTS", False),
        max_call_seconds=max_seconds,
        voice_name=os.getenv("GEMINI_VOICE", saved.voice or "Kore").strip() or "Kore",
        instructions=build_receptionist_instructions(profile, extra),
        business_name=profile.business_name,
        greeting=profile.greeting,
        knowledge_file=str(profile.knowledge_file),
    )
