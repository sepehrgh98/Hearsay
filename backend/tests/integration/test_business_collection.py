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
from app.observability.client import ObservedClient
from app.observability.ledger import Ledger
from app.security.workspaces import WorkspaceScope, workspace_scope
from app.storage.business_jobs import claim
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
