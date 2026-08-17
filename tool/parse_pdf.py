"""
Extract Washington Sport Fishing Rules (26WAFW_LR.pdf) freshwater special-rules
entries into structured JSON, preserving verbatim source text for grounding.

Scope (per IMPACT doc Section 5, C4 cut list): freshwater special rules only.
Saltwater/marine/shellfish and boundary-water (Columbia/Snake joint WA/OR)
regulations are explicitly out of scope for v1 and are not parsed.

Source sections extracted (0-based PyMuPDF page indices, inclusive):
  27-48   Puget Sound and Coastal Rivers Special Rules
  49-80   Columbia Basin Rivers Special Rules
  81-92   Westside Lakes Special Rules
  93-101  Eastside Lakes Special Rules
Printed page number = pdf page index - 1 (verified against the pamphlet's
own page footers).

Every water-body entry keeps the raw, un-paraphrased text pulled straight out
of the PDF. The query tool (fishregs.py) never displays anything else as the
"rule" -- this is the mechanism behind A2's "retrieval-grounded validation."
"""

import fitz
import json
import re
import sys
from pathlib import Path

PDF_PATH = Path(__file__).parent.parent / "26WAFW_LR.pdf"
OUT_PATH = Path(__file__).parent / "data" / "water_bodies.json"

SECTIONS = [
    ("rivers_puget_coastal", "Puget Sound and Coastal Rivers Special Rules", 27, 48),
    ("rivers_columbia_basin", "Columbia Basin Rivers Special Rules", 49, 80),
    ("lakes_westside", "Westside Lakes Special Rules", 81, 92),
    ("lakes_eastside", "Eastside Lakes Special Rules", 93, 101),
]

FURNITURE_EXACT = {
    "SPECIES", "DATE", "ADDITIONAL RULES",
    "(Continued on next column)", "(Continued on next page)",
    "PUGET SOUND AND COASTAL RIVERS SPECIAL RULES",
    "COLUMBIA BASIN RIVERS SPECIAL RULES",
    "Columbia Basin Rivers Special Rules",
    "Westside Lakes – Special Rules",
    "Eastside Lakes – Special Rules",
    "Washington State Sport Fishing Rules",
}

# Known species / table-row labels, longest first so multi-word labels win
# when checking whether a line *starts* a new row. Collected empirically by
# scanning which lines precede recognizable date patterns across pages 27-101.
SPECIES_VOCAB = [
    "All species", "All game fish", "Other game fish", "Other trout",
    "Steelhead (hatchery)", "Steelhead (wild)", "Steelhead",
    "Dolly Varden/Bull Trout", "Dolly Varden", "Bull trout",
    "Cutthroat trout", "Rainbow trout", "Brown trout", "Brook trout",
    "Lake trout", "Tiger trout", "Golden trout", "Trout",
    "Smallmouth bass", "Largemouth bass", "Bass",
    "Channel catfish", "Catfish", "Bullhead",
    "Yellow perch", "Perch", "Sunfish", "Bluegill", "Crappie",
    "Tiger muskellunge", "Northern pike", "Grass carp", "Carp",
    "Walleye", "Sturgeon", "Whitefish", "Kokanee", "Shad", "Burbot",
    "Salmon", "Char", "Warmwater fish", "Warmwater game fish",
]
HEADER_RE = re.compile(r"^[A-Z0-9()'./,&\- ]+ - [A-Z0-9()'./, ]+CO\.$")

# The Columbia River mainstem entry (pages 50-61) uses a multi-sentence legal
# preamble as its "header" instead of the pamphlet's usual "NAME - COUNTY CO."
# format, and its ~11 pages mix in marine-influenced species (bottomfish,
# rockfish, sixgill shark) for the river-mouth zone. Per the IMPACT doc's
# Section 5/C4 cut list, WA/OR joint boundary-water regulations are out of
# v1 scope; rather than mis-parse this into whatever entry happened to be
# open beforehand, we explicitly excise it (skip to the next normal header).
IRREGULAR_HEADER_PREFIXES = ("COLUMBIA RIVER - where the river coincides",)
PAGE_NUM_RE = re.compile(r"^\d{1,3}$")
RUNNING_HEADER_RE = re.compile(
    r"^(Rules in effect|Washington State Sport Fishing Rules)"
)


