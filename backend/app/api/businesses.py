"""Owner-only business management. Serialize all writes on the parent row."""

from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg import AsyncConnection
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from app.api.connectors import owner
from app.api.deps import get_settings_from_app
from app.business.coverage import coverage
from app.business.decisions import OwnerFact, write_owner
from app.business.fetch import Site
from app.business.merge import conflicts, group, merge
from app.business.sentences import paste
from app.security.audit import append_event
from app.storage.business_facts import Missing, Sheet, Stale, source_row
from app.storage.businesses import BusinessStore

router = APIRouter(prefix="/businesses", tags=["businesses"])
type Mode = Literal["agentic", "deterministic"]


class NewBusiness(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=200)
    website: str = Field(max_length=2048)
    business_type: Literal["restaurant", "bakery", "cafe", "café", "shop", "other"]
    city: str = Field(min_length=1, max_length=200)


class Read(BaseModel):
    mode: Mode = "agentic"


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_id: UUID


class Pasted(BaseModel):
    text: str = Field(min_length=1, max_length=2_000_000)


def access(request: Request, response: Response) -> tuple[str, UUID | None]:
    settings = get_settings_from_app(request)
    editor = owner(request, settings)
    response.headers["Cache-Control"] = "no-store"
    if not settings.database_url:
        raise HTTPException(503, "Business storage is unavailable.")
    return settings.database_url.get_secret_value(), editor


Access = Annotated[tuple[str, UUID | None], Depends(access)]


async def locked(bid: UUID, user: Access) -> AsyncIterator[Sheet]:
    url, editor = user
    try:
        async with await AsyncConnection.connect(url, connect_timeout=5) as conn:
            sheet = Sheet(conn, bid, editor)
            await sheet.load()
            yield sheet
    except Missing:
        raise HTTPException(404, "Not found.") from None
    except Stale as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError:
        raise HTTPException(422, "Check the value and try again.") from None


Current = Annotated[Sheet, Depends(locked, scope="function")]


def editing(sheet: Current, revision: int) -> Sheet:
    if revision != sheet.revision:
        raise HTTPException(409, "Refresh the fact sheet before saving.")
    return sheet


Editing = Annotated[Sheet, Depends(editing, scope="function")]


@router.post("", status_code=201)
async def create(body: NewBusiness, user: Access):
    try:
        url = Site(body.website).start
    except (ValueError, httpx.InvalidURL):
        raise HTTPException(422, "Enter a public website address.") from None
    return await BusinessStore(user[0]).create(
        user[1], name=body.name, website=str(url), city=body.city, business_type=body.business_type
    )


@router.get("")
async def businesses(user: Access):
    return await BusinessStore(user[0]).list(user[1])


@router.get("/{bid}")
async def business(sheet: Current):
    return sheet.business


@router.delete("/{bid}", status_code=204)
async def delete(bid: UUID, user: Access) -> Response:
    if not await BusinessStore(user[0]).delete(user[1], bid):
        raise HTTPException(404, "Not found.")
    return Response(status_code=204)


async def queue(sheet: Sheet, mode: Mode, text: str | None = None) -> dict[str, UUID]:
    if await sheet.children("""SELECT to_jsonb(id) FROM business_read_jobs
        WHERE business_id=%s AND status IN ('queued','running')"""):
        raise Stale("A read is already in progress.")
    job = uuid4()
    source = paste(text) if text is not None else None
    if source and not source.sentences:
        raise ValueError
    state = dict(
        start_revision=sheet.revision,
        paste_id=source.doc_id if source else None,
        schema_version=4,
        locations=sheet.location_state().model_dump(mode="json"),
    )
    await sheet.conn.execute(
        """INSERT INTO business_read_jobs(id,business_id,mode,state)
        VALUES (%s,%s,%s,%s)""",
        (job, sheet.bid, mode, Jsonb(state)),
    )
    if source:
        await source_row(sheet.conn, sheet.bid, source, job)
    return {"job_id": job}


@router.put("/{bid}/location")
async def select_location(sheet: Editing, body: Selection):
    return await sheet.select_location(body.candidate_id)


@router.post("/{bid}/reads", status_code=202)
async def read(sheet: Current, body: Read | None = None):
    return await queue(sheet, body.mode if body else "agentic")


@router.get("/{bid}/reads")
async def latest_read(sheet: Current):
    jobs = await sheet.children("""SELECT (to_jsonb(j)-'state')||jsonb_build_object(
        'location_counts',state->'locations'->'counts',
        'complete',state->'complete','skipped',state->'skipped',
        'sections_done',state->'sections_done','omitted_lines',state->'omitted_lines',
        'missing',state->'missing','warnings',state->'warnings',
        'pasted',state->>'paste_id' IS NOT NULL)
        FROM business_read_jobs j WHERE business_id=%s ORDER BY created_at DESC LIMIT 1""")
    return jobs[0] if jobs else None


