import asyncio
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from psycopg import AsyncConnection
from pydantic import SecretStr

from app.api.businesses import router
from app.business.reader import Reader
from app.connectors.network import DemoConnectorTransport
from app.core.config import Settings
from app.llm.base import LLMOutputError, LLMTransientError
from app.observability.client import ObservedClient
from app.observability.ledger import Ledger
from app.security.workspaces import WorkspaceScope, workspace_scope
from app.storage.business_jobs import claim, finish
from app.storage.reviews import ReviewRepository
from app.workflows.business_collection import Collection, run_next
from tests.support.fakes import FakeLLM

pytestmark = pytest.mark.integration
BAKERY = Path(__file__).parents[1] / "business/bakery"
BUSINESS = dict(
    name="Rosa", website="https://rosa.invalid/", business_type="bakery", city="Toronto"
)


def api(url: str) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(router)
    app.state.settings = Settings.model_construct(database_url=SecretStr(url), demo_mode=True)
    return httpx.AsyncClient(base_url="http://localhost", transport=httpx.ASGITransport(app=app))


async def editors(url: str) -> tuple[UUID, UUID]:
    await ReviewRepository(url).initialize()
    owner, other = uuid4(), uuid4()
    async with await AsyncConnection.connect(url) as conn:
        await conn.execute(
            """INSERT INTO editor_accounts(id,email)
            VALUES (%s,'owner@rosa.invalid'),(%s,'other@rosa.invalid')""",
            (owner, other),
        )
    return owner, other


