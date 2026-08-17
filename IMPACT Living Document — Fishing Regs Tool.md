# IMPACT Living Document — Fishing Regs Tool — Li Huang

**Status note:** This product entered the course at Module 4 (Accuracy and Cost). Sections 1–3 (Intent, Mental Model, Plumbing) have not been formally completed for this product — only a minimal grounding was captured below to make Module 4 meaningful. Sections 1–3 should be filled in properly before relying on this document as complete.

## Pre-Module-4 grounding (informal, not a substitute for Sections 1–3)

- **Who/task:** Someone looking for Washington State fishing regulations, given a location and time of year.
- **Worst case if wrong:** User acts on a wrong regulation and gets fined by a Washington game warden (or worse, for repeat/serious violations).
- **Cost of being wrong:** High — this is legally binding information, not a convenience feature.
- **Autonomy level:** AI acts on its own to fetch and present a final answer. (Original plan — human validation *after* the AI posts an answer — was flagged as insufficient, since harm occurs before post-hoc review catches it. Resolved in Section 4/A2 via automatic pre-display validation instead of a human gate.)

---

## Section 4: Accuracy and Safety (Module 4, Part A)

**A1. Top 5 failure modes:**

1. Wrong rules presented for the given date/location, stated confidently
2. Completely irrelevant answer given the context
3. AI fabricates a plausible answer when the search returns null
4. AI retrieves wrong-state regulations (cross-state contamination via search)
5. AI fabricates missing details when user input is incomplete

**A2. Product-layer response:**

| Failure mode | Product-layer response |
|---|---|
| 1. Wrong rules, stated confidently | Retrieval-grounded validation — answer must trace to fetched WDFW source text before being shown |
| 2. Irrelevant answer | Structured slot-matching — answer's species/water body/date tags must match input slots before display |
| 3. Fabricates on null search | Retrieval-grounded validation — no retrieved source = no confident answer, show "couldn't confirm against official source" + link |
| 4. Wrong-state contamination | Source-locked retrieval to WDFW only (boundary-water edge case — Columbia/Snake joint WA/OR regs — flagged as a Section 5 cut, not solved) |
| 5. Fabricates on incomplete input | Retrieval-grounded validation — same backbone as #1/#3 |

**A3. Eval plan:**

"I will measure regulation accuracy using a curated test set of ~50 known question/answer pairs (species, water body, date combinations), checked by hand against WDFW's official published regulations. The target is 98% correct. The minimum bar is 95%, and any answer shown without being traceable to retrieved source text counts as a failure — even if it happens to be right — because an ungrounded correct answer this time is a coin flip next time."

**A4. The uncomfortable question:**

If the retrieval-grounding guardrail fails on a Tuesday, it likely fails systemically (a broken query type, stale source cache, slot-matching edge case) — meaning it doesn't fail once, it fails repeatedly for that pattern until caught. Worst case: an unknown number of users receive a confidently wrong regulation over several days, some act on it and get cited by a warden, and there's no way to know who or how many until logs are reviewed on Friday.

**Decision:** Accepted as residual risk for v1. Per-query retrieval-grounding (A2) is considered sufficient; no system-wide kill switch or failure-rate circuit breaker built for v1.

---

## Section 5: Cost and Constraints (Module 4, Part B)

**C1. Top 3 tradeoffs:**

1. Coverage vs. accuracy. **Decision: accuracy wins.** WDFW-only sourcing means anything not cleanly in that source (boundary waters, rare/obscure water bodies) goes unanswered rather than getting a best-guess answer.
2. Latency vs. verification depth. **Decision: verification wins.** Retrieval-grounding + slot-matching adds real steps before an answer displays — slower than a direct LLM response, but justified by A4 (a fast wrong answer costs more than a slower right one).
3. Build cost vs. scope. **Decision: scope narrows.** A real WDFW-source retrieval pipeline is expensive to build well, so v1 targets a narrower slice (fewer water bodies/species) rather than a cheap wrapper over general web search that covers everything but trusts nothing.

**C2. Latency budget:**

| Surface | Budget | Why |
|---|---|---|
| Regulation query response | Target 5s / max 10s | User is deciding whether to keep or release a fish already caught — a live, time-pressured decision at the water, not desk research |

**C3. The 70/30 split:**

- **70% validated:** Scraping/parsing WDFW's published regulation pages (standard web scraping), structured input parsing (pulling species/water body/date from a user query — established entity extraction), basic query interface.
- **30% experimental:** Grounding-verification step (confirming the AI's generated answer actually traces back to retrieved source text, not just resembles it); water-body name matching (reconciling user phrasing like "the lake by my cabin" or local nicknames against WDFW's official water body names).

**C4. The cut list:**

| Cut | Why I cut it |
|---|---|
| Boundary-water regulations (Columbia/Snake joint WA/OR rules) | WDFW-only sourcing can't cleanly resolve rules that legitimately require a second state's regulations |
| Saltwater/shellfish/crabbing regulations | Different regulatory system (marine area codes, biotoxin-driven shellfish closures), different data source and update cadence — would double retrieval/validation surface area before the core mechanism is proven |
| Statewide water body coverage | Following C1's "scope narrows" decision — launch with a defined list of high-traffic, well-documented water bodies where source data is clean and testable; expand after the retrieval-grounding mechanism is proven, not before |

---

## Next step (not done in this chat)

Build the code-based tool for this module. Per the interview: the build should reflect the failure-mode responses in A2 (retrieval-grounded validation, structured slot-matching, WDFW-only source-locking). Do not proceed to Tracking (Module 5) yet.
