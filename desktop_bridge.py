#!/usr/bin/env python3
"""JSON bridge between the Gotchu Mac app and the local receptionist engine."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from app.ai_settings import (
    load_ai_settings,
    mark_key_status,
    public_ai_settings,
    remove_api_key,
    save_ai_choice,
    save_api_key,
    test_api_key,
)
from app.audio_route import AudioRouteError, blackhole_ready, current_route, restore_mac_audio, route_for_call
from app.store import (
    StoreError,
    finish_call,
    get_profile,
    list_calls,
    profile_payload,
    save_business,
    save_profile,
    start_call,
    write_runtime_config,
)

ROOT = Path(__file__).resolve().parent


def _print(payload: dict) -> int:
    print(json.dumps(payload))
    return 0 if payload.get("ok", True) else 1


def setup_check() -> dict:
    load_dotenv(ROOT / ".env", override=False)
    profile = get_profile()
    write_runtime_config()
    ai = public_ai_settings()
    try:
        route = current_route()
    except AudioRouteError as exc:
        route = {"error": str(exc)}
    chrome = Path("/Applications/Google Chrome.app").exists()
    return {
        "ok": True,
        "business": profile.business_name,
        "api_key_present": bool(ai["key_present"]),
        "ai": ai,
        "blackhole_ready": blackhole_ready(),
        "chrome_present": chrome,
        "python": sys.executable,
        "audio": route,
        "config_dir": str(write_runtime_config()),
    }


def _read_key_file(path: str) -> str:
    key_path = Path(path)
    try:
        return key_path.read_text(encoding="utf-8").strip()
    finally:
        try:
            key_path.unlink(missing_ok=True)
        except OSError:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gotchu Mac app bridge. Does not place a call.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("setup-check")
    sub.add_parser("get-profile")
    save = sub.add_parser("save-profile")
    save.add_argument("--name", required=True)
    save.add_argument("--greeting", required=True)
    save.add_argument("--knowledge-file", required=True)
    save_business_cmd = sub.add_parser("save-business")
    save_business_cmd.add_argument("--file", required=True)
    sub.add_parser("list-calls")
    start = sub.add_parser("start-call")
    start.add_argument("--path", choices=("phone", "whatsapp"), required=True)
    finish = sub.add_parser("finish-call")
    finish.add_argument("--id", type=int, required=True)
    finish.add_argument("--status", required=True)
    finish.add_argument("--note", default="")
    sub.add_parser("route-call-audio")
    sub.add_parser("restore-audio")
    sub.add_parser("get-ai")
    save_ai = sub.add_parser("save-ai")
    save_ai.add_argument("--provider", required=True)
    save_ai.add_argument("--model", required=True)
    save_ai.add_argument("--voice", required=True)
    save_ai.add_argument("--language", required=True)
    save_key = sub.add_parser("save-key")
    save_key.add_argument("--provider", required=True)
    save_key.add_argument("--key-file", required=True)
    save_key.add_argument("--status", default="saved")
    test_key = sub.add_parser("test-key")
    test_key.add_argument("--provider", required=True)
    test_key.add_argument("--key-file", default="")
    remove_key = sub.add_parser("remove-key")
    remove_key.add_argument("--provider", required=True)
    args = parser.parse_args(argv)

    try:
        if args.command == "setup-check":
            return _print(setup_check())
        if args.command == "get-profile":
            profile = get_profile()
            write_runtime_config()
            payload = {"ok": True}
            payload.update(profile_payload(profile))
            return _print(payload)
        if args.command == "save-profile":
            knowledge = Path(args.knowledge_file).read_text(encoding="utf-8")
            profile = save_profile(args.name, args.greeting, knowledge)
            return _print({"ok": True, "business_name": profile.business_name, "greeting": profile.greeting})
        if args.command == "save-business":
            payload = json.loads(Path(args.file).read_text(encoding="utf-8"))
            plans = tuple(
                (str(item.get("name", "")), str(item.get("price", "")))
                for item in payload.get("plans", [])
                if isinstance(item, dict)
            )
            profile = save_business(
                business_name=str(payload.get("business_name", "")),
                greeting=str(payload.get("greeting", "")),
                knowledge_text=str(payload.get("knowledge_text", "")),
                hours=str(payload.get("hours", "")),
                services=str(payload.get("services", "")),
                never_guess=str(payload.get("never_guess", "")),
                plans=plans,
                advanced=bool(payload.get("advanced")),
            )
            result = {"ok": True}
            result.update(profile_payload(profile))
            return _print(result)
        if args.command == "list-calls":
            calls = [
                {
                    "id": item.id,
                    "path": item.path,
                    "status": item.status,
                    "started_at": item.started_at,
                    "ended_at": item.ended_at,
                    "note": item.note,
                }
                for item in list_calls()
            ]
            return _print({"ok": True, "calls": calls})
        if args.command == "start-call":
            call_id = start_call(args.path)
            return _print({"ok": True, "id": call_id, "config_dir": str(write_runtime_config())})
        if args.command == "finish-call":
            finish_call(args.id, args.status, args.note)
            return _print({"ok": True})
        if args.command == "route-call-audio":
            return _print({"ok": True, "audio": route_for_call()})
        if args.command == "restore-audio":
            return _print({"ok": True, "audio": restore_mac_audio()})
        if args.command == "get-ai":
            load_dotenv(ROOT / ".env", override=False)
            return _print({"ok": True, "ai": public_ai_settings()})
        if args.command == "save-ai":
            return _print({"ok": True, "ai": save_ai_choice(args.provider, args.model, args.voice, args.language)})
        if args.command == "save-key":
            key = _read_key_file(args.key_file)
            return _print({"ok": True, "ai": save_api_key(args.provider, key, args.status)})
        if args.command == "test-key":
            load_dotenv(ROOT / ".env", override=False)
            provider = args.provider
            key = _read_key_file(args.key_file) if args.key_file else load_ai_settings().key_for(provider.strip().lower())
            ok, message = test_api_key(provider, key)
            if not args.key_file:
                mark_key_status(provider, "ok" if ok else "bad")
            return _print({"ok": ok, "message": message, "ai": public_ai_settings()})
        if args.command == "remove-key":
            return _print({"ok": True, "ai": remove_api_key(args.provider)})
    except (StoreError, AudioRouteError, OSError, ValueError, json.JSONDecodeError) as exc:
        return _print({"ok": False, "error": str(exc)})
    return _print({"ok": False, "error": "Unknown command."})


if __name__ == "__main__":
    sys.exit(main())