def bakery(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    paths = []

    async def request(self: DemoConnectorTransport, req: httpx.Request):
        paths.append(req.url.path)
        file = BAKERY / (req.url.path.strip("/") or "index.html")
        kind = "application/pdf" if file.suffix == ".pdf" else "text/html"
        return httpx.Response(200, headers={"content-type": kind}, content=file.read_bytes())

    monkeypatch.setattr(DemoConnectorTransport, "handle_async_request", request)
    return paths


def schedule(value: str, index: int):
    return {"facts": [dict(category="hours", name="hours", value=value, sentence_ids=[index])]}


async def test_lifecycle(database_url: str, monkeypatch: pytest.MonkeyPatch):
    owner, other = await editors(database_url)
    token = workspace_scope.set(WorkspaceScope(editor_id=owner))
    paths = bakery(monkeypatch)
    ledger = Ledger(database_url)
    bad = {"action": "read_page", "page_id": 999}
    fake = FakeLLM(
        [
            {"facts": []},
            bad,
            bad,
            schedule("Friday 7am–10pm", 2),
            {"facts": []},
            schedule("Friday 7am-11pm", 0),
            schedule("Friday 7am-9pm", 0),
        ]
    )
    model = ObservedClient(fake, ledger, Settings.model_construct())
    try:
        async with api(database_url) as client, ledger.run():
            created = await client.post("/businesses", json=BUSINESS)
            assert created.status_code == 201, created.text
            bid = created.json()["id"]
            base = f"/businesses/{bid}"
            job = (await client.post(base + "/reads")).json()["job_id"]
            assert (await client.post(base + "/reads")).status_code == 409
            # Interrupt after the homepage commits but before extraction.
            async with await AsyncConnection.connect(database_url, autocommit=True) as conn:
                current = await claim(conn)
                assert current and not await run_next(database_url, model)
                async with Reader(current.website) as reader:
                    graph = Collection(conn, current, model, reader)
                    await graph.read(await graph.route({"phase": "route"}))
            assert await run_next(database_url, model)
            assert paths.count("/") == 1
            progress = (await client.get(base + "/reads/" + job)).json()
            assert progress["status"] == "completed", progress
            assert progress["model_calls"] == 6
            assert "Using fixed page priorities." in progress["warnings"]
            draft = (await client.get(base + "/facts")).json()
            key, options = next(iter(draft["disagreements"].items()))
            assert len(options) == 2
            assert (await client.post(base + "/confirm?revision=1")).status_code == 409
            selected = options[0]["id"]
            resolved = await client.post(
                base + f"/disagreements/{key}/resolve?revision=1&fact_id={selected}"
            )
            assert resolved.status_code == 200, resolved.text
            assert (await client.post(base + "/confirm?revision=2")).json()["version"] == 1
            frozen = (await client.get(base + "/versions/1")).json()
            assert (
                await client.post(base + "/sources", json={"text": "Friday 7am-9pm"})
            ).status_code == 202
            assert await run_next(database_url, model)
            suggestions = (await client.get(base + "/suggestions")).json()
            sid = suggestions[0]["id"]
            assert (await client.get(base + "/facts")).json()["facts"] == frozen["facts"]
            assert (
                await client.post(base + f"/suggestions/{sid}/accept?revision=4")
            ).status_code == 200
            assert (await client.post(base + "/confirm?revision=4")).status_code == 409
            assert (await client.post(base + "/confirm?revision=5")).json()["version"] == 2
            assert (await client.get(base + "/versions/1")).json() == frozen
            assert len((await client.get(base + "/versions")).json()) == 2
            workspace_scope.set(WorkspaceScope(editor_id=other))
            for path in ("/facts", "/versions/1", "/reads/" + job, "/suggestions"):
                assert (await client.get(base + path)).status_code == 404
            assert (await client.delete(base)).status_code == 404
            assert (await client.post(base + "/confirm?revision=6")).status_code == 404
        async with await AsyncConnection.connect(database_url) as conn:
            cursor = await conn.execute(
                """SELECT count(*) FROM llm_calls WHERE business_id=%s
                AND business_job_id=%s""",
                (bid, job),
            )
            assert await cursor.fetchone() == (6,)
            cursor = await conn.execute(
                "SELECT count(*) FROM audit_events WHERE action='sheet.confirmed'"
            )
            assert await cursor.fetchone() == (2,)
    finally:
        workspace_scope.reset(token)


async def test_owner_changes(database_url: str):
    owner, _ = await editors(database_url)
    token = workspace_scope.set(WorkspaceScope(editor_id=owner))
    try:
        async with api(database_url) as client:
            base = "/businesses/" + (await client.post("/businesses", json=BUSINESS)).json()["id"]
            data = dict(category="services", name="parking", value="Yes")
            assert (await client.post(base + "/facts?revision=0", json=data)).status_code == 200
            f = (await client.get(base + "/facts")).json()["facts"][0]
            sid = f["citations"][0][1:].split(":")[0]
            assert (await client.get(base + "/sources/" + sid)).json()["title"] == "Owner"
            path = base + "/facts/" + f["id"]
            assert (
                await client.patch(path + "?revision=1", json={**data, "value": "No"})
            ).status_code == 200
            assert (await client.delete(path + "?revision=2")).status_code == 200
            assert not (await client.get(base + "/facts")).json()["facts"]
            assert (await client.delete(base)).status_code == 204
    finally:
        workspace_scope.reset(token)


async def test_website_reread(database_url: str, monkeypatch: pytest.MonkeyPatch):
    owner, _ = await editors(database_url)
    token = workspace_scope.set(WorkspaceScope(editor_id=owner))
    ledger = Ledger(database_url)
    model = ObservedClient(
        FakeLLM([schedule("Friday 7am-9pm", 0)]), ledger, Settings.model_construct()
    )

    async def request(self: DemoConnectorTransport, req: httpx.Request):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(
            200, headers={"content-type": "text/html"}, text="<p>Friday 7am-9pm</p>"
        )

    monkeypatch.setattr(DemoConnectorTransport, "handle_async_request", request)
    try:
        async with api(database_url) as client, ledger.run():
            base = "/businesses/" + (await client.post("/businesses", json=BUSINESS)).json()["id"]
            for revision, data in enumerate(
                [
                    dict(category="hours", name="friday", value="7am-10pm"),
                    dict(category="services", name="parking", value="Yes"),
                ]
            ):
                response = await client.post(base + f"/facts?revision={revision}", json=data)
                assert response.status_code == 200
            assert (await client.post(base + "/confirm?revision=2")).status_code == 200
            original = (await client.get(base + "/versions/1")).json()
            job = (await client.post(base + "/reads", json={"mode": "deterministic"})).json()[
                "job_id"
            ]
            assert await run_next(database_url, model)
            progress = (await client.get(base + "/reads/" + job)).json()
            assert progress["missing"] == ["parking"]
            suggestion = (await client.get(base + "/suggestions")).json()[0]
            assert suggestion["suggested_fact"]["name"] == "friday"
            path = base + "/suggestions/" + suggestion["id"] + "/ignore?revision=4"
            assert (await client.post(path)).status_code == 200
            assert (await client.get(base + "/facts")).json()["facts"] == original["facts"]
            assert (await client.get(base + "/versions/1")).json() == original
            assert (await client.get(base + "/suggestions")).json() == []
    finally:
        workspace_scope.reset(token)


async def test_custom_resolution_and_screen_metadata(database_url: str):
    owner, _ = await editors(database_url)
    token = workspace_scope.set(WorkspaceScope(editor_id=owner))
    try:
        async with api(database_url) as client:
            base = "/businesses/" + (await client.post("/businesses", json=BUSINESS)).json()["id"]
            assert (await client.get(base + "/reads")).json() is None
            data = dict(category="hours", name="friday")
            for revision, value in enumerate(["7am-8pm", "7am-9pm"]):
                result = await client.post(
                    base + f"/facts?revision={revision}", json={**data, "value": value}
                )
                assert result.is_success
            draft = (await client.get(base + "/facts")).json()
            key = next(iter(draft["disagreements"]))
            url = base + f"/disagreements/{key}/resolve?revision=2"
            assert (await client.post(url, json={**data, "value": "bad"})).status_code == 422
            assert (await client.get(base + "/facts")).json() == draft
            assert (await client.post(url, json={**data, "value": "7am-10pm"})).is_success
            assert (await client.post(base + "/confirm?revision=3")).is_success
            saved = (await client.get(base + "/facts")).json()
            assert saved["confirmed_at"] and not saved["changed"]
            assert len(saved["facts"]) == 1 and saved["facts"][0]["display_value"] == "7am-10pm"
            sources = (await client.get(base + "/sources")).json()
            assert len(sources) == 3 and "sentences" not in sources[0]
            job = (await client.post(base + "/reads")).json()
            assert (await client.get(base + "/reads")).json()["id"] == job["job_id"]
    finally:
        workspace_scope.reset(token)


def three_pages(monkeypatch: pytest.MonkeyPatch):
    async def request(self: DemoConnectorTransport, req: httpx.Request):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        links = (
            '<a href="/contact">Contact</a><a href="/menu">Menu</a>' if req.url.path == "/" else ""
        )
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text=f"<p>Friday 7am-9pm</p><p>Saturday 8am-9pm</p>{links}",
        )

    monkeypatch.setattr(DemoConnectorTransport, "handle_async_request", request)


