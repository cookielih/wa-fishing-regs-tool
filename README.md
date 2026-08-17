# WA Fishing Regs Tool

A grounded lookup tool for Washington State freshwater sport-fishing rules — given a water body, species, and date, it returns the rule verbatim from the official WDFW pamphlet with a page citation, or fails closed with an explicit "couldn't confirm" message rather than guessing.

Built as the code deliverable for an IMPACT-framework product design exercise (see [`IMPACT Living Document — Fishing Regs Tool.md`](IMPACT%20Living%20Document%20—%20Fishing%20Regs%20Tool.md)), which works through the failure modes, accuracy/cost tradeoffs, and scope cuts behind the design below.

## Quick start

**CLI:**

```bash
cd tool
python3 fishregs.py --water "Big Soos Creek" --species trout
python3 fishregs.py --water "Cady Lake" --date 2026-11-15
python3 eval/run_eval.py
```

**Web UI:** open [`tool/ui/fishregs.html`](tool/ui/fishregs.html) directly in a browser — it's a single self-contained file, no server or build step needed. Same dataset, same matching and date-range logic, ported to JavaScript.

| | |
|---|---|
| ![Water body, species, and date query form](tool/ui/screenshots/homepage.png) | ![A grounded result for Snohomish River, showing each species row with a verbatim rule and a MATCHES/DOESN'T COVER date badge](tool/ui/screenshots/result-snohomish-river.png) |

## Repo layout

| Path | What it is |
|---|---|
| [`IMPACT Living Document — Fishing Regs Tool.md`](IMPACT%20Living%20Document%20—%20Fishing%20Regs%20Tool.md) | The product design doc: failure modes, accuracy plan, cost tradeoffs, and scope cuts that this tool implements |
| [`26WAFW_LR.pdf`](26WAFW_LR.pdf) | Source of truth: WDFW's official Sport Fishing Rules pamphlet, effective July 1 2026 – June 30 2027 |
| [`tool/`](tool/) | The tool itself — parser, lookup engine, CLI, web UI, and eval harness. See [`tool/README.md`](tool/README.md) for details on how each piece maps back to the design doc's failure-mode responses and scope cuts |

## Why "grounded"

The tool never generates or paraphrases a regulation. Every answer it shows is a direct quote pulled from the parsed pamphlet text, attached to a page number — and if the water body or species can't be confidently matched, it says so instead of producing a plausible-looking guess. That trade (slower, occasionally "I don't know" — instead of fast and sometimes confidently wrong) is the central design decision documented in the IMPACT doc, since a wrong answer here is the kind of thing that gets someone a fine.