@router.get("/{bid}/reads/{job_id}")
async def progress(sheet: Current, job_id: UUID):
    return await sheet.one(
        """SELECT (to_jsonb(j)-'state')||jsonb_build_object(
        'location_counts',state->'locations'->'counts',
        'complete',state->'complete','skipped',state->'skipped',
        'sections_done',state->'sections_done','omitted_lines',state->'omitted_lines',
        'warnings',state->'warnings','missing',state->'missing','rejected',state->'rejected',
        'rejected_groups',state->'rejected_groups')
        FROM business_read_jobs j WHERE business_id=%s AND id=%s""",
        job_id,
    )


@router.post("/{bid}/sources", status_code=202)
async def add_source(sheet: Current, body: Pasted):
    return await queue(sheet, "deterministic", body.text)


@router.get("/{bid}/sources")
async def sources(sheet: Current):
    return await sheet.children("""SELECT to_jsonb(s)-'sentences' FROM business_sources s
        WHERE business_id=%s ORDER BY read_at DESC,id""")


@router.get("/{bid}/sources/{sid}")
async def source(sheet: Current, sid: UUID):
    return await sheet.one(
        "SELECT to_jsonb(s) FROM business_sources s WHERE business_id=%s AND id=%s", sid
    )


@router.get("/{bid}/facts")
async def facts(sheet: Current) -> dict[str, Any]:
    return dict(
        revision=sheet.revision,
        location_choices=sheet.business["location_choices"],
        selected_location=sheet.business["selected_location"],
        multiple_locations=sheet.business["multiple_locations"],
        location_revision=sheet.business["location_revision"],
        confirmed_address=sheet.confirmed_addresses()[0]
        if len(sheet.confirmed_addresses()) == 1
        else None,
        version=sheet.version,
        changed=sheet.latest is None
        or sheet.latest["facts"]
        != [f.model_dump(mode="json") for f in merge(sheet.facts.values())],
        confirmed_at=sheet.latest["confirmed_at"] if sheet.latest else None,
        facts=list(sheet.facts.values()),
        disagreements=conflicts(sheet.facts.values()),
        coverage=coverage(sheet.business["business_type"], sheet.facts.values()),
    )


@router.post("/{bid}/facts")
async def add(sheet: Editing, body: OwnerFact):
    return await write_owner(sheet, body)


@router.patch("/{bid}/facts/{fid}")
async def edit(sheet: Editing, fid: UUID, body: OwnerFact):
    return await write_owner(sheet, body, fid)


@router.delete("/{bid}/facts/{fid}")
async def remove(sheet: Editing, fid: UUID):
    await sheet.remove(fid)
    return await sheet.audit("fact.removed", fact_id=str(fid))


@router.post("/{bid}/disagreements/{key}/resolve")
async def resolve(
    sheet: Editing, key: str, fact_id: UUID | None = None, body: OwnerFact | None = None
):
    if fact_id and body is None:
        return await sheet.resolve(key, fact_id)
    options = conflicts(sheet.facts.values()).get(key)
    if (
        not options
        or not body
        or fact_id
        or body.category != options[0].category
        or (body.name.casefold() != options[0].name.casefold())
    ):
        raise Stale("Choose a value for this disagreement.")
    ids = [fid for fid, f in sheet.facts.items() if group(f) == key]
    for fid in ids[1:]:
        await sheet.remove(fid)
    await write_owner(sheet, body, ids[0])
    await append_event(
        sheet.conn,
        "disagreement.resolved",
        details={"business_id": str(sheet.bid), "group": key, "fact_id": str(ids[0])},
    )
    return {"revision": sheet.revision}


@router.post("/{bid}/confirm")
async def confirm(sheet: Editing):
    return await sheet.confirm()


@router.get("/{bid}/versions")
async def versions(sheet: Current):
    return await sheet.children("""SELECT to_jsonb(v)-'facts' FROM fact_sheet_versions v
        WHERE business_id=%s ORDER BY version DESC""")


@router.get("/{bid}/versions/{number}")
async def version(sheet: Current, number: int):
    return await sheet.one(
        """SELECT to_jsonb(v) FROM fact_sheet_versions v
        WHERE business_id=%s AND version=%s""",
        number,
    )


@router.get("/{bid}/suggestions")
async def suggestions(sheet: Current):
    return await sheet.children("""SELECT to_jsonb(s) FROM business_suggestions s
        WHERE business_id=%s AND status='pending' ORDER BY created_at,id""")


@router.post("/{bid}/suggestions/{sid}/accept")
async def accept(sheet: Editing, sid: UUID):
    return await sheet.suggestion(sid, True)


@router.post("/{bid}/suggestions/{sid}/ignore")
async def ignore(sheet: Editing, sid: UUID):
    return await sheet.suggestion(sid, False)
