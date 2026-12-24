"""Business transactions lock the owner-scoped parent before reading or changing children."""

from typing import Any, LiteralString
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from app.business.locations import Address, Candidate, Locations, address
from app.business.merge import DraftFact, conflicts, group, identity, merge, union_evidence
from app.business.models import Fact, Source
from app.security.audit import AuditAction, append_event


class Missing(Exception):
    pass


class Stale(Exception):
    pass


async def rows(conn: AsyncConnection, query: LiteralString, *args: object) -> list[dict[str, Any]]:
    cursor = await conn.execute(query, args)
    return [row[0] for row in await cursor.fetchall()]


async def source_row(
    conn: AsyncConnection, bid: UUID, source: Source, job: UUID | None = None
) -> None:
    await conn.execute(
        """
        INSERT INTO business_sources
            (id,business_id,job_id,address,kind,fingerprint,title,sentences,read_status,warnings)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    """,
        (
            source.doc_id,
            bid,
            job,
            source.address,
            source.kind,
            source.fingerprint,
            source.title,
            source.sentences,
            source.read_status,
            source.warnings,
        ),
    )


class Sheet:
    def __init__(self, conn: AsyncConnection, bid: UUID, owner: UUID | None):
        self.conn = conn
        self.bid = bid
        self.owner = owner
        self.actor = str(owner or "local")
        self.facts: dict[UUID, DraftFact] = {}

    async def load(self) -> None:
        business = await rows(
            self.conn,
            """
            SELECT to_jsonb(b) FROM businesses b WHERE id=%s
            AND editor_id IS NOT DISTINCT FROM %s FOR UPDATE
        """,
            self.bid,
            self.owner,
        )
        if not business:
            raise Missing
        self.business = business[0]
        self.revision = int(self.business["revision"])
        for row in await rows(
            self.conn,
            """
            SELECT to_jsonb(f) FROM business_facts f WHERE business_id=%s
            AND status!='removed' ORDER BY changed_at,id
        """,
            self.bid,
        ):
            fact = DraftFact.model_validate({**row, "origin": row["status"], "status": "found"})
            self.facts[fact.id] = fact
        versions = await rows(
            self.conn,
            """SELECT to_jsonb(v) FROM fact_sheet_versions v
            WHERE business_id=%s ORDER BY version DESC LIMIT 1""",
            self.bid,
        )
        self.latest = versions[0] if versions else None
        self.version = int(self.latest["version"]) if self.latest else 0

    async def children(self, query: LiteralString, *args: object) -> list[dict[str, Any]]:
        return await rows(self.conn, query, self.bid, *args)

    async def one(self, query: LiteralString, *args: object) -> dict[str, Any]:
        result = await self.children(query, *args)
        if not result:
            raise Missing
        return result[0]

    def fact(self, fid: UUID) -> DraftFact:
        if fid not in self.facts:
            raise Missing
        return self.facts[fid]

    async def bump(self) -> int:
        await self.conn.execute(
            "UPDATE businesses SET revision=revision+1 WHERE id=%s", (self.bid,)
        )
        self.revision += 1
        return self.revision

    async def audit(self, action: AuditAction, **details: str | int) -> dict[str, int]:
        await append_event(self.conn, action, details={"business_id": str(self.bid), **details})
        return {"revision": await self.bump()}

    def confirmed_addresses(self) -> list[str]:
        return [
            f["display_value"]
            for f in (self.latest or {}).get("facts", [])
            if f["category"] == "basics" and f["name"] == "address"
        ]

    def location_target(self) -> Address | None:
        selected = self.business["selected_location"]
        if selected:
            return Candidate.model_validate(selected).key
        confirmed = self.confirmed_addresses()
        return address(confirmed[0]) if len(confirmed) == 1 else None

    def location_state(self) -> Locations:
        return Locations(
            target=self.location_target(),
            revision=self.business["location_revision"],
            multiple=self.business["multiple_locations"] or len(self.confirmed_addresses()) > 1,
        )

    async def retire_branch_work(self) -> None:
        await self.supersede()
        if not self.latest:
            # Keep manual additions and edits. The source and job retain the read history.
            await self.conn.execute(
                """UPDATE business_facts SET status='removed',changed_at=now(),
                changed_by='location' WHERE business_id=%s
                AND status='found' AND changed_by='reader'""",
                (self.bid,),
            )
            self.facts = {
                k: f
                for k, f in self.facts.items()
                if f.origin != "found" or f.changed_by != "reader"
            }

    async def record_locations(self, scope: Locations, partial: bool) -> None:
        if scope.multiple and not self.business["multiple_locations"]:
            await self.retire_branch_work()
        choices = {c.key: c for c in scope.choices}
        if partial:
            for raw in self.business["location_choices"]:
                old = Candidate.model_validate(raw)
                choices.setdefault(old.key, old)
        await self.conn.execute(
            """UPDATE businesses SET location_choices=%s,
            multiple_locations=%s WHERE id=%s""",
            (
                Jsonb([c.model_dump() for c in list(choices.values())[:100]]),
                scope.multiple,
                self.bid,
            ),
        )

    async def select_location(self, cid: UUID) -> dict[str, int]:
        raw = next((c for c in self.business["location_choices"] if c["id"] == str(cid)), None)
        if not raw:
            raise Missing
        choice = Candidate.model_validate(raw)
        sid, idx = choice.citation[1:-1].split(":")
        source = await self.one(
            """SELECT to_jsonb(s) FROM business_sources s
            WHERE business_id=%s AND id=%s AND read_status='ok'""",
            UUID(sid),
        )
        if not 0 <= int(idx) < len(source["sentences"]):
            raise Missing
        line = source["sentences"][int(idx)]
        if choice.label != line or address(line) != choice.key:
            raise Stale("Address changed. Read again.")
        if any(
            not choice.key.city
            and choice.key.matches(Candidate.model_validate(c).key)
            and c["key"]["city"]
            for c in self.business["location_choices"]
        ):
            raise Stale("Choose an address with a city.")
        target = self.location_target()
        if self.latest and (
            (target and not target.matches(choice.key))
            or (self.confirmed_addresses() and not target)
        ):
            raise Stale("Create a separate business for a different location.")
        if self.business["selected_location"] == raw:
            return {"revision": self.revision}
        await self.retire_branch_work()
        await self.conn.execute(
            """UPDATE businesses SET selected_location=%s,
            location_revision=location_revision+1,multiple_locations=true WHERE id=%s""",
            (Jsonb(raw), self.bid),
        )
        return await self.audit("business.location_selected", candidate_id=str(cid))

    async def put(self, f: DraftFact) -> None:
        await self.conn.execute(
            """
            INSERT INTO business_facts AS old
                (id,business_id,category,name,display_value,standard_value,citations,status,changed_by,evidence_groups)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT(id) DO UPDATE SET category=excluded.category,name=excluded.name,
                display_value=excluded.display_value,standard_value=excluded.standard_value,
                evidence_groups=excluded.evidence_groups,
                citations=excluded.citations,status=excluded.status,changed_by=excluded.changed_by,
                changed_at=now() WHERE old.business_id=excluded.business_id
        """,
            (
                f.id,
                self.bid,
                f.category,
                f.name,
                f.display_value,
                Jsonb(f.standard_value),
                f.citations,
                f.origin,
                f.changed_by,
                Jsonb([g.model_dump() for g in f.evidence_groups]) if f.evidence_groups else None,
            ),
        )
        self.facts[f.id] = f

    async def remove(self, fid: UUID) -> None:
        self.fact(fid)
        await self.conn.execute(
            """UPDATE business_facts SET status='removed',changed_at=now(),
            changed_by=%s WHERE business_id=%s AND id=%s""",
            (self.actor, self.bid, fid),
        )
        del self.facts[fid]

    async def resolve(self, key: str, chosen: UUID) -> dict[str, int]:
        if key not in conflicts(self.facts.values()) or group(self.fact(chosen)) != key:
            raise Stale("Choose one of the conflicting facts.")
        for fid, f in list(self.facts.items()):
            if group(f) == key and fid != chosen:
                await self.remove(fid)
        return await self.audit("disagreement.resolved", fact_id=str(chosen), group=key)

    async def confirm(self) -> dict[str, int]:
        target = self.location_target()
        if target:
            for fact in self.facts.values():
                if fact.category == "basics" and fact.name == "address":
                    key = address(fact.display_value)
                    if not key or not target.matches(key):
                        raise Stale("Create a separate business for a different location.")
        if not self.facts or conflicts(self.facts.values()):
            raise Stale("Add facts and resolve disagreements first.")
        current = [f.model_dump(mode="json") for f in merge(self.facts.values())]
        if self.latest and self.latest["facts"] == current:
            raise Stale("There are no changes to confirm.")
        await self.conn.execute(
            """INSERT INTO fact_sheet_versions
            (business_id,version,confirmed_by,facts) VALUES (%s,%s,%s,%s)""",
            (self.bid, self.version + 1, self.actor, Jsonb(current)),
        )
        await self.supersede()
        result = await self.audit("sheet.confirmed", version=self.version + 1, count=len(current))
        return {**result, "version": self.version + 1}

    async def supersede(self) -> None:
        await self.conn.execute(
            """UPDATE business_suggestions SET status='superseded',
            resolved_at=now() WHERE business_id=%s AND status='pending'""",
            (self.bid,),
        )

    async def suggestion(self, sid: UUID, accept: bool) -> dict[str, int]:
        row = await self.one(
            """SELECT to_jsonb(s) FROM business_suggestions s
            WHERE business_id=%s AND id=%s AND status='pending' AND base_version=%s""",
            sid,
            self.version,
        )
        if accept:
            f = DraftFact.model_validate(row["suggested_fact"])
            if row["fact_id"]:
                if UUID(row["fact_id"]) not in self.facts:
                    raise Stale("This fact was removed.")
                old = self.fact(UUID(row["fact_id"]))
                if (
                    group(old) != group(f)
                    or self.latest
                    and not any(
                        item == old.model_dump(mode="json") for item in self.latest["facts"]
                    )
                ):
                    raise Stale("Review the edited fact first.")
                f.id = old.id
            if any(identity(item) == identity(f) for item in self.facts.values()):
                raise Stale("This fact is already in the draft.")
            f.changed_by = self.actor
            await self.put(f)
        await self.conn.execute(
            """UPDATE business_suggestions SET status=%s,resolved_at=now()
            WHERE business_id=%s AND id=%s""",
            ("accepted" if accept else "ignored", self.bid, sid),
        )
        return await self.audit(
            "suggestion.accepted" if accept else "suggestion.ignored", suggestion_id=str(sid)
        )

    async def publish(
        self, job: UUID, incoming: list[Fact], pasted: bool, *, partial: bool = False
    ) -> list[str]:
        """Never mutate confirmed data. Compare new evidence with the frozen baseline."""
        baseline = (
            [DraftFact.model_validate(item) for item in self.latest["facts"]]
            if self.latest
            else list(self.facts.values())
        )
        existing = {identity(f): f for f in baseline}
        known = {group(f): f for f in baseline}
        missing = set(known)
        pending = {}
        ignored = set()
        if self.latest and not pasted and not partial:
            await self.supersede()
        elif partial and self.latest:
            for row in await self.children(
                """SELECT to_jsonb(s) FROM business_suggestions s
                WHERE business_id=%s AND base_version=%s
                AND status IN ('pending','ignored','accepted')""",
                self.version,
            ):
                proposal = Fact.model_validate(row["suggested_fact"])
                if row["status"] == "pending":
                    pending[identity(proposal)] = (row["id"], proposal)
                else:
                    ignored.add(identity(proposal))
            ignored.update(identity(f) for f in self.facts.values())
        if partial:
            for row in await self.children("""SELECT to_jsonb(f) FROM business_facts f
                WHERE business_id=%s AND status='removed' AND changed_by!='location'"""):
                ignored.add(identity(Fact.model_validate({**row, "status": "found"})))
        for fact in merge(incoming):
            key = group(fact)
            missing.discard(key)
            if identity(fact) in ignored:
                continue
            if previous := pending.get(identity(fact)):
                sid, proposal = previous
                updated = merge([proposal, fact])[0]
                await self.conn.execute(
                    """UPDATE business_suggestions SET suggested_fact=%s
                    WHERE business_id=%s AND id=%s AND status='pending'""",
                    (Jsonb(updated.model_dump(mode="json")), self.bid, sid),
                )
                continue
            old = existing.get(identity(fact))
            if old:
                if not self.latest:
                    union_evidence(old, fact)
                    await self.put(old)
                continue
            if not self.latest:
                await self.put(DraftFact.model_validate(fact.model_dump()))
                continue
            await self.conn.execute(
                """INSERT INTO business_suggestions
                (business_id,job_id,fact_id,base_version,suggested_fact)
                VALUES (%s,%s,%s,%s,%s)""",
                (
                    self.bid,
                    job,
                    known[key].id if key in known else None,
                    self.version,
                    Jsonb(fact.model_dump(mode="json")),
                ),
            )
        await self.bump()
        return (
            sorted(known[k].name for k in missing)
            if self.latest and not pasted and not partial
            else []
        )
