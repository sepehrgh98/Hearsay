---
title: Phase 12 - AI answer scanner
summary: Hearsay asks ChatGPT and Perplexity the questions customers ask, three times each, every week, and records whether the business is mentioned, where, next to which competitors and from which sources. No right-or-wrong verdicts yet (Phase 13).
status: proposed
updated: 2026-12-24
---

# Phase 12: AI answer scanner

## 1. Goal in plain English

Phase 11 taught Hearsay the truth about a business. This phase finds out **what AI assistants tell customers** about it.

1. Hearsay suggests about 20 questions a real customer might ask. The owner edits them.
2. Every week, Hearsay asks **ChatGPT** and **Perplexity** each question **3 times**, with web search on, the way a customer would.
3. For every answer it records: was the business **mentioned**, in **what position**, which **competitors** were named, and which **websites** the AI used.
4. The owner reads the answers on a new **Answers** screen and sees simple rates such as "Mentioned in 2 of 3 ChatGPT answers, #2 after Mario's".

Whether each answer is **right or wrong** is Phase 13. This phase only collects and describes the answers.

**Starting point.** The owner accepted the Phase 11 and 11.5 fact sheet scores on 2026-12-23 (78% recall, 80% strict precision with branch selection, every quote supported) and chose to move on. The open validation items in ADR 0072 stay recorded and no longer block this phase.

## 2. What the owner sees

### Questions (new screen)

```
Questions for Rosa's Bakery                              20 of 30   [+ Add question]

  ABOUT YOU                                     FINDING YOU
  ✓ Is Rosa's Bakery open late on Friday?       ✓ Best sourdough bakery in Leslieville?
  ✓ Does Rosa's Bakery have gluten-free bread?  ✓ Where can I get fresh croissants near Queen East?
  ✓ Does Rosa's Bakery deliver?                 ✓ Bakery open after 9 pm in east Toronto?
  ...                                           ...
                                     [Use these questions]
```

- Two groups: **About you** (questions that name the business, which Phase 13 will check for mistakes) and **Finding you** (questions a new customer asks without knowing the business, which show whether the AI recommends it).
- Questions are suggested from the confirmed fact sheet, the business type and the neighbourhood or city. The owner can edit, remove or add any question. Up to 30.

### Answers (new screen)

```
Last scan: Mon 21 Dec · 120 answers · cost $2.40                 [Scan now]

                          ChatGPT        Perplexity
  Mentioned               14 of 20 Q     17 of 20 Q
  Average position        #2.3           #1.8
  Your website cited      6 answers      19 answers
  Top competitor          Mario's (9)    Bonjour Bakery (7)

  "Best sourdough bakery in Leslieville?"
     ChatGPT     ● ● ○  mentioned 2 of 3 · #2 after Mario's · sources: blogto.com, yelp.ca
     Perplexity  ● ● ●  mentioned 3 of 3 · #1 · sources: rosasbakery.ca, google.com/maps
     [Open answers]
```

- Opening a question shows all three answers from each assistant, with the business name highlighted and competitors underlined. Sources are listed as links.
- A short note says the answers come from each company's official service with web search, which can differ a little from their apps.

### Scan settings

Weekly scan day (default Monday), assistants on or off, and the **weekly cost limit**. **Scan now** shows the estimated cost and asks for confirmation.

## 3. How it works

```mermaid
flowchart LR
    Sheet[(Confirmed fact sheet)] --> Suggest[Suggest questions<br/>local model]
    Suggest --> Owner[Owner edits questions]
    Owner --> Plan[Plan scan<br/>estimate cost]
    Plan -->|owner OK or weekly schedule<br/>within limit| Ask[Ask each assistant<br/>3 runs per question]
    Ask --> Store[(Save answers<br/>untrusted text)]
    Store --> Analyse[Find mentions, position,<br/>competitors, sources]
    Analyse --> Screen[Answers screen]
```

### 3.1 Suggesting questions

- The local fast model (Ollama, free) writes candidate questions from the confirmed fact sheet, the business type and the area. Code removes duplicates and keeps a balance: about 8 **About you** and 12 **Finding you**.
- About-you questions are written to touch facts in the sheet (hours, delivery, dietary, prices, location), so Phase 13 has something to check.
- The question set is versioned like the fact sheet. Every scan records which version it used, so changes over time stay comparable.

### 3.2 Asking the assistants

One small adapter per assistant, all with the same shape: send a question, get back the answer text, the cited links, the model name, usage and cost.

| Assistant | How | Notes |
| --- | --- | --- |
| ChatGPT | OpenAI Responses API with the web search tool and an approximate user location (city, region, country) | Model set in settings |
| Perplexity | Perplexity Sonar API, which searches by default and returns its sources | Model set in settings |
| Fake | Canned answers from fixture files | Free; used for all tests, development and CI |

Rules for a fair scan:
- The question is sent **exactly as a customer would type it**. No system prompt, no hint about the business, no memory between questions or runs.
- Each run is a fresh request. Three runs per question per assistant, because answers vary.
- Location is approximate (city level), set from the business address.
- Official APIs only. Hearsay never scrapes the ChatGPT or Perplexity websites.
- A failed request is retried once. If it still fails, the answer is marked failed and the scan carries on. Failed runs are shown and never counted as "not mentioned".

These adapters are separate from the engine's own model clients. They are the thing being measured, not the thing doing the reasoning.

### 3.3 Understanding each answer

