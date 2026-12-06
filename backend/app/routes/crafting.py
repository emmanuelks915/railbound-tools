from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app.permissions import is_staff
from app.security import actor_from_header
from app.services import get_guild_id, sb_data
from app.supabase_client import get_supabase

router = APIRouter(prefix="/api/crafting", tags=["crafting"])


def _safe_rows(builder) -> list[dict[str, Any]]:
    try:
        result = builder.execute()
        rows = sb_data(result) or []
        return rows if isinstance(rows, list) else []
    except Exception:
        return []


def _parse_components(components_str: str) -> list[dict[str, Any]]:
    """Parse 'item_id:qty;item_id:qty' into a list of {key, qty} dicts."""
    if not components_str or not components_str.strip():
        return []
    parts = []
    for segment in components_str.split(";"):
        segment = segment.strip()
        if not segment:
            continue
        if ":" in segment:
            key, _, qty_str = segment.partition(":")
            try:
                qty = int(qty_str.strip())
            except ValueError:
                qty = 1
            parts.append({"key": key.strip(), "qty": qty})
        else:
            parts.append({"key": segment, "qty": 1})
    return parts


def _parse_requirements(req_str: str) -> list[dict[str, Any]]:
    """Parse 'STR:15;Parry:True' into [{key, value}]."""
    if not req_str or not req_str.strip():
        return []
    parts = []
    for segment in req_str.split(";"):
        segment = segment.strip()
        if ":" in segment:
            key, _, value = segment.partition(":")
            parts.append({"key": key.strip(), "value": value.strip()})
    return parts


def _resolve_inventory_map(sb, character_id: str, guild_id: int) -> dict[str, int]:
    """
    Returns a map of item_id/resource_key -> quantity owned by this character.
    Covers inventory_entries (Keystone) and oc_balances (currencies like crowns).
    """
    inventory: dict[str, int] = {}

    # inventory_entries (items/resources)
    rows = _safe_rows(
        sb.table("inventory_entries")
        .select("item_id,quantity")
        .eq("character_id", str(character_id))
        .eq("guild_id", guild_id)
    )
    for row in rows:
        item_id = str(row.get("item_id") or "").strip().lower()
        qty = int(row.get("quantity") or 0)
        if item_id:
            inventory[item_id] = inventory.get(item_id, 0) + qty

    # Try oc_balances for currency (crowns etc.)
    balance_rows = _safe_rows(
        sb.table("oc_balances")
        .select("currency_key,balance")
        .eq("character_id", str(character_id))
        .eq("guild_id", guild_id)
    )
    for row in balance_rows:
        key = str(row.get("currency_key") or "").strip().lower()
        bal = int(row.get("balance") or 0)
        if key:
            inventory[key] = inventory.get(key, 0) + bal

    return inventory


def _resolve_item_names(sb, item_ids: list[str]) -> dict[str, str]:
    """Look up display names for a list of item IDs from the items table."""
    if not item_ids:
        return {}
    names: dict[str, str] = {}
    # Try uuid items first
    uuid_ids = [i for i in item_ids if len(i) == 36]
    if uuid_ids:
        rows = _safe_rows(
            sb.table("items")
            .select("id,name")
            .in_("id", uuid_ids)
        )
        for row in rows:
            names[str(row.get("id") or "").lower()] = str(row.get("name") or "")
    return names


