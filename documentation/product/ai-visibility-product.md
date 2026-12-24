---
title: AI visibility and accuracy product - design
summary: Agreed product direction (Hearsay). EditoralFlow becomes a product that shows a business what AI assistants say about it, finds the mistakes, writes fact-checked fixes for the owner to approve, and tracks the results. General for any business; tested first on local businesses such as restaurants and bakeries.
status: agreed
updated: 2026-12-17
---

# Hearsay: AI visibility and accuracy product

Product name: **Hearsay**. Tagline: "Know what AI says about you." The repository keeps the EditoralFlow name for now and can be renamed later.

## 1. The idea in plain English

People now ask ChatGPT, Gemini, Perplexity and Google's AI answers questions like "best pizza near me open late" or "does Luna Pizzeria have gluten-free options?" before they visit or buy.

Those AI tools often:

- **don't mention** a business at all, or recommend a competitor instead;
- **get simple facts wrong**: hours, prices, what they sell, whether they deliver.

The product does four things for a business owner:

1. **Shows what AI says about them**, every week.
2. **Finds the mistakes**, by comparing AI answers with the business's own information.
3. **Writes the fixes**, using only the business's real facts, for the owner to approve.
4. **Tracks the results**: more mentions, fewer mistakes.

It is general: any business with a website. It is **tested first on local businesses** (restaurants, bakeries, cafés), because their facts are simple, change often, and AI gets them wrong a lot.

**One line:** *See what AI tells your customers about you, fix what's wrong, and get recommended more.*

## 2. What the owner gets (deliverables)

| Deliverable | Example |
| --- | --- |
| **Weekly report** | "Recommended in 4 of 20 answers (last week 2). Mario's: 13. AI made 3 mistakes about you." |
| **Mistakes list with proof** | "ChatGPT says you close at 9 pm. Your website says 11 pm on weekends." |
| **Why-not-us notes** | "AI recommended Mario's for 'late-night pizza' because Mario's site says 'open until midnight'. Yours never states your hours in text." |
| **Ready-made fixes, each with Approve** | A homepage line, a menu line, a FAQ page, structured data for search engines, or step-by-step instructions for the Google listing |
| **Fixes applied** | Approved website changes published through a connector; manual steps as a checklist |
| **Progress chart** | Mentions 2 → 9 of 20 and mistakes 3 → 0 over six weeks |

## 3. How it works

```mermaid
flowchart LR
    owner[Owner] -->|website, Google listing| collect[1. Collect business facts]
    collect --> sheet[(Fact sheet<br/>owner confirms)]
    questions[(Customer questions)] --> ask[2. Ask AI assistants<br/>every week]
    ask --> answers[(AI answers)]
    answers --> check[3. Check every fact<br/>EditoralFlow engine]
    sheet --> check
    check --> findings[Mistakes, missing facts,<br/>not mentioned]
    answers --> why[4. Why not us?<br/>compare with competitor]
    findings --> fix[5. Write fixes<br/>from the fact sheet only]
    why --> fix
    fix --> review[6. Owner approves<br/>existing review screen]
    review --> publish[7. Publish or checklist]
    publish --> ask
    check --> report[8. Report and chart]
```

### Step 1. Collect the business's facts

- The owner enters the website and, optionally, connects their **Google Business Profile** (the Google Maps listing).
- The app reads the website pages, the menu (including PDF menus) and the listing.
- It builds a **fact sheet**: a simple list of facts, each with where it came from.

| Fact | Value | Source |
| --- | --- | --- |
| Hours, Friday | 11:00 to 23:00 | Homepage footer |
| Gluten-free | Gluten-free crust on any pizza | Menu PDF, page 2 |
| Delivery | Yes, through the website | Order page |
| Price range | Pizzas $14 to $22 | Menu |

- **The owner confirms the fact sheet once**, and edits anything wrong. It becomes the source of truth, the way SciFact papers were for fact-checking. Conflicts between sources ("website says 11 pm, Google says 10 pm") are shown to the owner as a finding of their own.

### Step 2. Ask the AI assistants

- The app suggests **about 20 customer questions** from the business type and location; the owner edits them.
  - Discovery: "best pizza in Leslieville", "late-night food near Queen East"
  - Facts: "is Luna Pizzeria open Sunday?", "does Luna Pizzeria deliver?"
  - Comparison: "Luna Pizzeria or Mario's?"
