from collections.abc import Iterable

from pydantic import BaseModel

from app.business.catalog import expected
from app.business.models import Fact


class Coverage(BaseModel):
    expected_count: int
    found_count: int
    coverage_percentage: float
    missing: list[str]


def coverage(business_type: str, facts: Iterable[Fact]) -> Coverage:
    fields = expected(business_type)
    found = set()
    for fact in facts:
        if fact.category == "menu":
            found.add("menu")
            if isinstance(fact.standard_value, dict):
                found.add("prices")
        elif fact.category != "other":
            found.add(fact.name)
    missing = [key for key in fields if key not in found]
    count = len(fields) - len(missing)
    return Coverage(
        expected_count=len(fields),
        found_count=count,
        coverage_percentage=round(100 * count / len(fields), 1),
        missing=missing,
    )
