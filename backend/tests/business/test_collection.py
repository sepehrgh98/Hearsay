from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest

from app.agents.collection_planner import Decision
from app.business.merge import conflicts, merge
from app.business.models import Fact
from app.storage.business_jobs import Checkpoint, Job
from app.workflows.business_collection import choose, stop_reason


def test_normalized_duplicates_conflicts_and_coexistence():
    loaf = Fact(
        category="menu",
        name="Loaf",
        display_value="$8",
        standard_value={"amount": "8.00", "currency": None},
        citations=["[a:0]"],
    )
    copy = loaf.model_copy(update=dict(citations=["[b:2]"], display_value="$8.00", name="LOAF"))
    larger = loaf.model_copy(update=dict(name="Large loaf"))
    euro = loaf.model_copy(update=dict(standard_value={"amount": "8.00", "currency": "EUR"}))
    assert merge([loaf, copy])[0].citations == ["[a:0]", "[b:2]"]
    assert loaf.citations == ["[a:0]"]
    assert not conflicts([loaf, copy, larger, euro])
    increased = loaf.model_copy(update=dict(standard_value={"amount": "9.00", "currency": None}))
    assert len(conflicts([loaf, copy, increased])) == 1


def test_planner_can_only_select_supplied_ids():
    candidates = [httpx.URL("https://rosa.invalid/contact")]
    for index in [0, -1, 2, None]:
        with pytest.raises(ValueError):
            choose(Decision(action="read_page", page_id=index), candidates, False)
    assert choose(Decision(action="read_page", page_id=1), candidates, False) == str(candidates[0])
    assert choose(Decision(action="finish"), candidates, True) is None
    with pytest.raises(ValueError):
        choose(Decision(action="investigate_conflict", page_id=1), candidates, False)


def test_limits():
    job = Job(
        id=uuid4(),
        business_id=uuid4(),
        editor_id=None,
        business_type="shop",
        website="https://rosa.invalid",
        started_at=datetime.now(UTC),
        mode="agentic",
        pages_read=0,
        model_calls=0,
        state=Checkpoint(),
    )
    assert not stop_reason(job)
    job.state.stagnant = 3
    assert stop_reason(job) == "no_progress"
    job.model_calls = 50
    assert stop_reason(job) == "call_limit"
    job.pages_read = 25
    assert stop_reason(job) == "page_limit"