def timeout_error():
    error = LLMTransientError("provider timeout")
    error.__cause__ = httpx.ReadTimeout("timeout")
    return error


async def test_partial_rereads(database_url: str, monkeypatch: pytest.MonkeyPatch):
    owner, _ = await editors(database_url)
    token = workspace_scope.set(WorkspaceScope(editor_id=owner))
    three_pages(monkeypatch)
    ledger = Ledger(database_url)
    fake = FakeLLM()
    model = ObservedClient(fake, ledger, Settings.model_construct())
    try:
        async with api(database_url) as client, ledger.run():
            base = "/businesses/" + (await client.post("/businesses", json=BUSINESS)).json()["id"]
            data = dict(category="services", name="parking", value="Yes")
            assert (await client.post(base + "/facts?revision=0", json=data)).is_success
            assert (await client.post(base + "/confirm?revision=1")).is_success
            frozen = (await client.get(base + "/versions/1")).json()
            suggestions = []
            for attempt in range(2):
                fake.add(
                    schedule("Friday 7am-9pm", 0), timeout_error(), schedule("Saturday 8am-9pm", 1)
                )
                jid = (await client.post(base + "/reads", json={"mode": "deterministic"})).json()[
                    "job_id"
                ]
                async with await AsyncConnection.connect(database_url, autocommit=True) as conn:
                    current = await claim(conn)
                    assert current
                    async with Reader(current.website) as reader:
                        await Collection(conn, current, model, reader).run()
                    await finish(conn, current)
                    await finish(conn, current)
                summary = (await client.get(base + "/reads/" + jid)).json()
                assert summary["status"] == "completed" and summary["complete"] is False
                assert summary["skipped"] == {"timeout": 1}
                assert summary["missing"] == [] and summary["facts_found"] == 2
                suggestions = (await client.get(base + "/suggestions")).json()
                assert len(suggestions) == 2
                assert all(
                    len(s["suggested_fact"]["citations"]) == 3 * (attempt + 1) for s in suggestions
                )
                assert (await client.get(base + "/versions/1")).json() == frozen
                assert (await client.get(base + "/facts")).json()["revision"] == 3 + attempt
            fake.add(*[LLMOutputError("bad output") for _ in range(3)])
            await client.post(base + "/reads", json={"mode": "deterministic"})
            await run_next(database_url, model)
            failed = (await client.get(base + "/reads")).json()
            assert failed["status"] == "completed" and failed["skipped"] == {"invalid_response": 3}
            assert not failed["complete"] and failed["facts_found"] == 2
            retained = (await client.get(base + "/suggestions")).json()
            assert len(retained) == 2
            assert all(len(s["suggested_fact"]["citations"]) == 9 for s in retained)
            assert (await client.get(base + "/versions/1")).json() == frozen
    finally:
        workspace_scope.reset(token)


