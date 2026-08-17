# WA Fishing Regs Tool

Code-based build for the "Next step" in [`IMPACT Living Document — Fishing Regs Tool.md`](../IMPACT%20Living%20Document%20—%20Fishing%20Regs%20Tool.md). Given a water body, species, and date, it returns freshwater sport-fishing rules grounded in the official WDFW pamphlet (`26WAFW_LR.pdf`, effective July 1 2026 – June 30 2027) — or fails closed with an explicit "couldn't confirm" message rather than guessing.

## Files

| File | Role |
|---|---|
| `parse_pdf.py` | One-time extraction: PDF → `data/water_bodies.json`. Preserves verbatim text per water body/species row — nothing paraphrased. |
| `regs_lookup.py` | Core engine: water-body/species slot-matching, date-range resolution. No network calls, no LLM — the only data source is the parsed pamphlet. |
| `fishregs.py` | CLI. Assembles retrieval-grounded answers or one of the documented failure responses. |
| `ui/fishregs.html` | Self-contained web UI. Same matching/date logic ported to JavaScript, same dataset embedded inline — no server, no build step. |
| `eval/eval_set.json`, `eval/run_eval.py` | Hand-checked Q/A pairs + scorer, per A3. |

## Usage

**CLI:**

```bash
python3 parse_pdf.py                 # regenerate data/water_bodies.json from the PDF
python3 fishregs.py --water "Big Soos Creek" --species trout
python3 fishregs.py --water "Cady Lake" --date 2026-11-15
python3 fishregs.py --water "Lake Sammamish" --json
python3 eval/run_eval.py
```

**Web UI:** open `ui/fishregs.html` in any browser.

| | |
|---|---|
| ![Query form: water body, species, date](ui/screenshots/homepage.png) | ![Grounded result for Snohomish River with per-species date-match badges](ui/screenshots/result-snohomish-river.png) |

The right-hand example is a real run: querying Snohomish River with no species filter returns every listed row verbatim, each tagged `MATCHES YOUR DATE` or `DOESN'T COVER YOUR DATE` against the query date, plus the page citation (`26WAFW_LR.pdf · p. 43`) at the bottom. The JS port intentionally mirrors `regs_lookup.py`/`fishregs.py` line-for-line where possible (see the `matchWaterBody`/`matchSpecies`/`resolveAnchor` functions in `ui/fishregs.html`) so the two implementations can be eyeballed against each other rather than trusted blindly.

## How this maps to the IMPACT doc's Section 4 (A2)

| Failure mode (A1) | Where it's handled |
|---|---|
| 1. Wrong rules stated confidently | Every "ok" answer is verbatim pamphlet text with a page citation (`fishregs.py: build_answer`, the `text` field is assembled only from `row["text"]`/`preamble_text`, never generated) |
| 2. Irrelevant answer | Structured slot-matching: water body must resolve to exactly one entry (`RegsDB.match_water_body`) and, if given, species must resolve to a recognized label (`match_species`) before anything is shown. Ambiguous matches list candidates instead of picking one (`status: ambiguous_water_match`) |
| 3. Fabricates on null search | No match → `status: no_water_match`, an explicit "couldn't confirm against official source" message + link, never a best guess |
| 4. Cross-state contamination | Structurally impossible: the only data source is `data/water_bodies.json`, itself parsed from a single WDFW PDF. No web search, no general-knowledge fallback exists in the code path |
| 5. Fabricates on incomplete input | If a species is real but not listed for the matched water body, `status: species_not_listed` explains that Statewide Rules apply instead of inventing a limit |

Source-locking (A2 row 4) and the boundary-water cut (C4) are enforced together: `BOUNDARY_WATER_NAMES` flags Columbia/Snake mainstem answers with an explicit "may also require Oregon's rules — out of scope" warning rather than silently presenting WA-only rules as complete.

## Scope (Section 5 cuts, C4)

Matches the documented v1 cut list exactly:
- **Parsed**: freshwater special rules only — rivers/streams (Puget Sound & Coastal, Columbia Basin) and lakes (Westside, Eastside), pamphlet pages 26–100.
- **Not parsed**: saltwater, shellfish/crabbing, seaweed (different regulatory system — marine area codes, biotoxin closures). `SALTWATER_KEYWORDS` catches these queries and redirects to WDFW directly (`status: out_of_scope`) instead of attempting a freshwater-only answer.
- **Flagged, not resolved**: Columbia/Snake mainstem joint WA/OR regulations. The mainstem Columbia River entry itself (an ~11-page, non-standard "legal preamble as header" block mixing marine-influenced species like rockfish and sixgill shark near the river mouth) is excised entirely during parsing rather than mis-attributed to a neighboring entry — see `IRREGULAR_HEADER_PREFIXES` in `parse_pdf.py`. Snake River mainstem rows are in scope but carry the boundary-water warning.

## Known limitations (be aware before trusting this beyond a prototype)

- **The PDF's own text layer has at least one glyph-substitution bug**: Big Soos Creek's Trout row reads "Statewide min. **sailize/dy** limit." in the source PDF itself (confirmed by inspecting the raw extracted text before any processing — not introduced by this tool). The tool intentionally does not "fix" text like this, since silently correcting the source is exactly the kind of invisible failure the IMPACT doc's A4 warns about — a real deployment should cross-check against WDFW's structured data feed rather than a PDF text layer, or add OCR cross-validation.
- **Water-body name matching is heuristic** (token-subset + fuzzy match), consistent with the doc's own C3 "30% experimental" framing — it is not a nickname/gazetteer lookup. "The lake by my cabin" will correctly fail closed rather than guess.
- **Date-range parsing** covers the pamphlet's actual date vocabulary (month/day, "Sat. before Memorial Day", "4th Sat. in April", "Last Day of Feb.", year-round, closed) but marks anything it can't confidently parse as unresolved rather than asserting an answer — see `expect_date_applies: None` semantics in `regs_lookup.text_applies_to_date`.
- **Map/diagram text can leak into an entry's preamble** on pages with inset dam/river maps (seen once, on the Snake River entry) — it's still verbatim PDF text, just visually noisy; the species/rule rows themselves are unaffected.
- Eval set is 24 hand-checked cases, a demonstration-scale subset of the ~50 A3 calls for — all verified directly against `26WAFW_LR.pdf` pages (WDFW's own official publication).

## Not done

Per the doc's stated boundary: this is the code-based build only. No system-wide kill switch/circuit breaker was added (A4's accepted residual risk), and Module 5 (Tracking) has not been started.
