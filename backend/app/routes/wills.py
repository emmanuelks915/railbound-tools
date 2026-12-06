from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.permissions import is_staff
from app.security import actor_from_header
from app.services import get_guild_id, sb_data
from app.supabase_client import get_supabase

router = APIRouter(prefix="/api/wills", tags=["wills"])


# ── helpers ──────────────────────────────────────────────────────────────────

def _safe_rows(builder) -> list[dict[str, Any]]:
    try:
        result = builder.execute()
        rows = sb_data(result) or []
        return rows if isinstance(rows, list) else []
    except Exception:
        return []


def _get_actor_discord_id(actor) -> str:
    if isinstance(actor, int):
        return str(actor)
    return str(
        actor.get("discord_id")
        or actor.get("discord_user_id")
        or actor.get("id")
        or ""
    )


def _get_char(sb, character_id: str, guild_id: int) -> dict | None:
    for column in ("character_id", "id"):
        rows = _safe_rows(
            sb.table("characters")
            .select("*")
            .eq("guild_id", guild_id)
            .eq(column, character_id)
            .limit(1)
        )
        if rows:
            return rows[0]
        rows = _safe_rows(
            sb.table("characters")
            .select("*")
            .eq(column, character_id)
            .limit(1)
        )
        if rows:
            return rows[0]
    return None


def _owner_id(char: dict) -> str:
    return str(
        char.get("user_id")
        or char.get("discord_id")
        or char.get("owner_discord_id")
        or char.get("player_discord_id")
        or ""
    )


def _can_edit(char: dict, actor_discord_id: str) -> bool:
    if _owner_id(char) == actor_discord_id:
        return True
    return actor_discord_id.isdigit() and is_staff(int(actor_discord_id))


# ── GET /api/wills?character_id= ─────────────────────────────────────────────

@router.get("")
def get_will(
    character_id: str,
    actor=Depends(actor_from_header),
    sb=Depends(get_supabase),
):
    guild_id = get_guild_id()
    actor_discord_id = _get_actor_discord_id(actor)

    char = _get_char(sb, character_id, guild_id)
    if not char:
        raise HTTPException(status_code=404, detail="Character not found.")
    if not _can_edit(char, actor_discord_id):
        raise HTTPException(status_code=403, detail="Not authorised.")

    will_rows = _safe_rows(
        sb.table("character_wills")
        .select("*")
        .eq("guild_id", guild_id)
        .eq("testator_id", character_id)
        .limit(1)
    )

    if not will_rows:
        return {"has_will": False, "testator_id": character_id, "heir": None}

    will = will_rows[0]
    heir_id = str(will.get("heir_id") or "")

    # Enrich with heir name
    heir_char = _get_char(sb, heir_id, guild_id) if heir_id else None
    heir_name = heir_char.get("name", "") if heir_char else ""

    return {
        "has_will": True,
        "testator_id": character_id,
        "heir": {
            "character_id": heir_id,
            "name": heir_name,
        },
        "updated_at": will.get("updated_at"),
    }


# ── POST /api/wills ───────────────────────────────────────────────────────────

class SetWillRequest(BaseModel):
    testator_id: str
    heir_id: str


@router.post("")
def set_will(
    body: SetWillRequest,
    actor=Depends(actor_from_header),
    sb=Depends(get_supabase),
):
    guild_id = get_guild_id()
    actor_discord_id = _get_actor_discord_id(actor)

    if body.testator_id == body.heir_id:
        raise HTTPException(status_code=400, detail="An OC cannot inherit from themselves.")

    testator = _get_char(sb, body.testator_id, guild_id)
    if not testator:
        raise HTTPException(status_code=404, detail="Testator character not found.")
    if not _can_edit(testator, actor_discord_id):
        raise HTTPException(status_code=403, detail="Not authorised.")

    heir = _get_char(sb, body.heir_id, guild_id)
    if not heir:
        raise HTTPException(status_code=404, detail="Heir character not found.")

    # Upsert the will
    sb.table("character_wills").upsert(
        {
            "guild_id": guild_id,
            "testator_id": body.testator_id,
            "heir_id": body.heir_id,
            "updated_at": "now()",
        },
        on_conflict="guild_id,testator_id",
    ).execute()

    return {
        "ok": True,
        "testator_id": body.testator_id,
        "heir": {
            "character_id": body.heir_id,
            "name": heir.get("name", ""),
        },
    }


