"""One-to-one matching and independent evidence checks. Keep review material local."""

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from statistics import mean
from typing import Any

from .diagnostics import page_miss, proposal_key, stages
from .snapshot import DATA, SNAP

type Row = dict[str, Any]
MODES = ("deterministic", "agentic")


def text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def digits(value: str) -> str:
    number = re.sub(r"\D", "", value)
    return number[1:] if len(number) == 11 and number.startswith("1") else number


def identity(row: Row) -> tuple[str, str, str]:
    name = text(row["name"])
    value = row["value"] if "value" in row else row["standard_value"]
    if isinstance(value, str):
        value = text(value)
        if name == "phone":
            value = digits(value)
        if name == "address":
            value = re.sub(
                r"\b(street|avenue|ontario)\b",
                lambda m: {"street": "st", "avenue": "ave", "ontario": "on"}[m[0]],
                re.sub(r"[.,]", "", value),
            )
    elif isinstance(value, dict) and "amount" in value:
        value = {**value, "amount": str(Decimal(str(value["amount"])).normalize())}
    return row["category"], name, json.dumps(value, sort_keys=True, ensure_ascii=False)


def schedule_matches(key: str, value: list[Row], quote: str) -> bool:
    """Interpret times independently of the production normalizer."""
    weekdays = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    names = re.findall(r"\b(mon|tue|wed|thu|fri|sat|sun)[a-z]*\b", quote)
    if not names or key[:3] not in weekdays:
        return False
    if len(names) == 2 and not re.search(r"\band\b|&", quote):
        first, last = map(weekdays.index, names)
        names = [weekdays[(first + n) % 7] for n in range((last - first) % 7 + 1)]
    if key[:3] not in names:
        return False
    if not value:
        return "closed" in quote
    actual = []
    for clock, period in re.findall(r"(\d{1,2}(?::\d\d)?)\s*([ap]m)?", quote.replace(".", "")):
        fmt = "%I" if period else "%H"
        if ":" in clock:
            fmt += ":%M"
        try:
            actual.append(
                datetime.strptime(clock + period, fmt + ("%p" if period else "")).strftime("%H:%M")
            )
        except ValueError:
            return False
    return actual == [slot[k] for slot in value for k in ("open", "close")]


def supported(fact: Row, line: str) -> bool:
    """Check literal evidence independently. Semantic review is still required."""
    quote = text(line)
    category, key, _ = identity(fact)
    raw = text(fact["display_value"])
    value = fact["standard_value"]
    if key == "phone":
        return any(
            digits(m) == digits(str(value)) for m in re.findall(r"\+?\d[\d ().-]{5,}\d", quote)
        )
    if category == "hours":
        return schedule_matches(key, value, quote)
    if not raw or not re.search(r"(?<!\w)" + re.escape(raw) + r"(?!\w)", quote):
        return False
    if category == "menu":
        if isinstance(value, dict):
            found = re.search(
                r"(?<!\w)"
                + re.escape(key)
                + r"[ .:—–…-]+(?:cad|usd|eur|gbp)?\s*[$£€]?\s*(\d+(?:\.\d+)?)(?![\w.]|,\d)",
                quote,
            )
            return bool(found and Decimal(found[1]) == Decimal(value["amount"]))
        return key == raw == quote
    if isinstance(value, bool):
        negative = bool(
            re.search(r"\b(no|not|never|without|unavailable|don't|doesn't|cannot|can't)\b", quote)
        )
        return key in quote and value != negative
    return True


def lines_for(fact: Row, documents: dict[str, list[str]]) -> list[str]:
    lines = []
    for citation in fact["citations"]:
        m = re.fullmatch(r"\[([^:]+):(\d+)\]", citation)
        if not m or m[1] not in documents or int(m[2]) >= len(documents[m[1]]):
            return []
        lines.append(documents[m[1]][int(m[2])])
    return lines


def ratio(a: int, b: int) -> float | None:
    return round(100 * a / b, 2) if b else None


def measures(c: Counter[str]) -> Row:
    return dict(
        predicted=c["predicted"],
        gold=c["gold"],
        matched=c["matched"],
        correct=c["correct"],
        unreviewed=c["unreviewed"],
        supported=c["supported"],
        precision=ratio(c["correct"], c["predicted"]),
        recall=ratio(c["matched"], c["gold"]),
        quote_support=ratio(c["supported"], c["predicted"]),
        f1=ratio(
            2 * c["correct"] * c["matched"],
            c["correct"] * c["gold"] + c["matched"] * c["predicted"],
        )
        if c["correct"]
        else 0,
    )


