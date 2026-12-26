"""Gemini Live BidiGenerateContent client for speech-to-speech calls."""

from __future__ import annotations

import base64
import json
from typing import Any
from urllib.parse import quote

GEMINI_WS_URL = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
)


class GeminiLiveError(RuntimeError):
    """Fatal Gemini Live session error."""


def websocket_url(api_key: str) -> str:
    if not api_key.strip():
        raise GeminiLiveError("GEMINI_API_KEY is missing.")
    return f"{GEMINI_WS_URL}?key={quote(api_key.strip(), safe='')}"


def redacted_websocket_url() -> str:
    return f"{GEMINI_WS_URL}?key=REDACTED"


def build_setup_message(
    model: str,
    instructions: str,
    voice_name: str,
    language: str,
) -> dict[str, Any]:
    speech_config: dict[str, Any] = {
        "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}
    }
    if language and language.lower() != "auto":
        speech_config["languageCode"] = language
    return {
        "setup": {
            "model": f"models/{model}",
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": speech_config,
            },
            "systemInstruction": {"parts": [{"text": instructions}]},
            "inputAudioTranscription": {},
            "outputAudioTranscription": {},
        }
    }


def build_audio_message(pcm16: bytes, sample_rate: int = 16000) -> dict[str, Any]:
    return {
        "realtimeInput": {
            "audio": {
                "data": base64.b64encode(pcm16).decode("ascii"),
                "mimeType": f"audio/pcm;rate={sample_rate}",
            }
        }
    }


def build_text_message(text: str) -> dict[str, Any]:
    return {"realtimeInput": {"text": text}}


def parse_server_message(raw: str | bytes) -> dict[str, Any]:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise GeminiLiveError("Gemini Live sent a non-object message.")
    return payload


def extract_audio_chunks(message: dict[str, Any]) -> list[tuple[bytes, str | None]]:
    server = message.get("serverContent") or {}
    parts = ((server.get("modelTurn") or {}).get("parts")) or []
    chunks: list[tuple[bytes, str | None]] = []
    for part in parts:
        inline = part.get("inlineData") or part.get("inline_data") or {}
        data = inline.get("data")
        if not data:
            continue
        mime = inline.get("mimeType") or inline.get("mime_type")
        chunks.append((base64.b64decode(data), mime))
    return chunks


def turn_complete(message: dict[str, Any]) -> bool:
    server = message.get("serverContent") or {}
    return bool(
        server.get("turnComplete")
        or server.get("generationComplete")
        or server.get("turn_complete")
        or server.get("generation_complete")
    )


def transcript_text(message: dict[str, Any], key: str) -> str:
    server = message.get("serverContent") or {}
    block = server.get(key) or message.get(key) or {}
    if isinstance(block, dict):
        return str(block.get("text") or "").strip()
    return ""