@router.get("/blueprints")
def get_character_blueprints(
    character_id: str = Query(...),
    actor=Depends(actor_from_header),
    sb=Depends(get_supabase),
):
    """
    Returns all blueprints assigned to a character, with resource requirements
    checked against the character's current inventory.
    """
    guild_id = get_guild_id()

    # Load character — try guild-scoped first, then unscoped (mirrors inventory.py)
    char = None
    for column in ("character_id", "id"):
        rows = _safe_rows(
            sb.table("characters")
            .select("*")
            .eq("guild_id", guild_id)
            .eq(column, character_id)
            .limit(1)
        )
        if rows:
            char = rows[0]
            break
        rows = _safe_rows(
            sb.table("characters")
            .select("*")
            .eq(column, character_id)
            .limit(1)
        )
        if rows:
            char = rows[0]
            break

    if not char:
        raise HTTPException(status_code=404, detail="Character not found.")

    # Ownership check — try all possible discord id column names
    actor_discord_id = str(actor) if isinstance(actor, int) else str(
        actor.get("discord_id") or actor.get("discord_user_id") or actor.get("id") or ""
    )
    char_owner_id = str(
        char.get("user_id")
        or char.get("discord_id")
        or char.get("owner_discord_id")
        or char.get("player_discord_id")
        or ""
    )

    actor_is_staff = is_staff(int(actor_discord_id)) if actor_discord_id.isdigit() else False
    if actor_discord_id != char_owner_id and not actor_is_staff:
        raise HTTPException(status_code=403, detail="You can only view your own blueprints.")

    # Fetch character's blueprint assignments
    assignments = _safe_rows(
        sb.table("character_blueprints")
        .select("id,blueprint_id,crafted_times,assigned_via,assigned_at")
        .eq("character_id", character_id)
        .eq("guild_id", guild_id)
        .order("assigned_at", desc=False)
    )

    if not assignments:
        return {"blueprints": [], "character_name": char.get("name", "")}

    blueprint_ids = [a["blueprint_id"] for a in assignments]

    # Fetch blueprint templates
    templates = _safe_rows(
        sb.table("blueprint_templates")
        .select("*")
        .in_("blueprint_id", blueprint_ids)
        .eq("guild_id", guild_id)
        .eq("is_active", True)
    )
    template_map: dict[str, dict] = {str(t["blueprint_id"]): t for t in templates}

    # Build inventory snapshot for this character
    inventory = _resolve_inventory_map(sb, character_id, guild_id)

    # Collect all component keys to look up display names
    all_component_keys: list[str] = []
    for t in templates:
        for c in _parse_components(t.get("crafting_components", "")):
            all_component_keys.append(c["key"].lower())

    item_names = _resolve_item_names(sb, all_component_keys)

    # Assemble response
    result = []
    for assignment in assignments:
        bp_id = str(assignment["blueprint_id"])
        template = template_map.get(bp_id)
        if not template:
            continue  # blueprint was deactivated

        components_raw = _parse_components(template.get("crafting_components", ""))
        components = []
        all_met = True

        for comp in components_raw:
            key = comp["key"].lower()
            needed = comp["qty"]
            owned = inventory.get(key, 0)
            met = owned >= needed
            if not met:
                all_met = False
            components.append({
                "key": comp["key"],
                "display_name": item_names.get(key, comp["key"]),
                "needed": needed,
                "owned": owned,
                "met": met,
            })

        craft_limit = int(template.get("craft_limit") or 0)
        crafted_times = int(assignment.get("crafted_times") or 0)
        uses_remaining = (craft_limit - crafted_times) if craft_limit > 0 else None
        at_limit = craft_limit > 0 and crafted_times >= craft_limit

        result.append({
            "assignment_id": str(assignment["id"]),
            "blueprint_id": bp_id,
            "name": template.get("name", ""),
            "image_url": template.get("image_url", ""),
            "item_link": template.get("item_link", ""),
            "item_id": template.get("item_id", ""),
            "quantity_produced": int(template.get("quantity") or 1),
            "description": template.get("description", ""),
            "requirements": _parse_requirements(template.get("requirements", "")),
            "components": components,
            "all_components_met": all_met,
            "craft_limit": craft_limit,
            "crafted_times": crafted_times,
            "uses_remaining": uses_remaining,
            "at_limit": at_limit,
            "assigned_via": assignment.get("assigned_via", "staff"),
            "assigned_at": str(assignment.get("assigned_at") or ""),
        })

    return {
        "blueprints": result,
        "character_name": char.get("name", ""),
        "inventory_snapshot": inventory,
    }
