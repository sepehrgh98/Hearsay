"""Append-only activity metadata for the local editorial desk."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import class_row
from psycopg.types.json import Jsonb

type AuditAction = Literal[
    "business.created",
    "business.location_selected",
    "business.deleted",
    "fact.added",
    "fact.edited",
    "fact.removed",
    "disagreement.resolved",
    "sheet.confirmed",
    "suggestion.accepted",
    "suggestion.ignored",
    "review_created",
    "approve",
    "reject",
    "send_back",
    "override_saved",
    "assistant_question",
    "memory_forgotten",
    "memory_paused",
    "memory_resumed",
    "memory_deleted",
    "connector_action_proposed",
    "connector_action_run",
    "connector_action_result",
    "quick_check",
    "mcp_tool",
    "injection_detected",
    "admin_login",
    "limit_hit",
    "editor_invited",
    "editor_disabled",
    "editor_login",
    "editor_login_failed",
    "editor_logout",
    "password_set",
    "password_reset_requested",
]


@dataclass(frozen=True)
class Attribution:
    actor: str = "local"
    ip_hash: str | None = None


_LOCAL = Attribution()
attribution = ContextVar("audit_attribution", default=_LOCAL)


@contextmanager
def mcp_actor():
    token = attribution.set(replace(attribution.get(), actor="mcp"))
    try:
        yield
    finally:
        attribution.reset(token)


@dataclass(frozen=True)
class AuditEvent:
    id: int
    at: datetime
    actor: str
    action: AuditAction
    review_id: UUID | None
    version: int | None
    details: dict[str, str | int]
    ip_hash: str | None
    actor_label: str


async def append_event(
    conn: AsyncConnection,
    action: AuditAction,
    *,
    review_id: UUID | None = None,
    version: int | None = None,
    details: dict[str, str | int] | None = None,
    actor: str | None = None,
) -> None:
    context = attribution.get()
    await conn.execute(
        """
        INSERT INTO audit_events (actor, action, review_id, version, details, ip_hash)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (review_id, version) WHERE action = 'injection_detected' DO NOTHING
        """,
        (actor or context.actor, action, review_id, version, Jsonb(details or {}), context.ip_hash),
    )


class AuditRepository:
    def __init__(self, database_url: str) -> None:
        self._database_url = database_url

    async def record(
        self,
        action: AuditAction,
        *,
        review_id: UUID | None = None,
        version: int | None = None,
        details: dict[str, str | int] | None = None,
        actor: str | None = None,
    ) -> None:
        async with await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn:
            await append_event(
                conn, action, review_id=review_id, version=version, details=details, actor=actor
            )

    async def list_events(
        self,
        *,
        action: AuditAction | None,
        review_id: UUID | None,
        limit: int,
        before: int | None,
        actor: str | None = None,
    ) -> list[AuditEvent]:
        async with (
            await AsyncConnection.connect(self._database_url, connect_timeout=5) as conn,
            conn.cursor(row_factory=class_row(AuditEvent)) as cursor,
        ):
            await cursor.execute(
                """
                WITH page AS (
                    SELECT id, at, actor, action, review_id, version, details, ip_hash
                    FROM audit_events
                    WHERE (%s::text IS NULL OR action = %s)
                      AND (%s::uuid IS NULL OR review_id = %s)
                      AND (%s::bigint IS NULL OR id < %s)
                      AND (%s::text IS NULL OR actor = %s
                          OR ('editor:' || (details->>'editor_id')) = %s)
                    ORDER BY id DESC LIMIT %s
                )
                SELECT page.*, COALESCE(editor.email, CASE page.actor
                    WHEN 'admin' THEN 'Admin'
                    WHEN 'worker' THEN 'Worker'
                    WHEN 'mcp' THEN 'MCP'
                    WHEN 'local' THEN 'Local'
                    WHEN 'visitor' THEN 'Guest'
                    ELSE CASE WHEN page.actor LIKE 'editor:%%' THEN 'Editor'
                        ELSE 'Guest · ' || left(page.actor, 8) END
                    END) AS actor_label
                FROM page LEFT JOIN editor_accounts editor
                    ON editor.id = CASE WHEN page.actor
                        ~ '^editor:[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
                        THEN substring(page.actor FROM 8)::uuid END
                ORDER BY page.id DESC
                """,
                (action, action, review_id, review_id, before, before, actor, actor, actor, limit),
            )
            return await cursor.fetchall()
