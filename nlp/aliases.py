"""Entity alias resolution and idempotent database upsert helpers."""

from __future__ import annotations

from pathlib import Path
import re

from sqlalchemy import select
from sqlalchemy.orm import Session
import yaml

from pipeline.models import Entity, EntityAlias

DEFAULT_ALIASES_PATH = Path(__file__).with_name("aliases.yaml")
_WS_RE = re.compile(r"\s+")


def clean_mention(text: str) -> str:
    """Trim and collapse internal whitespace in a surface mention."""
    return _WS_RE.sub(" ", text.strip())


def normalize_mention(text: str) -> str:
    """Normalize a surface mention for case-insensitive alias lookup."""
    return clean_mention(text).casefold()


class AliasResolver:
    """Resolve surface entity mentions to canonical names and types."""

    def __init__(self, aliases_path: Path | str | None = None) -> None:
        path = Path(aliases_path) if aliases_path is not None else DEFAULT_ALIASES_PATH
        self._entries: list[tuple[str, str, list[str]]] = []
        self._lookup: dict[str, tuple[str, str]] = {}

        if path.exists():
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            for item in data.get("entities", []):
                canonical = clean_mention(str(item["canonical_name"]))
                entity_type = str(item["type"]).strip().upper()
                aliases = [clean_mention(str(a)) for a in item.get("aliases", []) if str(a).strip()]
                self._entries.append((canonical, entity_type, aliases))
                self._lookup[normalize_mention(canonical)] = (canonical, entity_type)
                for alias in aliases:
                    self._lookup[normalize_mention(alias)] = (canonical, entity_type)

    def resolve(self, mention_text: str, entity_type: str | None = None) -> tuple[str, str]:
        """Return (canonical_name, entity_type) for a mention, falling back to cleaned text."""
        cleaned = clean_mention(mention_text)
        if not cleaned:
            return ("", (entity_type or "MISC").upper())
        hit = self._lookup.get(cleaned.casefold())
        if hit is not None:
            return hit
        return (cleaned, (entity_type or "MISC").upper())

    def canonical_entries(self) -> list[tuple[str, str, list[str]]]:
        """Return configured (canonical_name, type, aliases) entries."""
        return list(self._entries)


def upsert_entity(session: Session, canonical_name: str, entity_type: str) -> Entity:
    """Fetch or create an Entity by (canonical_name, type)."""
    stmt = select(Entity).where(
        Entity.canonical_name == canonical_name,
        Entity.type == entity_type,
    )
    entity = session.execute(stmt).scalar_one_or_none()
    if entity is None:
        entity = Entity(canonical_name=canonical_name, type=entity_type)
        session.add(entity)
        session.flush()
    return entity


def upsert_entity_alias(session: Session, entity_id: int, alias: str) -> EntityAlias:
    """Fetch or create an EntityAlias by (entity_id, alias)."""
    stmt = select(EntityAlias).where(
        EntityAlias.entity_id == entity_id,
        EntityAlias.alias == alias,
    )
    row = session.execute(stmt).scalar_one_or_none()
    if row is None:
        row = EntityAlias(entity_id=entity_id, alias=alias)
        session.add(row)
        session.flush()
    return row


def sync_aliases_to_db(session: Session, resolver: AliasResolver) -> dict[tuple[str, str], Entity]:
    """Idempotently sync all canonical entities and aliases from resolver to DB."""
    entities: dict[tuple[str, str], Entity] = {}
    for canonical_name, entity_type, aliases in resolver.canonical_entries():
        entity = upsert_entity(session, canonical_name, entity_type)
        entities[(canonical_name, entity_type)] = entity
        for alias in aliases:
            upsert_entity_alias(session, entity.id, alias)
    return entities