@pytest.mark.parametrize("stop", ["restart", "expired", "edited"])
async def test_interrupted_read(database_url: str, monkeypatch: pytest.MonkeyPatch, stop: str):
    owner, _ = await editors(database_url)
    token = workspace_scope.set(WorkspaceScope(editor_id=owner))
    three_pages(monkeypatch)
    ledger = Ledger(database_url)
    fake = FakeLLM([schedule("Friday 7am-9pm", 0), schedule("Saturday 8am-9pm", 1)])
    model = ObservedClient(fake, ledger, Settings.model_construct())
    try:
        async with api(database_url) as client, ledger.run():
            base = "/businesses/" + (await client.post("/businesses", json=BUSINESS)).json()["id"]
            await client.post(base + "/reads", json={"mode": "deterministic"})
            async with await AsyncConnection.connect(database_url, autocommit=True) as conn:
                job = await claim(conn)
                assert job
                async with Reader(job.website) as reader:
                    graph = Collection(conn, job, model, reader)
                    await graph.evaluate(await graph.read(await graph.route({"phase": "route"})))
                    await graph.read(await graph.route({"phase": "route"}))
                    await graph.reserve()
                if stop == "expired":
                    await conn.execute(
                        """UPDATE business_read_jobs
                        SET started_at=now()-interval '16 minutes' WHERE id=%s""",
                        (job.id,),
                    )
            if stop == "edited":
                data = dict(category="services", name="parking", value="Yes")
                assert (await client.post(base + "/facts?revision=0", json=data)).is_success
            assert await run_next(database_url, model)
            summary = (await client.get(base + "/reads")).json()
            facts = (await client.get(base + "/facts")).json()["facts"]
            assert summary["complete"] is False
            if stop == "expired":
                assert summary["stop_reason"] == "time_limit" and len(facts) == 2
                assert summary["model_calls"] == 2 and len(fake.calls) == 1
            elif stop == "edited":
                assert summary["stop_reason"] == "business_changed"
                assert [f["name"] for f in facts] == ["parking"]
            else:
                assert summary["skipped"] == {"interrupted": 1} and len(facts) == 2
                assert summary["model_calls"] == 3 and len(fake.calls) == 2
    finally:
        workspace_scope.reset(token)


