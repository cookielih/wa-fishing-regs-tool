"""
Core lookup engine for the WA Sport Fishing Rules tool.

This module implements the product-layer responses from the IMPACT living
document's Section 4 (A2):

  - Source-locked retrieval: the ONLY data source is data/water_bodies.json,
    itself extracted verbatim from the official WDFW pamphlet (26WAFW_LR.pdf).
    There is no web search, no general knowledge fallback, no LLM call in
    this module -- so cross-state contamination (failure mode #4) and
    fabrication (#3, #5) are structurally impossible, not just prompt-guarded.
  - Retrieval-grounded validation: every fact in an "ok" answer is a direct
    quote from the parsed pamphlet text, attached to a page citation. Nothing
    is paraphrased or generated.
  - Structured slot-matching: a water-body match, and (if given) a species
    match, are both required before an answer is assembled. If either slot
    fails to resolve, the function returns a non-"ok" status and an
    explanatory message instead of guessing (failure modes #2, #3, #5).

Out of scope per Section 5 (C4 cut list), enforced here:
  - Saltwater / shellfish / marine area regulations (different regulatory
    system; not parsed into water_bodies.json at all).
  - Columbia/Snake mainstem boundary-water joint WA/OR rules -- these ARE
    present in the pamphlet (WDFW's WA-side rules), but a caveat is attached
    since a joint regulation may also require Oregon's rules, which this
    tool cannot check.
"""

import calendar
import difflib
import json
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

DATA_PATH = Path(__file__).parent / "data" / "water_bodies.json"
WDFW_REGS_URL = "https://wdfw.wa.gov/fishing/regulations"

# ---------------------------------------------------------------------------
# Data loading / indexing
# ---------------------------------------------------------------------------


