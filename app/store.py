"""Local SQLite store for the Gotchu Mac app."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_AGENT_FILE = ROOT / "config" / "agent.yaml"
DEFAULT_KNOWLEDGE_FILE = ROOT / "config" / "business.md"


def data_dir() -> Path:
    override = os.getenv("GOTCHU_DATA_DIR", "").strip() or os.getenv("AI_CALLER_DATA_DIR", "").strip()
    if override:
        return Path(override)
    new = Path.home() / "Library" / "Application Support" / "Gotchu"
    old = Path.home() / "Library" / "Application Support" / "AI Caller"
    if not new.exists() and old.exists():
        old.rename(new)
    return new


def db_path() -> Path:
    return data_dir() / "receptionist.sqlite"


def runtime_config_dir() -> Path:
    return data_dir() / "config"


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass(frozen=True)
class BusinessProfile:
    business_name: str
    greeting: str
    knowledge_text: str
    role: str = "inbound_sales"
    hours: str = ""
    services: str = ""
    never_guess: str = ""
    plans: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class CallRecord:
    id: int
    path: str
    status: str
    started_at: str
    ended_at: str
    note: str


class StoreError(RuntimeError):
    """The local receptionist database could not be used."""


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(folder, 0o700)
    except OSError:
        pass
    conn = sqlite3.connect(db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        _init(conn)
        yield conn
        conn.commit()
    finally:
        conn.close()


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def _init(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS business (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            business_name TEXT NOT NULL,
            greeting TEXT NOT NULL,
            knowledge_text TEXT NOT NULL,
            role TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS calls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            path TEXT NOT NULL,
            status TEXT NOT NULL,
            started_at TEXT NOT NULL,
            ended_at TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT ''
        );
        """
    )
    existing = _columns(conn, "business")
    for column, ddl in (
        ("hours", "TEXT NOT NULL DEFAULT ''"),
        ("services", "TEXT NOT NULL DEFAULT ''"),
        ("never_guess", "TEXT NOT NULL DEFAULT ''"),
        ("plans_json", "TEXT NOT NULL DEFAULT '[]'"),
    ):
        if column not in existing:
            conn.execute(f"ALTER TABLE business ADD COLUMN {column} {ddl}")
    row = conn.execute("SELECT id FROM business WHERE id = 1").fetchone()
    if row is None:
        seed = _seed_profile()
        conn.execute(
            """
            INSERT INTO business (
                id, business_name, greeting, knowledge_text, role, updated_at,
                hours, services, never_guess, plans_json
            )
            VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                seed.business_name,
                seed.greeting,
                seed.knowledge_text,
                seed.role,
                _now(),
                seed.hours,
                seed.services,
                seed.never_guess,
                json.dumps([{"name": name, "price": price} for name, price in seed.plans]),
            ),
        )
        conn.commit()
        return
    current = conn.execute(
        "SELECT hours, services, never_guess, plans_json, business_name FROM business WHERE id = 1"
    ).fetchone()
    plans_empty = not current or (current["plans_json"] or "[]") in {"", "[]"}
    if current and not current["hours"] and not current["services"] and plans_empty:
        seed = _seed_profile()
        if current["business_name"] == seed.business_name:
            conn.execute(
                """
                UPDATE business
                SET hours = ?, services = ?, never_guess = ?, plans_json = ?
                WHERE id = 1
                """,
                (
                    seed.hours,
                    seed.services,
                    seed.never_guess,
                    json.dumps([{"name": name, "price": price} for name, price in seed.plans]),
                ),
            )
            conn.commit()


def _seed_profile() -> BusinessProfile:
    name = "NextGen Fitness Studio"
    greeting = "Hi, I'm the AI assistant for NextGen Fitness Studio. Are you calling about joining the gym?"
    knowledge = ""
    if DEFAULT_AGENT_FILE.is_file():
        for raw in DEFAULT_AGENT_FILE.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line.startswith("business_name:"):
                name = line.split(":", 1)[1].strip() or name
            elif line.startswith("greeting:"):
                greeting = line.split(":", 1)[1].strip() or greeting
    if DEFAULT_KNOWLEDGE_FILE.is_file():
        knowledge = DEFAULT_KNOWLEDGE_FILE.read_text(encoding="utf-8").strip()
    if not knowledge:
        knowledge = f"# {name}\n\nNo verified business facts are configured yet.\n"
    return BusinessProfile(
        business_name=name,
        greeting=greeting,
        knowledge_text=knowledge,
        hours="Monday to Saturday 5:30 AM to 10:30 PM. Sunday 5:30 AM to 11:30 AM.",
        services="Gym in Pune. Classes: CrossFit, Yoga, Pilates, Zumba, weight training, Bollywood. Yearly plan costs 4500 rupees less than twelve monthly payments.",
        never_guess="Street address, phone number, trial offer, discounts, joining fee, and anything not written in the business facts.",
        plans=(("Monthly plan", "1000 rupees"), ("Yearly plan", "7500 rupees")),
    )


def _plans_from_json(raw: str) -> tuple[tuple[str, str], ...]:
    try:
        loaded = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return ()
    plans: list[tuple[str, str]] = []
    if isinstance(loaded, list):
        for item in loaded:
            if isinstance(item, dict):
                plans.append((str(item.get("name", "")), str(item.get("price", ""))))
    return tuple(plans)


def _row_profile(row: sqlite3.Row) -> BusinessProfile:
    return BusinessProfile(
        business_name=row["business_name"],
        greeting=row["greeting"],
        knowledge_text=row["knowledge_text"],
        role=row["role"],
        hours=row["hours"] if "hours" in row.keys() else "",
        services=row["services"] if "services" in row.keys() else "",
        never_guess=row["never_guess"] if "never_guess" in row.keys() else "",
        plans=_plans_from_json(row["plans_json"] if "plans_json" in row.keys() else "[]"),
    )


def get_profile() -> BusinessProfile:
    with connect() as conn:
        row = conn.execute("SELECT * FROM business WHERE id = 1").fetchone()
    if row is None:
        raise StoreError("Business profile is missing.")
    return _row_profile(row)


def compose_knowledge(profile: BusinessProfile) -> str:
    lines = [
        f"# {profile.business_name}",
        "",
        "This is the only business knowledge the sales agent may use.",
        "If a detail is not written here, say it is not confirmed yet. Do not guess.",
        "",
    ]
    if profile.hours.strip():
        lines.extend(["## Opening hours", "", profile.hours.strip(), ""])
    if profile.services.strip():
        lines.extend(["## Services and classes", "", profile.services.strip(), ""])
    if profile.plans:
        lines.extend(["## Plans and prices", ""])
        for name, price in profile.plans:
            if name.strip() or price.strip():
                lines.append(f"- {name.strip()}: {price.strip()}")
        lines.append("")
    if profile.never_guess.strip():
        lines.extend(
            [
                "## Things the AI must not guess",
                "",
                profile.never_guess.strip(),
                "",
                "If a caller asks about these, offer a callback instead.",
                "",
            ]
        )
    return "\n".join(lines).strip() + "\n"


def save_profile(business_name: str, greeting: str, knowledge_text: str) -> BusinessProfile:
    current = get_profile()
    return save_business(
        business_name=business_name,
        greeting=greeting,
        knowledge_text=knowledge_text,
        hours=current.hours,
        services=current.services,
        never_guess=current.never_guess,
        plans=current.plans,
        advanced=True,
    )


def save_business(
    business_name: str,
    greeting: str,
    knowledge_text: str,
    hours: str = "",
    services: str = "",
    never_guess: str = "",
    plans: tuple[tuple[str, str], ...] = (),
    advanced: bool = False,
) -> BusinessProfile:
    name = business_name.strip()
    greet = greeting.strip()
    if not name:
        raise StoreError("Business name is required.")
    if not greet:
        raise StoreError("Greeting is required.")
    draft = BusinessProfile(
        business_name=name,
        greeting=greet,
        knowledge_text=knowledge_text.strip(),
        hours=hours.strip(),
        services=services.strip(),
        never_guess=never_guess.strip(),
        plans=tuple((item[0].strip(), item[1].strip()) for item in plans),
    )
    knowledge = draft.knowledge_text if advanced else compose_knowledge(draft)
    if not knowledge:
        raise StoreError("Business knowledge is required.")
    with connect() as conn:
        conn.execute(
            """
            UPDATE business
            SET business_name = ?, greeting = ?, knowledge_text = ?, hours = ?,
                services = ?, never_guess = ?, plans_json = ?, updated_at = ?
            WHERE id = 1
            """,
            (
                name,
                greet,
                knowledge,
                draft.hours,
                draft.services,
                draft.never_guess,
                json.dumps([{"name": item[0], "price": item[1]} for item in draft.plans]),
                _now(),
            ),
        )
        conn.commit()
    write_runtime_config()
    return get_profile()


def write_runtime_config() -> Path:
    profile = get_profile()
    folder = runtime_config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "business.md").write_text(profile.knowledge_text + "\n", encoding="utf-8")
    (folder / "agent.yaml").write_text(
        "\n".join(
            [
                f"business_name: {profile.business_name}",
                "knowledge_file: business.md",
                f"role: {profile.role}",
                f"greeting: {profile.greeting}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return folder


def start_call(path: str) -> int:
    if path not in {"phone", "whatsapp"}:
        raise StoreError("Call path must be phone or whatsapp.")
    with connect() as conn:
        cursor = conn.execute(
            "INSERT INTO calls (path, status, started_at) VALUES (?, ?, ?)",
            (path, "starting", _now()),
        )
        conn.commit()
        return int(cursor.lastrowid)


def finish_call(call_id: int, status: str, note: str = "") -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE calls SET status = ?, ended_at = ?, note = ? WHERE id = ?",
            (status, _now(), note.strip(), call_id),
        )
        conn.commit()


def list_calls(limit: int = 40) -> list[CallRecord]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT id, path, status, started_at, ended_at, note
            FROM calls
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [
        CallRecord(
            id=row["id"],
            path=row["path"],
            status=row["status"],
            started_at=row["started_at"],
            ended_at=row["ended_at"],
            note=row["note"],
        )
        for row in rows
    ]


def profile_payload(profile: BusinessProfile) -> dict:
    return {
        "business_name": profile.business_name,
        "greeting": profile.greeting,
        "knowledge_text": profile.knowledge_text,
        "role": profile.role,
        "hours": profile.hours,
        "services": profile.services,
        "never_guess": profile.never_guess,
        "plans": [{"name": name, "price": price} for name, price in profile.plans],
    }
