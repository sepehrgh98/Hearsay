from uuid import uuid4

import pytest
from psycopg import AsyncConnection

from app.business.sentences import paste
from app.retrieval.corpus import Document
from app.storage.businesses import BusinessStore
from app.storage.reviews import ReviewRepository

pytestmark = pytest.mark.integration


async def test_business_ownership_and_snapshots(database_url: str):
    reviews = ReviewRepository(database_url)
    await reviews.initialize()
    await reviews.initialize()
    owner, other = uuid4(), uuid4()
    async with await AsyncConnection.connect(database_url) as conn:
        await conn.execute(
            "INSERT INTO editor_accounts (id, email) VALUES (%s, %s), (%s, %s)",
            (owner, "owner@example.invalid", other, "other@example.invalid"),
        )

    store = BusinessStore(database_url)
    fields = dict(
        name="Rosa", website="https://rosa.invalid", business_type="bakery", city="Toronto"
    )
    business = await store.create(owner, **fields)
    local = await store.create(None, **fields)
    assert await store.list(owner) == [business]
    assert await store.list(None) == [local]
    assert await store.list(other) == []
    assert await store.sheet(owner, local.id) is None
    assert not await store.delete(owner, local.id)

    source = uuid4()
    async with await AsyncConnection.connect(database_url) as conn:
        await conn.execute(
            """
            INSERT INTO business_sources (id, business_id, kind, title, sentences,
                                          read_status, fingerprint)
            VALUES (%s, %s, 'paste', 'Menu', ARRAY['Bakery', 'Loaf $8'], 'ok', 'abc')
        """,
            (source, business.id),
        )
        await conn.execute(
            """
            INSERT INTO business_facts (business_id, category, name, standard_value, display_value,
                                        status, citations, changed_by)
            VALUES (%s, 'menu', 'Loaf', '8', '$8', 'found', %s, 'reader')
        """,
            (business.id, [f"[{source}:1]"]),
        )
        await conn.execute(
            """
            INSERT INTO fact_sheet_versions (business_id, version, confirmed_by, facts)
            VALUES (%s, 2, 'Owner', '[{"name":"Loaf","value":7}]'), (%s, 1, 'Owner', '[]')
        """,
            (business.id, business.id),
        )

    for stranger in (other, None):
        assert await store.sheet(stranger, business.id) is None
        assert not await store.delete(stranger, business.id)
    sheet = await store.sheet(owner, business.id)
    assert sheet
    sources, facts, confirmed = sheet["sources"], sheet["facts"], sheet["confirmed"]
    assert isinstance(sources, list) and isinstance(facts, list) and isinstance(confirmed, dict)
    page = Document(
        doc_id=sources[0]["id"], title=sources[0]["title"], sentences=sources[0]["sentences"]
    )
    assert page.sentences[1] == "Loaf $8"
    assert facts[0]["citations"] == [f"[{page.doc_id}:1]"]
    assert facts[0]["display_value"] == "$8"
    assert confirmed["version"] == 2
    assert confirmed["facts"] == [{"name": "Loaf", "value": 7}]

    pasted = paste("Baguette $4")
    assert not await store.save_source(other, business.id, pasted)
    assert not await store.save_source(None, business.id, pasted)
    assert await store.save_source(owner, business.id, pasted)
    updated = await store.sheet(owner, business.id)
    assert updated and updated["confirmed"] == confirmed
    saved = updated["sources"]
    assert isinstance(saved, list) and saved[-1]["fingerprint"] == pasted.fingerprint

    assert await store.delete(owner, business.id)
    assert await store.sheet(owner, business.id) is None
    assert await store.list(None) == [local]
    async with await AsyncConnection.connect(database_url) as conn:
        cursor = await conn.execute("""
            SELECT (SELECT count(*) FROM business_sources),
                   (SELECT count(*) FROM business_facts),
                   (SELECT count(*) FROM fact_sheet_versions)
        """)
        assert await cursor.fetchone() == (0, 0, 0)
