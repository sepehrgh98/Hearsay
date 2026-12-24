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

from app.business.models import Source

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
    if re.match(r"dinner\s*-\s*nightly from ", quote):
        quote = re.sub(r"(\d{1,2}(?::\d\d)?)\s*-\s*(\d{1,2}(?::\d\d)?pm)$", r"\1pm-\2", quote)
    quote = (
        quote.replace("nightly from ", "mon-sun ")
        .replace("weekdays:", "mon-fri ")
        .replace("weekends:", "sat-sun ")
    )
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
    if category == "basics" and key == "address":
        street, city = street_key(raw)
        found, town = street_key(quote)
        return found == street and (not city or city == town)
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


def amount_matches(raw: str, standard: Row) -> bool:
    match = re.fullmatch(r"(?:(cad|usd|eur|gbp)\s*)?([$€£])?\s*(\d+(?:\.\d{1,2})?)", text(raw))
    if not match:
        return False
    code, symbol, amount = match.groups()
    currency = code.upper() if code else {"€": "EUR", "£": "GBP"}.get(symbol)
    if symbol and currency not in {"€": {"EUR"}, "£": {"GBP"}, "$": {None, "CAD", "USD"}}[symbol]:
        return False
    return currency == standard.get("currency") and format(Decimal(amount), ".2f") == standard.get(
        "amount"
    )


def menu_proof(fact: Row, lines: list[str], start: int, paired: bool) -> bool:
    name = text(fact["name"])
    value = fact["standard_value"]
    item = text(lines[start])
    if not any(c.isalpha() for c in name) or re.search(
        r"\b(menu|download|order online|order now|view all|"
        r"pdf|add to cart|ignore|instructions)\b|[/|$€£]",
        name,
    ):
        return False
    if re.fullmatch(
        r"(?:(?:fresh|seasonal|our|daily) )?(?:breakfast|pastries|desserts?|drinks|"
        r"brunch|lunch|dinner|starters|mains|sides|specials|small|medium|large|home|contact|"
        r"hours|locations?|reservations|sandwiches|baked goods|beverages|delivery|pickup|shop):?",
        name,
    ):
        return False
    if not isinstance(value, dict):
        if not paired and name == text(str(value)) and item.startswith(name + " ("):
            description = item[len(name) + 2 :].rstrip(").")
            if len(description.split()) < 3 or re.search(
                r"[\d$€£()]|\b(?:choose|or|sizes?|options?|small|medium|large|available|add)\b",
                description,
            ):
                return False
            for prior in reversed(lines[max(0, start - 5) : start]):
                if re.fullmatch(
                    r"(food|(?:hot |iced )?(?:signature )?drinks|"
                    r"sandwiches|pastries|breakfast|lunch|dinner|menu):?",
                    text(prior),
                ):
                    return start + 1 >= len(lines) or not re.fullmatch(
                        r"[$€£]?\s*\d+(?:\.\d+)?", text(lines[start + 1])
                    )
                if "(" not in prior and not re.fullmatch(r"(?:[A-Z]\.){2,6}", prior):
                    break
            return False
        return bool(
            not paired
            and start > 0
            and name == item == text(str(value))
            and re.fullmatch(
                r"(menu|breakfast|brunch|lunch|dinner|drinks|desserts?|pastries|starters|mains|sides):?",
                text(lines[start - 1]),
            )
        )
    if paired:
        if item != name or start + 1 >= len(lines):
            return False
        if start + 2 < len(lines) and re.fullmatch(
            r"(?:(?:cad|usd|eur|gbp)\s*)?[$£€]?\s*\d+(?:\.\d+)?", text(lines[start + 2])
        ):
            return False
        raw = lines[start + 1]
    else:
        found = re.fullmatch(re.escape(name) + r"[ .:—–…-]+(.+)", item)
        if not found:
            return False
        raw = found[1]
    return amount_matches(raw, value)


def availability_matches(fact: Row, line: str) -> bool:
    """A boolean requires a direct statement about the named service or dietary option."""
    value = fact["standard_value"]
    name = text(fact["name"])
    quote = re.sub(r" (at|across) all (our )?(locations|branches)$", "", text(line).rstrip(".!"))
    if not isinstance(value, bool):
        return name == "delivery provider" and bool(
            re.search(
                r"\bdelivery (?:by|through|via) " + re.escape(text(str(value))) + r"(?!\w)", quote
            )
        )
    if value and quote in {
        "pickup only",
        "reservations recommended",
        "reservations accepted",
        "reservations welcome",
        "reservations are recommended",
        "reservations are accepted",
        "reservations are welcome",
    }:
        return quote.startswith(name + " ")
    noun = re.escape(name) + r"(?: options?)?"
    if not value:
        return bool(
            re.fullmatch(
                rf"(?:no {noun}(?: available)?|we (?:do not|don't) (?:offer|provide|accept) {noun}|"
                rf"{noun} (?:(?:is|are) )?(?:unavailable|not available))",
                quote,
            )
        )
    return bool(
        re.fullmatch(
            rf"(?:(?:we )?(?:offer|provide|accept) {noun}|(?:free )?{noun} "
            rf"(?:(?:is|are) )?(?:offered|available|included)|{re.escape(name)}(?: options|: yes))",
            quote,
        )
    )