@pytest.mark.parametrize("deadline", [False, True])
async def test_planner_or_deadline(
    database_url: str, monkeypatch: pytest.MonkeyPatch, deadline: bool
):
    owner, _ = await editors(database_url)
    token = workspace_scope.set(WorkspaceScope(editor_id=owner))
    three_pages(monkeypatch)
    ledger = Ledger(database_url)
    if deadline:
        timer = asyncio.timeout(30)
        monkeypatch.setattr("app.workflows.business_collection.timeout", lambda seconds: timer)

        async def respond(call):
            if len(fake.calls) == 1:
                return schedule("Friday 7am-9pm", 0)
            timer.reschedule(asyncio.get_running_loop().time())
            await asyncio.sleep(5)
            raise AssertionError("expected cancellation")

        fake = FakeLLM(responder=respond)
    else:
        fake = FakeLLM(
            [schedule("Friday 7am-9pm", 0), timeout_error(), {"facts": []}, {"facts": []}]
        )
    model = ObservedClient(fake, ledger, Settings.model_construct())
    try:
        async with api(database_url) as client, ledger.run():
            base = "/businesses/" + (await client.post("/businesses", json=BUSINESS)).json()["id"]
            mode = "deterministic" if deadline else "agentic"
            jid = (await client.post(base + "/reads", json={"mode": mode})).json()["job_id"]
            assert await run_next(database_url, model)
            summary = (await client.get(base + "/reads")).json()
            assert summary["status"] == "completed" and summary["facts_found"] == 2
            if deadline:
                assert summary["stop_reason"] == "time_limit" and summary["skipped"] == {
                    "timeout": 1
                }
                assert summary["complete"] is False
            else:
                assert summary["complete"] and summary["model_calls"] == 4
                assert "Using fixed page priorities." in summary["warnings"]
        async with await AsyncConnection.connect(database_url) as conn:
            cur = await conn.execute(
                """SELECT count(*),count(*) FILTER(WHERE NOT ok)
                FROM llm_calls WHERE business_job_id=%s""",
                (jid,),
            )
            assert await cur.fetchone() == (2 if deadline else 4, 1)
    finally:
        workspace_scope.reset(token)


async def test_restart_at_each_boundary(database_url: str, monkeypatch: pytest.MonkeyPatch):
    """Reconnect between successful transitions, including an abandoned planner reservation."""
    owner, _ = await editors(database_url)
    token = workspace_scope.set(WorkspaceScope(editor_id=owner))
    three_pages(monkeypatch)
    ledger = Ledger(database_url)
    fake = FakeLLM([schedule("Friday 7am-9pm", 0), {"facts": []}, schedule("Saturday 8am-9pm", 1)])
    model = ObservedClient(fake, ledger, Settings.model_construct())
    try:
        async with api(database_url) as client, ledger.run():
            base = "/businesses/" + (await client.post("/businesses", json=BUSINESS)).json()["id"]
            await client.post(base + "/reads")
            for boundary in ["selected", "downloaded", "evaluated", "planner"]:
                async with await AsyncConnection.connect(database_url, autocommit=True) as conn:
                    job = await claim(conn)
                    assert job
                    async with Reader(job.website) as reader:
                        graph = Collection(conn, job, model, reader)
                        if boundary == "selected":
                            await graph.route({"phase": "route"})
                        elif boundary == "downloaded":
                            assert job.state.selected == BUSINESS["website"]
                            await graph.read({"phase": "read"})
                        elif boundary == "evaluated":
                            assert job.state.processing
                            await graph.evaluate({"phase": "extract"})
                        else:
                            assert len(job.state.facts) == 2 and not job.state.processing
                            await graph.reserve()
            assert await run_next(database_url, model)
            summary = (await client.get(base + "/reads")).json()
            assert summary["complete"] and summary["facts_found"] == 2
            assert summary["pages_read"] == 3 and summary["model_calls"] == 4
            assert len(fake.calls) == 3 and "Using fixed page priorities." in summary["warnings"]
    finally:
        workspace_scope.reset(token)


@pytest.mark.parametrize("interrupt", [False, True])
async def test_section_resume(database_url: str, interrupt: bool):
    owner, _ = await editors(database_url)
    token = workspace_scope.set(WorkspaceScope(editor_id=owner))
    ledger = Ledger(database_url)

    second_started = asyncio.Event()

    async def respond(call):
        if len(fake.calls) == 1:
            return schedule("Friday 7am-9pm", 0)
        if len(fake.calls) == 2:
            if interrupt:
                second_started.set()
                await asyncio.Event().wait()
            return timeout_error()
        return schedule("Saturday 8am-9pm", 49)

    fake = FakeLLM(responder=respond)
    model = ObservedClient(fake, ledger, Settings.model_construct())
    try:
        async with api(database_url) as client, ledger.run():
            base = "/businesses/" + (await client.post("/businesses", json=BUSINESS)).json()["id"]
            text = "Friday 7am-9pm\n" + "Bakery item\n" * 48 + "Saturday 8am-9pm"
            response = await client.post(base + "/sources", json={"text": text})
            assert response.is_success
            if interrupt:
                worker = asyncio.create_task(run_next(database_url, model))
                try:
                    await asyncio.wait_for(second_started.wait(), 10)
                finally:
                    worker.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await worker
                progress = (await client.get(base + "/reads")).json()
                assert progress["sections_done"] == 1 and progress["model_calls"] == 2
            assert await run_next(database_url, model)
            summary = (await client.get(base + "/reads")).json()
            assert summary["status"] == "completed" and summary["complete"] is False
            assert summary["pages_read"] == 1 and summary["sections_done"] == 2
            assert summary["model_calls"] == len(fake.calls) == 3
            assert summary["skipped"] == {("interrupted" if interrupt else "timeout"): 1}
            facts = (await client.get(base + "/facts")).json()["facts"]
            assert {fact["name"] for fact in facts} == {"friday", "saturday"}
            assert {fact["citations"][0].split(":")[-1] for fact in facts} == {"0]", "49]"}
    finally:
        workspace_scope.reset(token)


