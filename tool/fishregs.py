#!/usr/bin/env python3
"""
fishregs.py -- WA freshwater sport fishing rules lookup, grounded in the
official WDFW pamphlet (26WAFW_LR.pdf), effective July 1 2026-June 30 2027.

Implements the IMPACT living document's Section 4/A2 product-layer
responses: source-locked retrieval (WDFW pamphlet only, no web/LLM
fallback), structured slot-matching (water body + species must both
resolve before an answer displays), and retrieval-grounded validation
(every displayed rule is verbatim source text with a page citation --
never a paraphrase, never invented).

Usage:
  python3 fishregs.py --water "Big Soos Creek" --species trout
  python3 fishregs.py --water "Cady Lake" --date 2026-11-15
  python3 fishregs.py --water "the lake by my cabin"          # will likely fail closed
  python3 fishregs.py --water "Lake Sammamish" --json
"""

import argparse
import json
import sys
from datetime import date

from regs_lookup import (
    RegsDB, match_species, text_applies_to_date, WDFW_REGS_URL,
    SALTWATER_KEYWORDS, BOUNDARY_WATER_NAMES, OVERLAY_SPECIES,
)


def build_answer(db: RegsDB, water: str, species: str = None, query_date: date = None):
    """Returns a result dict. status is one of:
      ok | no_water_match | ambiguous_water_match | species_not_listed | out_of_scope
    `grounded` is True only when every fact shown traces to retrieved PDF text.
    """
    query_date = query_date or date.today()
    combined = f"{water or ''} {species or ''}".lower()

    hit_saltwater = [kw for kw in SALTWATER_KEYWORDS if kw in combined]
    if hit_saltwater:
        return {
            "status": "out_of_scope",
            "grounded": True,
            "text": (
                f"'{', '.join(hit_saltwater)}' looks like a saltwater/shellfish/marine-area "
                "query. This tool only covers freshwater special rules (rivers, streams, lakes) "
                "-- saltwater, shellfish, and marine area regulations use a different "
                "regulatory system (marine area codes, biotoxin-driven closures) and were cut "
                f"from v1 scope. Check {WDFW_REGS_URL} directly for that."
            ),
            "citations": [],
        }

    match_type, candidates = db.match_water_body(water)

    if match_type == "none":
        return {
            "status": "no_water_match",
            "grounded": True,
            "text": (
                f"Couldn't confirm '{water}' against the official source. It was not found "
                f"in the parsed WA Sport Fishing Rules pamphlet ({db.source_pdf}, "
                f"{db.effective_dates}, freshwater special rules pages 26-100). Either it "
                "isn't specially listed (Statewide Freshwater Rules apply -- see pamphlet "
                f"pages 23-25), or it's spelled/named differently than the pamphlet. "
                f"Verify at {WDFW_REGS_URL}."
            ),
            "citations": [],
        }

    if match_type != "exact" and len(candidates) > 1:
        return {
            "status": "ambiguous_water_match",
            "grounded": True,
            "text": (
                f"'{water}' matched more than one listed water body ({match_type} match) -- "
                "not guessing which one you mean. Did you mean one of:\n  "
                + "\n  ".join(candidates)
            ),
            "citations": [],
            "candidates": candidates,
        }

    water_name = candidates[0]
    entries = db.by_name[water_name]

    species_labels, species_alias = match_species(species)
    if species and species_labels == []:
        # species text was given but matched no known vocabulary/alias at all
        known = sorted({alias for alias in match_species.__globals__["SPECIES_ALIASES"]})
        return {
            "status": "species_not_listed",
            "grounded": True,
            "text": (
                f"'{species}' isn't a species term this tool recognizes from the pamphlet's "
                f"vocabulary. Recognized terms include: {', '.join(sorted(set(known))[:20])}, ... "
                "Try one of those, or omit --species to see everything listed."
            ),
            "citations": [],
        }

    warnings = []
    if water_name in BOUNDARY_WATER_NAMES:
        warnings.append(
            f"{water_name} is a Columbia/Snake mainstem boundary water. This tool only shows "
            "WDFW's Washington-side rules from the pamphlet. Stretches with joint WA/OR "
            "regulations may also require Oregon's rules -- out of scope for this tool "
            "(documented cut, Section 5/C4)."
        )

    blocks = []
    any_species_row_shown = False
    for entry in entries:
        shown_rows = []
        for row in entry["rows"]:
            is_overlay = row["species"] in OVERLAY_SPECIES
            if species_labels is None or is_overlay or row["species"] in species_labels:
                applies = text_applies_to_date(row["text"], query_date)
                shown_rows.append((row, applies))
                if not is_overlay:
                    any_species_row_shown = True
        if shown_rows:
            blocks.append((entry, shown_rows))

    if species and species_labels and not any_species_row_shown:
        specific_species = sorted({
            r["species"] for e in entries for r in e["rows"]
            if r["species"] not in OVERLAY_SPECIES
        })
        if specific_species:
            listed_note = "Species actually listed for " + water_name + ": " + ", ".join(specific_species) + "."
        else:
            listed_note = (
                f"{water_name} only has general '{'/'.join(sorted(OVERLAY_SPECIES))}' rules "
                "in the pamphlet -- no species-specific row at all (run without --species to see them)."
            )
        return {
            "status": "species_not_listed",
            "grounded": True,
            "text": (
                f"The pamphlet's special-rules entry for {water_name} does not list a rule "
                f"specific to '{species}'. Statewide Freshwater Rules apply for that species "
                f"at this location (pamphlet pages 23-25) rather than a special exception -- "
                "not fabricating a number here. " + listed_note
            ),
            "citations": [{"page": e["start_page"], "source_pdf": db.source_pdf} for e in entries],
            "warnings": warnings,
        }

    lines = []
    lines.append(f"{water_name} ({entries[0]['county']}) -- {entries[0]['section_name']}")
    citations = []
    for entry, shown_rows in blocks:
        if entry["preamble_text"]:
            lines.append(f"  [{entry['preamble_text']}]")
        for row, applies in shown_rows:
            mark = {True: "[MATCHES your date]", False: "[does not cover your date]",
                     None: "[date range not auto-verified -- read below]"}[applies]
            lines.append(f"  {row['species']}: {row['text']}  {mark}")
        citations.append({"page": entry["start_page"], "section": entry["section_name"],
                           "source_pdf": db.source_pdf})

    lines.append("")
    lines.append(
        f"Source: {db.source_pdf}, pages "
        + ", ".join(str(c["page"]) for c in citations)
        + f" ({db.effective_dates}). Verbatim from the pamphlet -- not a paraphrase."
    )
    if warnings:
        lines.append("")
        lines.extend(f"NOTE: {w}" for w in warnings)

    return {
        "status": "ok",
        "grounded": True,
        "text": "\n".join(lines),
        "citations": citations,
        "warnings": warnings,
        "water_name": water_name,
    }


def parse_date(s: str) -> date:
    return date.fromisoformat(s)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--water", "-w", required=True, help="Water body name (river, creek, or lake)")
    ap.add_argument("--species", "-s", default=None, help="Species (e.g. trout, steelhead, bass)")
    ap.add_argument("--date", "-d", default=None, help="Query date YYYY-MM-DD (default: today)")
    ap.add_argument("--json", action="store_true", help="Emit machine-readable JSON instead of text")
    args = ap.parse_args()

    query_date = parse_date(args.date) if args.date else date.today()
    db = RegsDB()
    result = build_answer(db, args.water, args.species, query_date)

    if args.json:
        print(json.dumps(result, indent=2, default=str))
    else:
        print(result["text"])
        if result["status"] != "ok":
            sys.exit(1)


if __name__ == "__main__":
    main()