def score(
    report: Row, pages: Row, gold: list[Row], reviews: Row
) -> tuple[Row, dict[str, Counter[str]], list[Row]]:
    docs = {
        page["source"]["doc_id"]: page["source"]["sentences"]
        for url, page in pages.items()
        if url in report["read"]
    }
    pending = {identity(item): item for item in gold}
    if len(pending) != len(gold):
        raise ValueError("Duplicate gold fact")
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for item in gold:
        counts[item["category"]]["gold"] += 1
    review = []
    seen = set()
    # Production publishes nothing when a collection fails. Retain partial facts locally.
    for fact in [] if report["error"] else report["state"]["facts"]:
        key = identity(fact)
        c = counts[key[0]]
        c["predicted"] += 1
        lines = lines_for(fact, docs)
        literal = bool(lines) and all(supported(fact, line) for line in lines)
        token = hashlib.sha256(
            json.dumps([report["key"], key, sorted(set(lines))]).encode()
        ).hexdigest()[:16]
        decision = reviews.get(token, {})
        valid = literal and decision.get("support", True)
        c["supported"] += int(valid)
        matched = key in pending and valid and decision.get("correct", True)
        if matched:
            del pending[key]
            c["matched"] += 1
        correct = valid and key not in seen and (matched or decision.get("correct", False))
        c["correct"] += int(correct)
        c["unreviewed"] += int(valid and not matched and not decision)
        seen.add(key)
        review.append(
            dict(
                token=token,
                fact=fact,
                lines=lines,
                literal=literal,
                matched=matched,
                correct=correct,
            )
        )
    misses = []
    trace = {p["source_id"]: p for p in report.get("trace", {}).get("pages", [])}
    partial = {
        identity(f)
        for f in report["state"]["facts"]
        if report["error"]
        and trace
        and (quotes := lines_for(f, docs))
        and all(supported(f, line) for line in quotes)
    }
    for item in pending.values():
        url = item["url"]
        if identity(item) in partial:
            reason = "publication_lost"
        elif report["error"] and "trace" not in report:
            reason = "job_failed"
        elif url not in report["discovered"]:
            reason = "not_discovered"
        elif url not in report["read"]:
            reason = "page_not_selected"
        elif item["sentences"] == ["title"]:
            reason = "title_outside_extraction"
        elif (page := trace.get(pages[url]["source"]["doc_id"])) is not None:
            rejection = page.get("rejected_keys", {}).get(proposal_key(item, item["sentences"]))
            reason = "rejected_" + rejection if rejection else page_miss(page, item["sentences"])
        else:
            reason = "unknown" if "trace" in report else "read_without_match"
        misses.append(dict(fact=item, reason=reason))
    calls = report["calls"]
    tokens = sum((row[1] or 0) + (row[2] or 0) for row in calls)
    plans = [row for row in calls if row[0] == "collection_planner"]
    total = sum(counts.values(), Counter())
    metrics = dict(
        **measures(total),
        pages=len(report["read"]),
        calls=len(calls),
        planner_calls=len(plans),
        tokens=tokens,
        planner_token_pct=ratio(sum((r[1] or 0) + (r[2] or 0) for r in plans), tokens),
        facts_per_page=round(total["correct"] / max(1, len(report["read"])), 3),
        facts_per_call=round(total["correct"] / max(1, len(calls)), 3),
        seconds=round(report["seconds"], 2),
        model_seconds=round(sum(r[3] for r in calls) / 1000, 2),
        first_fact_seconds=report["first"],
        cost_usd=sum(float(r[4]) for r in calls if r[4] is not None),
        partial_facts=len(report["state"]["facts"]) if report["error"] else 0,
        invalid_decisions=report.get("invalid_decisions", 0),
        fallback=report["state"]["fallback"],
        stop=report["error"] or report["state"]["stop"],
        misses=Counter(m["reason"] for m in misses),
        rejected=report["state"]["rejected"],
        censored_links=report["censored"],
    )
    if "trace" in report:
        metrics["stages"] = stages(report)
        metrics["complete"] = report["state"].get("complete")
        metrics["skipped"] = report["state"].get("skipped", {})
    return metrics, counts, review + misses


def compare(keys: list[str], output_dir: Path) -> None:
    decisions = output_dir / "reviews.json"
    reviews = json.loads(decisions.read_text()) if decisions.exists() else {}
    output: Row = {}
    for mode in MODES:
        categories: dict[str, Counter[str]] = defaultdict(Counter)
        businesses: Row = {}
        for key in keys:
            report = json.loads((output_dir / f"{key}-{mode}.json").read_text())
            raw = (SNAP / f"{key}.json").read_bytes()
            gold = (DATA / "gold" / f"{key}.json").read_bytes()
            if (
                report["digest"]
                != hashlib.sha256(raw + gold + report["model"].encode()).hexdigest()
            ):
                raise ValueError(f"Changed inputs for {key}")
            metrics, counts, review = score(
                report, json.loads(raw), json.loads(gold)["facts"], reviews
            )
            (output_dir / f"{key}-{mode}.review.json").write_text(json.dumps(review, indent=2))
            businesses[key] = metrics
            for category, c in counts.items():
                categories[category].update(c)
        totals = measures(sum(categories.values(), Counter()))
        for field in (
            "precision",
            "recall",
            "f1",
            "quote_support",
            "pages",
            "calls",
            "seconds",
            "tokens",
            "cost_usd",
            "first_fact_seconds",
            "model_seconds",
            "planner_token_pct",
        ):
            values = [b[field] for b in businesses.values() if b[field] is not None]
            totals["mean_" + field] = round(mean(values), 3) if values else None
        output[mode] = dict(
            overall=totals,
            businesses=businesses,
            categories={k: measures(c) for k, c in categories.items()},
        )
        print(mode, totals)
    target = output_dir / ("comparison.json" if len(keys) > 1 else f"{keys[0]}-comparison.json")
    target.write_text(json.dumps(output, indent=2))