async def test_grouped_evidence_lifecycle(database_url: str):
    owner, _ = await editors(database_url)
    token = workspace_scope.set(WorkspaceScope(editor_id=owner))
    ledger = Ledger(database_url)
    proposal = dict(
        category="menu",
        name="Almond croissant",
        value="$5.50",
        evidence=[dict(item=0, price=1), dict(item=0, price=3)],
    )
    fake = FakeLLM(
        [{"facts": [proposal]}, {"facts": [proposal]}, {"facts": [dict(proposal, value="$6.00")]}]
    )
    model = ObservedClient(fake, ledger, Settings.model_construct())
    try:
        async with api(database_url) as client, ledger.run():
            base = "/businesses/" + (await client.post("/businesses", json=BUSINESS)).json()["id"]
            for _ in range(2):
                jid = (
                    await client.post(
                        base + "/sources", json={"text": "Almond croissant\n$5.50\nTart\n$4.00"}
                    )
                ).json()["job_id"]
                assert await run_next(database_url, model)
                progress = (await client.get(base + "/reads/" + jid)).json()
                assert progress["rejected_groups"] == {"ambiguous_pair": 1}
                assert progress["rejected"] == {}
            facts = (await client.get(base + "/facts")).json()["facts"]
            assert {f["name"] for f in facts} == {"Almond croissant", "Tart"}
            assert len(facts) == 2
            assert all(len(f["evidence_groups"]) == 2 and len(f["citations"]) == 4 for f in facts)
            assert (await client.post(base + "/confirm?revision=2")).is_success
            original = (await client.get(base + "/versions/1")).json()
            assert original["facts"] == facts
            assert not (await client.get(base + "/facts")).json()["changed"]
            await client.post(base + "/sources", json={"text": "Almond croissant\n$6.00"})
            assert await run_next(database_url, model)
            suggestion = (await client.get(base + "/suggestions")).json()[0]
            assert len(suggestion["suggested_fact"]["evidence_groups"]) == 1
            sid = suggestion["id"]
            assert (await client.post(base + f"/suggestions/{sid}/accept?revision=4")).is_success
            rows = (await client.get(base + "/facts")).json()["facts"]
            row = next(f for f in rows if f["name"] == "Almond croissant")
            assert row["evidence_groups"] == suggestion["suggested_fact"]["evidence_groups"]
            edit = dict(category="menu", name="Almond croissant", value="$7.00")
            assert (
                await client.patch(base + "/facts/" + row["id"] + "?revision=5", json=edit)
            ).is_success
            rows = (await client.get(base + "/facts")).json()["facts"]
            edited = next(f for f in rows if f["id"] == row["id"])
            assert not edited.get("evidence_groups") and len(edited["citations"]) == 1
            assert (await client.get(base + "/versions/1")).json() == original
    finally:
        workspace_scope.reset(token)