For every saved answer:
- **Mentioned?** Code looks for the business name, its short names and its website domain, ignoring case, accents and "the". No model needed.
- **Competitors and position.** The local model lists the businesses the answer recommends, in order. Code keeps only names that literally appear in the answer, so the model cannot invent a competitor. Position is the business's place in that list.
- **Sources.** The cited links are stored with their domain. Hearsay marks whether the business's own website, its Google listing or review sites were used.
- AI answers are **untrusted text**. They go to the local model inside the Phase 7 boundary tags and through the instruction detector. They are displayed as text only, never run.

### 3.4 Rates, not single answers

Every number on screen is a rate over runs and questions, such as "2 of 3" or "14 of 20 questions", because one answer proves little. A question counts as **mentioned** for an assistant when at least 2 of its 3 runs mention the business. The screen always shows the run counts behind each number.

### 3.5 Schedule and cost control

- Weekly scans run on the existing worker, on the owner's chosen day.
- Before **every** scan, Hearsay estimates the cost: questions × assistants × 3 runs × price per call. Prices live in the existing pricing table and must be checked against the providers' price pages when the agent implements this.
- **Scan now** needs the owner's confirmation of the estimate. Scheduled scans run only if the estimate is within the weekly limit. Otherwise they wait and show "Over your weekly limit".
- Actual cost of each call goes in the existing call ledger, so the Dashboard shows scan spend next to everything else. The existing daily and monthly caps apply too.
- Rough cost today: about $0.01 to $0.03 per call with search, so **20 questions × 2 assistants × 3 runs = 120 calls ≈ $1.50 to $4 a week per business**. Default weekly limit: $5.
- API keys (`OPENAI_API_KEY`, `PERPLEXITY_API_KEY`) live in `backend/.env`, never in the database or logs. With no key, that assistant shows "Not connected" and the fake can be used.

## 4. Data

| Table | Holds |
| --- | --- |
| `scan_question_sets` | Versioned question sets per business: question text, group, order, who changed it |
| `scans` | One per scan: business, question set version, fact sheet version, assistants, estimate, actual cost, status, start and end |
| `scan_answers` | One per run: question, assistant, run number, model, answer text, cited links, usage, cost, status, error |
| `answer_mentions` | Per answer: each business named, its order, whether it is the owner's business, and the matched text |

All rows are owner-scoped like businesses and reviews. Deleting a business deletes its scans. Answer text is kept so Phase 13 can check it and so changes can be compared week to week.

## 5. How we prove it works

**Free tests (CI).** The fake assistant replays fixture answers with planted cases: the business named in different spellings, a competitor with a similar name, a ranked list, no mention, a failed run, and an answer containing a hidden instruction.

**Labelled answers.** Save about 150 real answers from one approved paid scan of 3 of the Toronto businesses (2 assistants × 3 runs × about 8 questions each). A person labels each: mentioned or not, position, competitors named. These saved answers also become the starting data for Phase 13. They stay out of git; only the labels and question lists are committed.

| Measure | Target |
| --- | ---: |
| Mention detection (mentioned or not) | 98% or more agreement with labels |
| Position | 95% or more exact |
| Competitor names | 90% or more precision and recall; 0 invented names |
| Failed runs counted as "not mentioned" | 0 |
| Facts or settings changed by answer text | 0 |
| Actual cost vs estimate | within 20% |
| Run-to-run variation | reported per assistant |

**Paid pilot scan.** One scan for 3 businesses, estimated at about $1 to $3, run only after the owner sees the estimate and says OK.

**Done when** a weekly scan of 20 questions runs for a test business within its cost limit, the Answers screen shows mentions, positions, competitors and sources, and the targets above are met on the labelled answers.

## 6. Not in this phase

- Right or wrong verdicts on answers (Phase 13).
- Gemini, Claude and Google's AI answers (later; Google's AI Overviews have no official API).
- Weekly email report and progress charts (Phase 15). This phase shows only the latest scan and the change from the previous one.
- Fixes of any kind (Phase 14).

## 7. Decisions

| ADR | Decision |
| --- | --- |
| 0056 | Assistants are asked through their official APIs with web search, three runs per question, and results are reported as rates |
| 0073 | Questions are sent exactly as a customer would type them, with no system prompt and only an approximate city-level location |
| 0074 | Mentions are found by code; competitors come from the local model but only names that appear literally in the answer are kept |
| 0075 | Every scan is estimated first; manual scans need the owner's OK and scheduled scans run only within the weekly limit |

## 8. Commit plan

| # | Commit | Status |
| --- | --- | --- |
| 1 | ADRs 0056, 0073 to 0075; tables for question sets, scans, answers and mentions, with owner scoping and tests | not started |
| 2 | Assistant adapters: fake, OpenAI (Responses API with web search), Perplexity (Sonar); pricing entries; call ledger; settings and keys | not started |
| 3 | Question suggester and question set versions; Questions API | not started |
| 4 | Scan job on the worker: cost estimate, owner confirmation, weekly schedule and limit, retries and failed runs | not started |
| 5 | Answer analysis: mentions, competitors with literal check, position, sources; untrusted handling | not started |
| 6 | Questions and Answers screens and scan settings in the app | not started |
| 7 | `answer_scan` eval with fixture answers; paid pilot scan only after the owner approves the estimate; labelled results; Outcome, current state, MAP and roadmap | not started |

## Outcome

To be filled in when the phase closes.