def _normalize(s: str) -> str:
    s = s.upper()
    s = re.sub(r"[^A-Z0-9 ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


class RegsDB:
    def __init__(self, path: Path = DATA_PATH):
        with open(path) as f:
            raw = json.load(f)
        self.source_pdf = raw["source_pdf"]
        self.effective_dates = raw["pamphlet_effective_dates"]
        self.entries = raw["entries"]

        self.by_name = {}
        for e in self.entries:
            self.by_name.setdefault(e["name"], []).append(e)

        self._norm_to_name = {}
        for name in self.by_name:
            self._norm_to_name.setdefault(_normalize(name), name)
        self._norm_names = list(self._norm_to_name.keys())

    def match_water_body(self, query: str, limit: int = 8):
        """Structured slot-match for the water-body slot. Returns
        (match_type, [canonical names]).  match_type is one of:
        'exact', 'token_subset', 'fuzzy', 'none'.
        Never silently picks among multiple plausible candidates --
        that is the caller's job, to avoid guessing (failure mode #2)."""
        norm_q = _normalize(query)
        if not norm_q:
            return "none", []

        if norm_q in self._norm_to_name:
            return "exact", [self._norm_to_name[norm_q]]

        q_tokens = set(norm_q.split())
        token_subset = []
        for norm_name in self._norm_names:
            name_tokens = set(norm_name.split())
            if q_tokens and q_tokens.issubset(name_tokens):
                token_subset.append(self._norm_to_name[norm_name])
        if token_subset:
            token_subset.sort(key=len)
            return "token_subset", token_subset[:limit]

        close = difflib.get_close_matches(norm_q, self._norm_names, n=limit, cutoff=0.6)
        if close:
            # get_close_matches is already sorted by score descending. If the
            # top hit is decisively closer than the runner-up, auto-resolve
            # to it rather than forcing a disambiguation prompt on every
            # near-miss typo -- but if scores are close, stay ambiguous
            # rather than guess which one the user meant.
            scores = [difflib.SequenceMatcher(None, norm_q, c).ratio() for c in close]
            if len(scores) == 1 or scores[0] - scores[1] >= 0.15:
                return "fuzzy", [self._norm_to_name[close[0]]]
            return "fuzzy", [self._norm_to_name[c] for c in close]

        return "none", []


# ---------------------------------------------------------------------------
# Species slot matching
# ---------------------------------------------------------------------------

# Canonical labels are exactly the strings parse_pdf.py extracted as table
# row species headers. Aliases map common query phrasing onto them.
SPECIES_ALIASES = {
    "trout": ["Trout", "Other trout", "Rainbow trout", "Cutthroat trout",
              "Brown trout", "Brook trout", "Lake trout", "Tiger trout", "Golden trout"],
    "rainbow trout": ["Trout", "Rainbow trout"],
    "rainbow": ["Trout", "Rainbow trout"],
    "cutthroat": ["Trout", "Cutthroat trout"],
    "cutthroat trout": ["Trout", "Cutthroat trout"],
    "brook trout": ["Trout", "Brook trout"],
    "brown trout": ["Trout", "Brown trout"],
    "lake trout": ["Trout", "Lake trout"],
    "steelhead": ["Steelhead", "Steelhead (hatchery)", "Steelhead (wild)"],
    "hatchery steelhead": ["Steelhead (hatchery)"],
    "wild steelhead": ["Steelhead (wild)"],
    "salmon": ["Salmon"],
    "chinook": ["Salmon"], "king salmon": ["Salmon"],
    "coho": ["Salmon"], "silver salmon": ["Salmon"],
    "sockeye": ["Salmon"], "chum": ["Salmon"], "pink salmon": ["Salmon"],
    "char": ["Char", "Dolly Varden", "Bull trout", "Dolly Varden/Bull Trout"],
    "bull trout": ["Bull trout", "Dolly Varden/Bull Trout"],
    "dolly varden": ["Dolly Varden", "Dolly Varden/Bull Trout"],
    "bass": ["Smallmouth bass", "Largemouth bass"],
    "smallmouth": ["Smallmouth bass"], "smallmouth bass": ["Smallmouth bass"],
    "largemouth": ["Largemouth bass"], "largemouth bass": ["Largemouth bass"],
    "walleye": ["Walleye"],
    "sturgeon": ["Sturgeon"],
    "whitefish": ["Whitefish"],
    "kokanee": ["Kokanee"],
    "crappie": ["Crappie"],
    "shad": ["Shad"],
    "bluegill": ["Bluegill"],
    "perch": ["Yellow perch", "Perch"],
    "yellow perch": ["Yellow perch"],
    "catfish": ["Channel catfish", "Catfish", "Bullhead"],
    "channel catfish": ["Channel catfish"],
    "bullhead": ["Bullhead"],
    "carp": ["Carp", "Grass carp"],
    "grass carp": ["Grass carp"],
    "burbot": ["Burbot"],
    "northern pike": ["Northern pike"], "pike": ["Northern pike"],
    "tiger muskellunge": ["Tiger muskellunge"], "muskie": ["Tiger muskellunge"],
    "warmwater": ["Warmwater fish", "Warmwater game fish"],
}

OVERLAY_SPECIES = {"All species", "All game fish"}

SALTWATER_KEYWORDS = {
    "crab", "dungeness", "shrimp", "clam", "razor clam", "oyster", "mussel",
    "geoduck", "shellfish", "seaweed", "kelp", "sea urchin", "scallop",
    "squid", "octopus", "cockle", "barnacle", "saltwater", "marine area",
    "halibut", "rockfish", "lingcod", "bottomfish",
}

BOUNDARY_WATER_NAMES = {"COLUMBIA RIVER", "SNAKE RIVER"}


def match_species(query: Optional[str]):
    """Returns (matched_labels or None, alias_used or None).
    None labels means 'no species filter -- show everything'."""
    if not query or not query.strip():
        return None, None
    q = query.strip().lower()
    if q in SPECIES_ALIASES:
        return SPECIES_ALIASES[q], q
    # try substring containment both directions
    for alias, labels in SPECIES_ALIASES.items():
        if alias in q or q in alias:
            return labels, alias
    return [], q  # recognized as an attempted species query, but unknown to us


# ---------------------------------------------------------------------------
# Date range resolution
# ---------------------------------------------------------------------------

MONTH_NUM = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "june": 6,
    "july": 7, "aug": 8, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
_MONTH_PAT = r"(?:Jan|Feb|Mar|Apr|May|June|July|Aug|Sept|Oct|Nov|Dec)\.?"
_MD_PAT = rf"{_MONTH_PAT}\s*\d{{1,2}}"
_ORDINAL_WEEK_PAT = (
    r"(?:1st|2nd|3rd|4th|First|Second|Third|Fourth)\s+(?:Sat|Sun|Mon)\.?\s+in\s+" + _MONTH_PAT
)
_REL_HOLIDAY_PAT = r"(?:Sat|Fri|Sun|Mon)\.?\s+before\s+Memorial\s+Day|Memorial\s+Day"
_LAST_DAY_PAT = rf"Last\s+Day\s+of\s+{_MONTH_PAT}"
_ANCHOR_PAT = rf"(?:{_ORDINAL_WEEK_PAT}|{_REL_HOLIDAY_PAT}|{_LAST_DAY_PAT}|{_MD_PAT})"
RANGE_RE = re.compile(rf"({_ANCHOR_PAT})\s*-\s*({_ANCHOR_PAT})")
YEAR_ROUND_RE = re.compile(r"^Year-round\b")
CLOSED_RE = re.compile(r"^(CLOSED WATERS\.?|Closed\.)")

_ORD_WORD_TO_NUM = {"1st": 1, "first": 1, "2nd": 2, "second": 2,
                     "3rd": 3, "third": 3, "4th": 4, "fourth": 4}
_WEEKDAY_NUM = {"mon": 0, "sat": 5, "sun": 6}


def _memorial_day(year: int) -> date:
    d = date(year, 5, 31)
    while d.weekday() != 0:  # Monday
        d -= timedelta(days=1)
    return d


def _nth_weekday_of_month(year: int, month: int, weekday: int, n: int) -> date:
    d = date(year, month, 1)
    offset = (weekday - d.weekday()) % 7
    d += timedelta(days=offset)
    d += timedelta(weeks=n - 1)
    return d


def _last_day_of_month(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def resolve_anchor(phrase: str, year: int) -> Optional[date]:
    phrase = phrase.strip()
    low = phrase.lower()

    m = re.match(rf"({_MONTH_PAT})\s*(\d{{1,2}})", phrase)
    if m:
        month = MONTH_NUM[m.group(1).rstrip(".").lower()]
        day = int(m.group(2))
        try:
            return date(year, month, day)
        except ValueError:
            return None

    m = re.match(rf"last\s+day\s+of\s+({_MONTH_PAT})", low, re.IGNORECASE)
    if m:
        month = MONTH_NUM[m.group(1).rstrip(".").lower()]
        return _last_day_of_month(year, month)

    if "memorial day" in low:
        mday = _memorial_day(year)
        if low.startswith("sat"):
            return mday - timedelta(days=2)
        if low.startswith("fri"):
            return mday - timedelta(days=3)
        if low.startswith("sun"):
            return mday - timedelta(days=1)
        return mday

    m = re.match(rf"(1st|2nd|3rd|4th|first|second|third|fourth)\s+(sat|sun|mon)\.?\s+in\s+({_MONTH_PAT})", low, re.IGNORECASE)
    if m:
        n = _ORD_WORD_TO_NUM[m.group(1)]
        wd = _WEEKDAY_NUM[m.group(2)]
        month = MONTH_NUM[m.group(3).rstrip(".").lower()]
        return _nth_weekday_of_month(year, month, wd, n)

    return None


@dataclass
class DatePeriod:
    raw: str
    start: Optional[date]
    end: Optional[date]
    applies: Optional[bool]  # None if unresolvable


def evaluate_periods(text: str, query_date: date) -> list:
    """Find every date-range phrase in `text` and say whether query_date
    falls inside it. Never asserts applicability it can't compute -- an
    unparseable range comes back with applies=None, and the caller must
    show the raw text rather than a confident yes/no."""
    periods = []
    for m in RANGE_RE.finditer(text):
        raw = m.group(0)
        start = resolve_anchor(m.group(1), query_date.year)
        end = resolve_anchor(m.group(2), query_date.year)
        if start is None or end is None:
            periods.append(DatePeriod(raw, None, None, None))
            continue
        if start <= end:
            applies = start <= query_date <= end
        else:
            # wraps across the New Year (e.g. Nov 1 - Mar 31)
            applies = query_date >= start or query_date <= end
        periods.append(DatePeriod(raw, start, end, applies))
    return periods


def text_applies_to_date(text: str, query_date: date) -> Optional[bool]:
    """Best-effort verdict for a whole row's text: True if ANY recognized
    period in it covers query_date, False if periods were found and NONE
    cover it, None if year-round/closed/no date info was found (i.e. dates
    aren't the deciding factor, or we simply can't tell)."""
    if CLOSED_RE.match(text):
        return False
    if YEAR_ROUND_RE.match(text):
        return True
    periods = evaluate_periods(text, query_date)
    if not periods:
        return None
    resolved = [p.applies for p in periods if p.applies is not None]
    if not resolved:
        return None
    return any(resolved)