- Every week it asks each question on several assistants through their official APIs with web search turned on: OpenAI, Perplexity, Gemini (with Google Search), Claude. Google AI Overviews has no official API and is left for later.
- **Answers vary from run to run**, so each question is asked **3 times** per assistant and results are reported as rates ("mentioned in 2 of 3 runs").
- **Honest limit:** API answers are close to, but not identical with, what a person sees in the consumer apps. Reports say so.

### Step 3. Check every fact (the existing engine)

This is what EditoralFlow already does, pointed at new evidence:

- **Extract claims** from each AI answer that are about the business ("closes at 9 pm", "no vegan options").
- **Match each claim to the fact sheet** with the existing retrieval (BM25 plus reranker).
- **Verify** with the existing verifier and proof critic. Labels: **Correct**, **Wrong**, **Not on file** (AI said something the business never stated).
- Every verdict shows the **exact source line** as proof.
- Also recorded: was the business **mentioned**, at what **position** in a list, and which **sources** the assistant cited.

### Step 4. Why not us?

For discovery questions where a competitor was recommended instead:

- Read the competitor pages the assistant cited.
- Compare: which facts or answers does the competitor state clearly that this business doesn't? ("states hours in text", "has a page about gluten-free", "listed on a 'best of' article")
- Output plain notes, each tied to a fix.

This targets *why a page was skipped*, which recent research found works better than generic tricks like adding statistics or quotes.

### Step 5. Write the fixes

Fix types, all written **only from the confirmed fact sheet**:

| Fix | Example | Applied by |
| --- | --- | --- |
| Website text | "Open until 11 pm on Fridays and Saturdays." | Connector (WordPress and others) or copy-paste |
| New page | "Frequently asked questions" answering the top customer questions | Connector or copy-paste |
| Structured data | `LocalBusiness` and `Menu` markup (schema.org) with hours, address, cuisine | Snippet to paste, or connector |
| Google listing | "Turn on Delivery. Set Friday hours to 23:00." | Owner, from a checklist first; through the Google Business Profile API in Phase 15 |
| Outside source | "The 2024 blog 'Best pizza in Toronto' lists your old hours. Ask them to update." | Owner, with a drafted email |

Every fix is checked by the engine before the owner sees it: each fact in it must match the fact sheet, and the house style check uses the owner's tone ("friendly, short").

### Step 6. Owner approves

The **existing review screen**: the fix with its evidence, why it matters ("wrong in 6 answers"), and **Approve**, **Change** or **Skip**. Memory learns what the owner always skips. Nothing is published without approval.

### Step 7. Publish

Approved website fixes go out through connectors. Everything else becomes a checklist item the owner ticks off. The audit log keeps a record.

### Step 8. Report and track

- A weekly report (in the app and by email).
- A chart over time: mention rate, mistakes, position, by assistant.
- The existing dashboard keeps the cost per scan.

## 4. Screens

| Screen | Shows |
| --- | --- |
| **Overview** | This week's score: mentions, mistakes, top competitor, open fixes |
| **Fact sheet** | The business's confirmed facts and their sources |
| **Questions** | The customer questions, editable |
| **Answers** | Each AI answer with claims highlighted green, red or grey (the existing article view) |
| **Fixes** | The queue to approve (the existing Inbox and review screen) |
| **Progress** | Charts over time |
| **Assistant** | Chat: "Why does ChatGPT prefer Mario's?" (the existing assistant) |
| **Settings** | Connected website, Google listing, tone, team |

## 5. What is reused and what is new

