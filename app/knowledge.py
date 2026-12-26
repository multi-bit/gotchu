"""Load the receptionist profile and verified business knowledge."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_AGENT_FILE = ROOT / "config" / "agent.yaml"
DEFAULT_KNOWLEDGE_FILE = ROOT / "config" / "business.md"


def config_dir() -> Path:
    override = os.getenv("GOTCHU_CONFIG_DIR", "").strip() or os.getenv("AI_CALLER_CONFIG_DIR", "").strip()
    return Path(override) if override else ROOT / "config"


@dataclass(frozen=True)
class AgentProfile:
    business_name: str
    knowledge_file: Path
    greeting: str
    knowledge_text: str
    role: str = "inbound_sales"


def _parse_simple_yaml(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


def load_agent_profile(agent_file: Path | None = None) -> AgentProfile:
    path = agent_file or (config_dir() / "agent.yaml")
    if not path.is_file():
        raise FileNotFoundError(f"Agent profile not found: {path}")
    parsed = _parse_simple_yaml(path.read_text(encoding="utf-8"))
    business_name = parsed.get("business_name", "").strip()
    greeting = parsed.get("greeting", "").strip()
    role = parsed.get("role", "").strip() or "inbound_sales"
    knowledge_name = parsed.get("knowledge_file", "").strip() or "business.md"
    knowledge_path = Path(knowledge_name)
    if not knowledge_path.is_absolute():
        local = path.parent / knowledge_path
        knowledge_path = local if local.is_file() else ROOT / knowledge_path
    if not business_name:
        raise ValueError("agent.yaml must set business_name.")
    if not knowledge_path.is_file():
        raise FileNotFoundError(f"Business knowledge file not found: {knowledge_path}")
    knowledge_text = knowledge_path.read_text(encoding="utf-8").strip()
    if not knowledge_text:
        raise ValueError("Business knowledge file is empty.")
    if not greeting:
        greeting = (
            f"Hi, I'm the AI assistant for {business_name}. "
            "Are you calling about joining the gym?"
        )
    return AgentProfile(
        business_name=business_name,
        knowledge_file=knowledge_path,
        greeting=greeting,
        knowledge_text=knowledge_text,
        role=role,
    )


def build_receptionist_instructions(profile: AgentProfile, extra: str = "") -> str:
    parts = [
        f"You are the inbound AI sales agent for {profile.business_name} on a consenting test phone call. Role: {profile.role}.",
        f"Start with this greeting, or a close spoken equivalent: {profile.greeting}",
        "Your job is to convert interested inbound callers. Help them feel confident about joining, then ask for a next step.",
        "Speak naturally in English, Hindi, Hinglish, or Marathi, matching the caller.",
        "Keep replies short, warm, and persuasive. Ask one question at a time. Allow interruptions.",
        "Sales flow: greet, learn their goal, match a verified offering, recommend a verified plan when plans are listed, handle hesitation with verified facts, then ask them to choose a plan or agree to a callback.",
        "When price comes up, quote only the plans and prices written in the verified business knowledge. If a price is missing, say it is not confirmed.",
        "If they hesitate, acknowledge it, answer with one verified benefit, and ask one closing question. Do not lecture.",
        "If they clearly say they are not interested, stop selling and end politely.",
        "Use only the verified business knowledge below.",
        "If a detail is unknown or missing, say it is not confirmed. Do not invent prices, hours, facilities, availability, bookings, trials, discounts, or policies.",
        "If the caller wants a person, offer to note a callback request. Do not promise a live transfer.",
        "Never ask for OTPs, passwords, or payment card details.",
        "Never claim that a booking, payment, message, or CRM update was completed.",
        "Verified business knowledge:",
        profile.knowledge_text,
    ]
    if extra.strip():
        parts.insert(1, extra.strip())
    return "\n".join(parts)
