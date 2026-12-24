"""Write a local-only side-by-side reference review. No remote requests or scripts."""

import json
from html import escape

from .snapshot import DATA, RESULTS, SNAP


def reference_review(keys: list[str]) -> None:
    parts = [
        """<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Content-Security-Policy"
    content="default-src 'none'; style-src 'unsafe-inline'">
    <title>Toronto reference review</title><style>
    body{font:16px/1.5 system-ui;color:#1f2937;margin:auto;padding:2em;max-width:70em}
    h2{color:#1f6f4a;margin-top:2em}article{border-top:1px solid #ccd4dd;padding:1em 0;
    display:grid;grid-template-columns:2fr 3fr;gap:1em;overflow-wrap:anywhere}
    small{color:#526279}b{display:block}p{margin:0.3em 0}
    @media(max-width:650px){article{display:block}} </style>
    <h1>Toronto reference review</h1>
    <p>Draft labels for human review. Check each value against the numbered evidence.
    Flag missing context, wrong locations and incomplete schedules. Titles are outside the
    extractor’s numbered input. Dollar prices without an explicit currency have no currency code.
    </p>"""
    ]
    for key in keys:
        gold = json.loads((DATA / "gold" / f"{key}.json").read_text())
        pages = json.loads((SNAP / f"{key}.json").read_text())
        parts.append(f"<h2>{escape(key.title())} · {len(gold['facts'])} facts</h2>")
        if gold["location"]:
            parts.append(f"<p>{escape(gold['location'])}</p>")
        for row in gold["facts"]:
            page = pages[row["url"]]["source"]
            value = row["value"]
            if isinstance(value, list):
                value = ", ".join(v["open"] + " – " + v["close"] for v in value) or "Closed"
            if isinstance(value, dict):
                value = value["amount"] + " " + (value["currency"] or "")
            evidence = []
            for i in row["sentences"]:
                line = page["title"] if i == "title" else page["sentences"][i]
                evidence.append(f"<p>[{i}] {escape(line)}</p>")
            parts.append(f"""<article><div><small>{escape(row["category"])}</small>
                <b>{escape(row["name"])}</b>{escape(str(value))}</div>
                <div><small>{escape(row["url"])}</small>{"".join(evidence)}</div></article>""")
    path = RESULTS / "reference-review.html"
    path.write_text("\n".join(parts) + "</html>")
    print(path)