# ── POST /api/wills/clear ────────────────────────────────────────────────────

class ClearWillRequest(BaseModel):
    testator_id: str


@router.post("/clear")
def clear_will(
    body: ClearWillRequest,
    actor=Depends(actor_from_header),
    sb=Depends(get_supabase),
):
    guild_id = get_guild_id()
    actor_discord_id = _get_actor_discord_id(actor)

    testator = _get_char(sb, body.testator_id, guild_id)
    if not testator:
        raise HTTPException(status_code=404, detail="Character not found.")
    if not _can_edit(testator, actor_discord_id):
        raise HTTPException(status_code=403, detail="Not authorised.")

    sb.table("character_wills") \
        .delete() \
        .eq("guild_id", guild_id) \
        .eq("testator_id", body.testator_id) \
        .execute()

    return {"ok": True}


# ── POST /api/wills/execute ───────────────────────────────────────────────────

class ExecuteWillRequest(BaseModel):
    testator_id: str


@router.post("/execute")
def execute_will(
    body: ExecuteWillRequest,
    actor=Depends(actor_from_header),
    sb=Depends(get_supabase),
):
    guild_id = get_guild_id()
    actor_discord_id = _get_actor_discord_id(actor)

    # Staff only
    if not (actor_discord_id.isdigit() and is_staff(int(actor_discord_id))):
        raise HTTPException(status_code=403, detail="Staff only.")

    testator = _get_char(sb, body.testator_id, guild_id)
    if not testator:
        raise HTTPException(status_code=404, detail="Testator character not found.")

    # Find the will
    will_rows = _safe_rows(
        sb.table("character_wills")
        .select("*")
        .eq("guild_id", guild_id)
        .eq("testator_id", body.testator_id)
        .limit(1)
    )
    if not will_rows:
        raise HTTPException(status_code=404, detail="No will found for this character.")

    heir_id = str(will_rows[0].get("heir_id") or "")
    heir = _get_char(sb, heir_id, guild_id)
    if not heir:
        raise HTTPException(status_code=404, detail="Heir character not found.")

    # Fetch testator's blueprints
    bp_rows = _safe_rows(
        sb.table("character_blueprints")
        .select("blueprint_id,crafted_times,assigned_via")
        .eq("guild_id", guild_id)
        .eq("character_id", body.testator_id)
    )

    transferred = []
    skipped = []

    for bp in bp_rows:
        bp_id = str(bp.get("blueprint_id") or "")

        # Check if heir already has this blueprint
        existing = _safe_rows(
            sb.table("character_blueprints")
            .select("id")
            .eq("guild_id", guild_id)
            .eq("character_id", heir_id)
            .eq("blueprint_id", bp_id)
            .limit(1)
        )
        if existing:
            skipped.append(bp_id)
            continue

        # Insert for heir
        sb.table("character_blueprints").insert({
            "guild_id": guild_id,
            "character_id": heir_id,
            "blueprint_id": bp_id,
            "crafted_times": 0,          # fresh use count for heir
            "assigned_via": "inheritance",
        }).execute()

        transferred.append(bp_id)

    # Remove testator's blueprints
    sb.table("character_blueprints") \
        .delete() \
        .eq("guild_id", guild_id) \
        .eq("character_id", body.testator_id) \
        .execute()

    # Remove the will (it's been executed)
    sb.table("character_wills") \
        .delete() \
        .eq("guild_id", guild_id) \
        .eq("testator_id", body.testator_id) \
        .execute()

    return {
        "ok": True,
        "testator": testator.get("name", body.testator_id),
        "heir": heir.get("name", heir_id),
        "blueprints_transferred": len(transferred),
        "blueprints_skipped_already_owned": len(skipped),
    }