def street_key(value: str) -> tuple[str, str]:
    """Independent normalization for benchmark targets and quoted address lines."""
    parts = text(value).replace(".", "").removeprefix("address: ").split(",")
    street = parts.pop(0)
    if parts and re.match(r"\s*(unit|suite|#)", parts[0]):
        street += " " + parts.pop(0).strip()
    aliases = {
        "avenue": "ave",
        "street": "st",
        "road": "rd",
        "boulevard": "blvd",
        "east": "e",
        "west": "w",
        "north": "n",
        "south": "s",
        "suite": "unit",
    }
    street = " ".join(aliases.get(w, w) for w in street.replace("#", "unit ").split())
    city = re.sub(r"\s+[a-z]\d[a-z] \d[a-z]\d$", "", parts[0].strip()) if parts else ""
    return street, city


def location_check(fact: Row, docs: dict[str, list[str]], target: str) -> str:
    """Check the quoted anchor against the reference independently of worker decisions."""
    if not fact.get("evidence_groups"):
        return "uncertain" if target else "ok"
    for proof in fact["evidence_groups"]:
        value_ref = proof.get("line", proof.get("item", ""))
        match = re.fullmatch(r"\[([^:]+):(\d+)\]", value_ref)
        if not match or match[1] not in docs or int(match[2]) >= len(docs[match[1]]):
            return "uncertain"
        lines = docs[match[1]]
        i = int(match[2])
        if "location" not in proof:
            if target and not (
                (
                    fact["category"] in ("services", "dietary")
                    and re.search(r"\ball (?:our )?(?:branches|locations)\b", text(lines[i]))
                )
                or (
                    fact["category"] == "about"
                    and fact["name"] == "year opened"
                    and re.search(
                        r"\b(company|business|brand) (was )?(founded|opened)", text(lines[i])
                    )
                )
            ):
                return "uncertain"
            continue
        ref = re.fullmatch(r"\[([^:]+):(\d+)\]", proof["location"])
        if not ref or ref[1] != match[1]:
            return "uncertain"
        start = int(ref[2])
        if fact["category"] == "basics" and fact["name"] == "name" and i + 1 < len(lines):
            next_street, _ = street_key(lines[i + 1])
            if re.match(
                r"^\d+[a-z]? .+ (st|ave|rd|blvd|way|trail|dr|drive|ct|court|ln|lane)\b", next_street
            ):
                if start != i + 1:
                    return "other"
                if i + 2 < len(lines) and re.match(
                    r"^\d+\w* .+ (st|ave|rd|blvd)\b", street_key(lines[i + 2])[0]
                ):
                    return "uncertain"
        forward = fact["category"] == "basics" and fact["name"] == "name" and start == i + 1
        if start >= len(lines) or not (forward or 0 <= i - start <= 16):
            return "uncertain"
        street, city = street_key(lines[start])
        if not re.fullmatch(
            r"\d+[a-z]? .+ (?:st|ave|rd|blvd|way|trail|dr|drive|court|ct|pl|"
            r"place|terrace|ter|pkwy|parkway|crescent|cres|lane|ln|square|highway)"
            r"(?: [ewns])?(?: unit [\w-]+)?",
            street,
        ):
            return "uncertain"
        if target:
            expected, town = street_key(target)
            if street != expected or (town and city and town != city):
                return "other"
        if any(
            re.search(
                r"^(footer|privacy|follow us|subscribe|©|location:|branch:|"
                r".+ (?:location|branch)$|\d+\s+.+ (?:street|ave|st|road|rd|avenue)\b)",
                text(line),
            )
            for line in lines[start + 1 : i + 1]
        ):
            return "uncertain"
    return "ok"