| Reused from EditoralFlow | New |
| --- | --- |
| Claim extraction, retrieval, verifier, proof critic, retry | Website and menu reader that builds the fact sheet |
| Exact citations, "not enough info" as "Not on file" | Question suggester and editor |
| Revision agent (writes fixes) | Scanner that asks AI assistants on a schedule |
| House style check (owner's tone) | Mention, position and cited-source tracking |
| Review screen, Inbox, approval, send back | "Why not us" competitor comparison |
| Memory, assistant chat | Fix types: FAQ page, structured data, listing checklist |
| Connectors (publishing), MCP server | Weekly report and progress charts |
| Workers, ledger, dashboard, audit, accounts, limits, injection defence | Business accounts (one workspace per business) |

**Prompt injection matters even more here:** AI answers and competitor pages are untrusted text. The Phase 7 boundaries and detector apply to both.

## 6. How we prove it works

| Question | How it is measured |
| --- | --- |
| Does it catch AI mistakes? | Hand-label every claim in about 200 AI answers about 10 real local businesses (correct, wrong, not on file). Score how well the engine agrees: precision and recall for "wrong". |
| Are the fixes correct? | Every fact in every fix must match the fact sheet. Target: 100%, checked by code and the proof critic, and spot-checked by hand. |
| Is the fact sheet right? | Compare the extracted facts with hand-made fact sheets for the same 10 businesses. |
| Does visibility improve? | Only measurable on a site we control: a **demo business site** we build and own, with fixes applied and mention rate tracked for 6 weeks. Reported honestly, including if nothing changes. |
| What does it cost? | The existing ledger: cost per weekly scan per business. |

The SciFact evaluation stays as a regression test for the engine. The old Phase 10 (Measure) paid SciFact measurements are dropped unless needed later.

## 7. Cost of running it

Each weekly scan is about **20 questions × 4 assistants × 3 runs = 240 AI calls** with web search, plus checking. Exact prices are confirmed from the providers before any paid run, and every paid run waits for the owner's OK, as before. Development and tests keep using local Ollama and recorded answers.

## 8. Testing with real businesses

- **Phase A (no permission needed):** scan public information about about 10 real local businesses (restaurants, bakeries, cafés). Reports only, nothing published. This gives the evaluation data.
- **Phase B (own demo site):** a demo business website we control, to test publishing and track visibility over time.
- **Phase C (pilot):** 2 or 3 friendly local businesses who agree to try it and approve fixes on their own sites.

## 9. New roadmap

Replaces the planned Phase 10 (Measure) and Phase 11 (Write-up).

| Phase | Builds | Done when |
| --- | --- | --- |
| **10 Hearsay README and product design** | New README that introduces Hearsay; this design made official; roadmap renumbered | A newcomer reading the README knows what Hearsay is, what works today and what comes next |
| **11 Business fact sheet** | Business workspaces, website and menu reader, fact sheet with sources, owner confirmation, source conflicts | A real restaurant's site becomes a correct fact sheet |
| **12 AI answer scanner** | Question suggester, assistant APIs with web search, 3 runs each, schedule, mentions, position, cited sources | 20 questions scanned weekly for a test business |
| **13 Accuracy check** | Engine pointed at the fact sheet, Correct / Wrong / Not on file, hand-labelled eval on 10 businesses | Mistake detection scored on real answers |
| **14 Fixes and approval** | Why-not-us, fix types, fact check on fixes, review screen, publishing and checklist | An approved fix is published to the demo site |
| **15 Report, Google listing and pilot** | Overview, weekly email report, charts; connect the Google Business Profile API so listing fixes can be applied after approval; pilot with real businesses | Six weeks of tracking on the demo site; an approved listing fix applied through the API |
| **16 Launch write-up** | Product page, demo video, results and architecture write-up | A newcomer understands it in 10 minutes |

Public deployment, already prepared in Phase 7, comes back with Phase 15 or 16.

## 10. Product decisions

| ADR | Decision |
| --- | --- |
| [0054](../decisions/0054-hearsay.md) | EditoralFlow becomes an AI visibility and accuracy product; the fact-check engine is kept and pointed at business facts |
| [0055](../decisions/0055-confirmed-sheet.md) | The owner-confirmed fact sheet is the source of truth for checks and fixes |
| 0056 | Assistants are queried through official APIs with web search, several runs per question, reported as rates |
| 0057 | Fixes use only fact-sheet facts and are published only after owner approval |

## 11. Owner's answers (2026-12-17)

- **Assistants first:** ChatGPT and Perplexity, then Gemini and Claude.
- **Google listing:** checklist first (Phase 14), then the Google Business Profile API (Phase 15).
- **Code base:** built on top of the existing EditoralFlow code in this repository.
- **Product name:** Hearsay (domain and trademark to be checked by the owner).
- **Agreed (2026-12-17):** the whole design. Phase 10 is the new README and this design made official, before any product code.
- **Open:** pilot businesses (Phase A uses public information only, so no permission is needed until the Phase C pilot).

## Outcome

To be filled in as phases complete.