def get_section_lines(doc, start, end):
    """Return lines in true reading order (left column top-to-bottom, then
    right column top-to-bottom) for a contiguous page range, tagged with the
    printed page number each line came from."""
    out = []
    for i in range(start, end + 1):
        page = doc[i]
        printed_page = i - 1
        blocks = page.get_text("blocks")
        midx = page.rect.width / 2
        blocks_sorted = sorted(blocks, key=lambda b: (0 if b[0] < midx else 1, b[1]))
        for b in blocks_sorted:
            for raw in b[4].split("\n"):
                # Strip stray control chars (e.g. \x08) the PDF's font
                # subsetting emits around some headers, and normalize nbsp.
                cleaned = "".join(ch for ch in raw if ch == "\n" or ord(ch) >= 32)
                line = cleaned.replace("\xa0", " ").strip()
                if not line:
                    continue
                if line in FURNITURE_EXACT:
                    continue
                if PAGE_NUM_RE.match(line):
                    continue
                if RUNNING_HEADER_RE.match(line):
                    continue
                out.append((line, printed_page))
    return out


def is_species_line(lines, idx):
    """Check whether lines[idx] (optionally + lines[idx+1]) is a species
    label. Returns (matched_label, lines_consumed) or (None, 0)."""
    line = lines[idx][0]
    # Prefer the longer 2-line match first (e.g. "Steelhead" + "(hatchery)"),
    # since the standalone word is also independently valid vocab.
    if idx + 1 < len(lines):
        nxt = lines[idx + 1][0]
        combined = f"{line} {nxt}"
        if combined in SPECIES_VOCAB:
            return combined, 2
    if line in SPECIES_VOCAB:
        return line, 1
    return None, 0


def parse_section(doc, key, section_name, start, end):
    lines = get_section_lines(doc, start, end)
    entries = []
    i = 0
    n = len(lines)
    current = None
    skipping = False

    while i < n:
        text, page = lines[i]

        if any(text.startswith(p) for p in IRREGULAR_HEADER_PREFIXES):
            if current:
                entries.append(current)
                current = None
            skipping = True
            print(f"  [excised out-of-scope block at page {page}: {text[:70]!r}...]",
                  file=sys.stderr)
            i += 1
            continue

        if skipping:
            if HEADER_RE.match(text):
                skipping = False
                # fall through to normal header handling below
            else:
                i += 1
                continue

        if HEADER_RE.match(text):
            if current:
                entries.append(current)
            name_part, county_part = text.rsplit(" - ", 1)
            current = {
                "name": name_part.strip(),
                "county": county_part.strip().rstrip("."),
                "section": key,
                "section_name": section_name,
                "start_page": page,
                "end_page": page,
                "preamble": [],
                "rows": [],  # list of {species, page, text}
            }
            i += 1
            continue

        if current is None:
            # stray line before any header in this section (title/notes) -- skip
            i += 1
            continue

        current["end_page"] = max(current["end_page"], page)
        label, consumed = is_species_line(lines, i)
        if label:
            current["rows"].append({"species": label, "page": page, "lines": []})
            i += consumed
            continue

        if current["rows"]:
            current["rows"][-1]["lines"].append(text)
        else:
            current["preamble"].append(text)
        i += 1

    if current:
        entries.append(current)

    # collapse row lines into a single verbatim text blob
    for e in entries:
        e["preamble_text"] = " ".join(e["preamble"]).strip()
        del e["preamble"]
        for r in e["rows"]:
            r["text"] = " ".join(r["lines"]).strip()
            del r["lines"]

    return entries


def main():
    doc = fitz.open(str(PDF_PATH))
    all_entries = []
    for key, section_name, start, end in SECTIONS:
        entries = parse_section(doc, key, section_name, start, end)
        print(f"{section_name}: {len(entries)} water bodies (pages {start-1}-{end-1})",
              file=sys.stderr)
        all_entries.extend(entries)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w") as f:
        json.dump({
            "source_pdf": PDF_PATH.name,
            "pamphlet_effective_dates": "2026-07-01 to 2027-06-30",
            "entry_count": len(all_entries),
            "entries": all_entries,
        }, f, indent=1)

    print(f"Wrote {len(all_entries)} entries to {OUT_PATH}", file=sys.stderr)


if __name__ == "__main__":
    main()
