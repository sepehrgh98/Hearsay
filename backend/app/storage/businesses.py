"""Business storage for a verified editor or the trusted local user (None)."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import class_row, dict_row

from app.business.models import Source
from app.security.audit import append_event


@dataclass(frozen=True)
class Business:
    id: UUID
    name: str
    website: str
    business_type: str
    city: str
    created_at: datetime


class BusinessStore:
    def __init__(self, database_url: str) -> None:
        self._database_url = database_url

    async def create(
        self, editor_id: UUID | None, *, name: str, website: str, business_type: str, city: str
    ) -> Business:
        async with (
            await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn,
            conn.cursor(row_factory=class_row(Business)) as cursor,
        ):
            await cursor.execute(
                """
                INSERT INTO businesses (editor_id, name, website, business_type, city)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id, name, website, business_type, city, created_at
            """,
                (editor_id, name, website, business_type, city),
            )
            business = await cursor.fetchone()
            assert business is not None
            await append_event(conn, "business.created", details={"business_id": str(business.id)})
            return business

    async def list(self, editor_id: UUID | None) -> list[Business]:
        async with (
            await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn,
            conn.cursor(row_factory=class_row(Business)) as cursor,
        ):
            await cursor.execute(
                """
                SELECT id, name, website, business_type, city, created_at FROM businesses
                WHERE editor_id IS NOT DISTINCT FROM %s ORDER BY created_at, id
            """,
                (editor_id,),
            )
            return await cursor.fetchall()

    async def sheet(self, editor_id: UUID | None, business_id: UUID) -> dict[str, object] | None:
        """Read the draft and latest confirmation in one consistent snapshot."""
        async with (
            await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn,
            conn.cursor(row_factory=dict_row) as cursor,
        ):
            await cursor.execute(
                """
                SELECT b.id, b.name, b.website, b.business_type, b.city,
                    ARRAY(SELECT to_jsonb(s) FROM business_sources s
                          WHERE s.business_id = b.id ORDER BY s.read_at, s.id) AS sources,
                    ARRAY(SELECT to_jsonb(f) FROM business_facts f
                          WHERE f.business_id = b.id AND f.status != 'removed'
                          ORDER BY f.category, f.name, f.id) AS facts,
                    (SELECT to_jsonb(v) FROM fact_sheet_versions v
                     WHERE v.business_id = b.id ORDER BY v.version DESC LIMIT 1) AS confirmed
                FROM businesses b WHERE b.id = %s AND b.editor_id IS NOT DISTINCT FROM %s
            """,
                (business_id, editor_id),
            )
            return await cursor.fetchone()

    async def delete(self, editor_id: UUID | None, business_id: UUID) -> bool:
        async with await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn:
            cursor = await conn.execute(
                "DELETE FROM businesses WHERE id = %s AND editor_id IS NOT DISTINCT FROM %s",
                (business_id, editor_id),
            )
            if cursor.rowcount:
                await append_event(
                    conn, "business.deleted", details={"business_id": str(business_id)}
                )
            return cursor.rowcount == 1

    async def save_source(self, editor_id: UUID | None, business_id: UUID, source: Source) -> bool:
        """Append a snapshot without altering previous evidence or confirmed sheets."""
        async with await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn:
            cursor = await conn.execute(
                """
                INSERT INTO business_sources
                    (id,business_id,address,kind,fingerprint,title,sentences,read_status,warnings)
                SELECT %s,id,%s,%s,%s,%s,%s,%s,%s FROM businesses
                WHERE id=%s AND editor_id IS NOT DISTINCT FROM %s
            """,
                (
                    UUID(source.doc_id),
                    source.address,
                    source.kind,
                    source.fingerprint,
                    source.title,
                    source.sentences,
                    source.read_status,
                    source.warnings,
                    business_id,
                    editor_id,
                ),
            )
            return cursor.rowcount == 1