async def test_location_selection(database_url: str):
    owner, other = await editors(database_url)
    token = workspace_scope.set(WorkspaceScope(editor_id=owner))
    ledger = Ledger(database_url)
    text = "479 Broadview Ave\nFriday 7am-9pm\n343 King St East\nFriday 8am-9pm"
    answer = {
        "facts": schedule("Friday 7am-9pm", 1)["facts"] + schedule("Friday 8am-9pm", 3)["facts"]
    }
    model = ObservedClient(FakeLLM([answer] * 3), ledger, Settings.model_construct())
    try:
        async with api(database_url) as client, ledger.run():
            base = "/businesses/" + (await client.post("/businesses", json=BUSINESS)).json()["id"]

            async def read():
                assert (await client.post(base + "/sources", json={"text": text})).is_success

            async def draft():
                return (await client.get(base + "/facts")).json()

            await read()
            assert await run_next(database_url, model)
            sheet = await draft()
            assert sheet["multiple_locations"] and not sheet["facts"]
            choices = sheet["location_choices"]
            assert len(choices) == 2
            body = {"candidate_id": choices[0]["id"]}
            path = base + "/location?revision=1"
            workspace_scope.set(WorkspaceScope(editor_id=other))
            assert (await client.put(path, json=body)).status_code == 404
            workspace_scope.set(WorkspaceScope(editor_id=owner))
            assert (await client.put(path, json={"candidate_id": str(uuid4())})).status_code == 404
            assert (await client.put(path, json={**body, "label": "fake"})).status_code == 422
            await read()
            assert (await client.put(path, json=body)).is_success
            assert (await client.put(path, json=body)).status_code == 409
            assert await run_next(database_url, model)
            assert (await client.get(base + "/reads")).json()["stop_reason"] == "business_changed"
            assert not (await draft())["facts"]
            await read()
            assert await run_next(database_url, model)
            sheet = await draft()
            assert not sheet["disagreements"] and len(sheet["facts"]) == 2
            assert {f["display_value"] for f in sheet["facts"]} == {
                "479 Broadview Ave",
                "Friday 7am-9pm",
            }
            fact = next(f for f in sheet["facts"] if f["name"] == "friday")
            assert fact["display_value"] == "Friday 7am-9pm"
            assert fact["evidence_groups"][0]["location"].endswith(":0]")
            assert fact["evidence_groups"][0]["line"].endswith(":1]")
            assert (await client.post(base + "/confirm?revision=3")).is_success
            wrong = {"candidate_id": sheet["location_choices"][1]["id"]}
            assert (await client.put(base + "/location?revision=4", json=wrong)).status_code == 409
            assert (await draft())["selected_location"]["label"] == "479 Broadview Ave"
        async with await AsyncConnection.connect(database_url) as conn:
            cur = await conn.execute(
                "SELECT count(*) FROM audit_events WHERE action='business.location_selected'"
            )
            assert await cur.fetchone() == (1,)
    finally:
        workspace_scope.reset(token)


async def test_late_branch_after_restart(database_url: str, monkeypatch: pytest.MonkeyPatch):
    owner, _ = await editors(database_url)
    token = workspace_scope.set(WorkspaceScope(editor_id=owner))
    ledger = Ledger(database_url)
    model = ObservedClient(
        FakeLLM([schedule("Friday 7am-9pm", 0), {"facts": []}]), ledger, Settings.model_construct()
    )

    async def request(self: DemoConnectorTransport, req: httpx.Request):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        body = (
            '<p>Friday 7am-9pm</p><a href="/about">About</a>'
            if req.url.path == "/"
            else ("<p>479 Broadview Avenue</p><p>343 King Street East</p>")
        )
        return httpx.Response(200, headers={"content-type": "text/html"}, text=body)

    monkeypatch.setattr(DemoConnectorTransport, "handle_async_request", request)
    try:
        async with api(database_url) as client, ledger.run():
            base = "/businesses/" + (await client.post("/businesses", json=BUSINESS)).json()["id"]
            await client.post(base + "/reads", json={"mode": "deterministic"})
            async with await AsyncConnection.connect(database_url, autocommit=True) as conn:
                job = await claim(conn)
                assert job
                async with Reader(job.website) as reader:
                    graph = Collection(conn, job, model, reader)
                    await graph.evaluate(await graph.read(await graph.route({"phase": "route"})))
                    assert len(job.state.locations.provisional) == 1
            assert await run_next(database_url, model)
            sheet = (await client.get(base + "/facts")).json()
            assert not sheet["facts"] and len(sheet["location_choices"]) == 2
            assert (await client.get(base + "/reads")).json()["location_counts"] == {"uncertain": 3}
    finally:
        workspace_scope.reset(token)