def proofs_supported(fact: Row, docs: dict[str, list[str]]) -> bool:
    """Audit persisted roles independently, retaining the original flat-report scoring."""
    lines = lines_for(fact, docs)
    if not lines:
        return False
    groups = fact.get("evidence_groups")
    if groups is None:
        return all(supported(fact, line) for line in lines)
    if not isinstance(groups, list) or not groups:
        return False
    refs = []
    covered: dict[tuple[str, str | None], set[int]] = {}
    slots = fact["standard_value"] if fact["category"] == "hours" else []
    for group in groups:
        if not isinstance(group, dict):
            return False
        roles = set(group) - {"location"}
        if "location" in group:
            refs.append(group["location"])
        paired = roles == {"item", "price"}
        if not paired and roles != {"line"}:
            return False
        current = [group["item"], group["price"]] if paired else [group["line"]]
        if not all(ref in fact["citations"] for ref in current):
            return False
        refs.extend(current)
        source, index = current[0][1:-1].rsplit(":", 1)
        i = int(index)
        if paired and (fact["category"] != "menu" or current[1] != f"[{source}:{i + 1}]"):
            return False
        if fact["category"] == "menu":
            if not menu_proof(fact, docs[source], i, paired):
                return False
        else:
            line = docs[source][i]
            if isinstance(slots, list) and len(slots) > 1:
                hits = covered.setdefault((source, group.get("location")), set())
                if supported(fact, line):
                    hits.update(range(len(slots)))
                else:
                    found = [
                        n
                        for n, slot in enumerate(slots)
                        if schedule_matches(fact["name"], [slot], text(line))
                    ]
                    if len(found) != 1:
                        return False
                    hits.update(found)
            elif not supported(fact, line):
                return False
            if fact["category"] in ("services", "dietary") and not availability_matches(fact, line):
                return False
    if any(len(indices) != len(slots) for indices in covered.values()):
        return False
    if fact["category"] == "menu" and isinstance(fact["standard_value"], dict):
        if not amount_matches(fact["display_value"], fact["standard_value"]):
            return False
        if not any(text(line).endswith(text(fact["display_value"])) for line in lines):
            return False
    return list(dict.fromkeys(refs)) == fact["citations"] and location_check(fact, docs, "") == "ok"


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
    report: Row, pages: Row, gold: list[Row], reviews: Row, target: str = ""
) -> tuple[Row, dict[str, Counter[str]], list[Row]]:
    docs = {}
    titles = {}
    for url in report["read"]:
        row = pages[url]["source"]
        docs[row["doc_id"]] = row["sentences"]
        if report.get("numbered_titles"):
            source = Source.model_validate(row)
            source.number_title()
            docs[source.doc_id] = source.sentences
            if source.title_index is not None:
                titles[url] = source.title_index
            elif source.title in source.sentences:
                titles[url] = source.sentences.index(source.title)
    pending = {identity(item): item for item in gold}
    if len(pending) != len(gold):
        raise ValueError("Duplicate gold fact")
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for item in gold:
        counts[item["category"]]["gold"] += 1
    review = []
    location_totals: Counter[str] = Counter()
    seen = set()
    # Production publishes nothing when a collection fails. Retain partial facts locally.
    for fact in [] if report["error"] else report["state"]["facts"]:
        key = identity(fact)
        c = counts[key[0]]
        c["predicted"] += 1
        lines = lines_for(fact, docs)
        location = location_check(fact, docs, target) if "locations" in report["state"] else "ok"
        location_totals[location] += 1
        literal = proofs_supported(fact, docs) and location == "ok"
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
        if report["error"] and trace and proofs_supported(f, docs)
    }
    for item in pending.values():
        url = item["url"]
        if item["sentences"] == ["title"] and url in titles:
            item = dict(item, sentences=[titles[url]])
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
    if "locations" in report["state"]:
        scope = report["state"]["locations"]
        published = {ref for f in report["state"]["facts"] for ref in f["citations"]}
        excluded = sum(
            1
            for entry in scope.get("provisional", [])
            if target
            and location_check(entry["fact"], docs, target) == "other"
            and not set(entry["fact"]["citations"]).issubset(published)
        )
        metrics.update(
            correctly_excluded=excluded,
            scenario=report["scenario"],
            wrong_location=location_totals["other"],
            unverified_location=location_totals["uncertain"],
            location_counts=scope["counts"],
            selection_required=bool(scope["multiple"] and not scope["target"]),
        )
    if "trace" in report:
        metrics["stages"] = stages(report)
        metrics["complete"] = report["state"].get("complete")
        metrics["skipped"] = report["state"].get("skipped", {})
        metrics["rejected_groups"] = report["state"].get("rejected_groups", {})
    return metrics, counts, review + misses


def compare(keys: list[str], output_dir: Path) -> None:
    decisions = output_dir / "reviews.json"
    reviews = json.loads(decisions.read_text()) if decisions.exists() else {}
    output: Row = {}
    scenarios = set()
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
            scenarios.add(report.get("scenario", "legacy"))
            if len(scenarios) > 1:
                raise ValueError("Do not mix assisted and automatic runs")
            metrics, counts, review = score(
                report,
                json.loads(raw),
                json.loads(gold)["facts"],
                reviews,
                json.loads(gold)["location"],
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
        if "legacy" not in scenarios:
            totals["scenario"] = next(iter(scenarios))
            for metric in (
                "wrong_location",
                "unverified_location",
                "selection_required",
                "correctly_excluded",
            ):
                totals[metric] = sum(b[metric] for b in businesses.values())
        output[mode] = dict(
            overall=totals,
            businesses=businesses,
            categories={k: measures(c) for k, c in categories.items()},
        )
        print(mode, totals)
    target = output_dir / ("comparison.json" if len(keys) > 1 else f"{keys[0]}-comparison.json")
    target.write_text(json.dumps(output, indent=2))
