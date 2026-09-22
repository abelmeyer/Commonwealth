"""Regenerate the three fixture worlds for tests/capitol_site.

Run with ``python tests/capitol_site/fixtures/_generate.py``. The JSON files it
writes ARE the fixtures — this script exists so a reviewer can see how they
were built and can regenerate them after a contract change, not because the
suite runs it. ``test_fixtures_conform.py`` asserts the output obeys
capitol/CONTRACT.md whether it came from here or from a hand edit.

Written to conform EXACTLY to capitol/CONTRACT.md v1: the envelope, the status
vocabulary, "no null where a number is expected — omit the key instead", and
the per-file `data` shapes. Nothing here is real project output; the populated
world borrows real committed numbers (the AY fill-sim report, the calibration
report's Amendment 4/5 statuses, the red-team register) so the fixtures
exercise shapes the exporter will genuinely produce.
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent

SHA = "cc32648a0c86d0e4fc87c7b00b8fad469b06e629"

# datasets.json (D-154): research data, licensed to query, never recorded.
# NOTE FOR ANYONE EDITING THIS FILE: a ticker, symbol or permno here would be a
# WRDS licence breach the moment the fixtures are committed. Coverage is counts
# and date spans, exactly as the exporter emits them.
DS_ACCESS = "licensed academic — research only, never traded"
DS_SENTENCE = (
    "queried at research time, never recorded — District 2 is paper-only by design"
)
DS_HOLDOUT = {"district": "D2", "start": "2024-07-01", "end": "2026-06-30",
              "refused_at_source": True}
NAMES = [
    "meta", "arena_map", "cornucopia", "recorder", "tributes", "verdicts",
    "factors", "dsr", "calibration", "fillsim", "safeguards", "spend", "trials", "registry",
    "datasets", "alerts", "observatory",
]

# observatory.json (D-1xx): the tilt table quoted from RULES §5's own text.
# Kept here so all three worlds agree on the placeholder wording without
# retyping RULES.md a second time.
OBS_TILT_ROWS = [
    {"regime": "Risk-on / low vol", "gross": "100%", "family_tilts": "neutral"},
    {"regime": "Stress / deleveraging", "gross": "60%", "family_tilts": "carry −50%, reversal +25%"},
    {"regime": "Chop / low trend", "gross": "85%", "family_tilts": "momentum −30%"},
]
OBS_HYSTERESIS_TEXT = (
    "Regime label from the Observatory must persist ≥ 5 trading days before any tilt; "
    "structural rotations ≤ 1 per 2 weeks. ⟦Numbers finalized at Phase 7 start via "
    "amendment; placeholders:⟧"
)
OBS_PLACEHOLDER_NOTE = "Numbers finalized at Phase 7 start via amendment; placeholders:"

ZONES = [
    ("cornucopia_feeds", "CORNUCOPIA", "the recorded tape", "index.html#cockpit",
     "lights with the first clean nightly QC report"),
    ("arena", "ARENA", "where strategies are backtested", "tributes.html",
     "lights at the first registered tribute"),
    ("gauntlet", "GAUNTLET", "eight gates, one verdict", "gauntlet.html",
     "lights at the first judged tribute"),
    ("bench", "BENCH", "the benchmarks everything is measured against", "bench.html",
     "lights when the bench evidence ledger is exported"),
    ("cryochamber", "CRYOCHAMBER", "frozen strategies awaiting revival", "cryochamber.html",
     "lights at the first freeze"),
    ("graveyard", "GRAVEYARD", "one plaque per death", "killwall.html",
     "lights at the first killed tribute"),
    ("victors_village", "VICTORS' VILLAGE", "strategies trusted with money", "village.html",
     "lights at the first graduation, which requires passing all eight gates"),
    ("observatory", "OBSERVATORY", "regime readings", "observatory.html",
     "lights when the first regime reading is persisted"),
    ("ledger", "LEDGER", "what this has cost", "index.html#cockpit",
     "lights at the first ledger month with a recorded line"),
]


def envelope(name, status, note, data, generated="2026-08-11T00:20:00Z",
             as_of="2026-08-11T00:19:58Z", source="fixture"):
    prov = {
        "as_of": as_of,
        "generated_at_utc": generated,
        "git_dirty": False,
        "git_sha": SHA,
        "source": source,
        "status": status,
    }
    if status != "live":
        prov["note"] = note
    return {"schema_version": 1, "name": name, "provenance": prov, "data": data}


# --------------------------------------------------------------- empty world

def empty_world():
    files = []
    out = {}

    def add(name, note, data, rows=0):
        out[name] = envelope(name, "empty", note, data)
        files.append({"name": name, "status": "empty", "rows": rows, "note": note})

    add("datasets", "the WRDS inventory was read and records no licensed library yet. Fills "
        "when `python tools/check_wrds_access.py` has run on the machine with the account "
        "and its Present/Absent verdict is written into docs/wrds.md.",
        {"datasets": [], "access": DS_ACCESS, "sentence": DS_SENTENCE})

    out["alerts"] = envelope(
        "alerts", "empty",
        "nothing has run here yet, so the board's two lines are both about absence",
        {"state": "warn",
         "counts": {"blocking": 0, "warn": 2},
         "alerts": [
             {"id": "qc.never", "severity": "warn", "title": "No audit has ever run",
              "means": "Nothing has checked the recorded data for gaps. The 72-hour "
                       "acceptance is evidenced by these audits, not by the recorder "
                       "being switched on.",
              "do": "Install the QC timer: runbook § \"Install the standing units on the "
                    "droplet\".",
              "where": "the droplet"},
             {"id": "recorder.stopped", "severity": "warn",
              "title": "The store holds no feed at all",
              "means": "The recorder has never written here. Nothing is lost yet, and "
                       "nothing is being captured either.",
              "do": "Start the recorder: runbook § \"Restart the recorder\".",
              "where": "the droplet"}],
         "clear_sentence": ""})
    files.append({"name": "alerts", "status": "empty", "rows": 2,
                  "note": "nothing has run here yet, so the board's two lines are both "
                          "about absence"})

    add("arena_map", "no records anywhere yet — the season has not started", {
        "center": {"label": "Cornucopia", "sublabel": "the recorded tape",
                   "motes": 0, "state": "awaiting"},
        "zones": [
            {"id": zid, "label": label, "sublabel": sub, "href": href,
             "state": "awaiting", "milestone": milestone, "dots": []}
            for zid, label, sub, href, milestone in ZONES
        ],
    })
    add("cornucopia", "no nightly QC report has been written yet — the first one lands after "
        "a full night of recording",
        {"latest_report": {}, "recent_reports": [], "feeds": []})
    add("recorder", "the store opened and holds no feed at all — the recorder has never "
        "written here. Fills at the recorder's first row.",
        {"feeds": []})
    add("tributes", "no tribute has been registered yet — intake opens when the 72h "
        "acceptance clock completes", {"tributes": []})
    add("verdicts", "no verdict yet — the first gauntlet run happens after the 72h acceptance",
        {"verdicts": []})
    add("factors", "no tribute has been judged yet — factor attribution runs after a "
        "verdict, so there is nothing to attribute", {"factors": []})
    add("dsr", "no DSR standing re-check has ever run — fills after the first nightly "
        "pass (RULES §2, D-137 C22)", {"rows": []})
    add("calibration", "no cost parameter has been measured yet", {"symbols": []})
    add("fillsim", "the fill-simulator validation study has not been run yet",
        {"root_cause": "", "report_path": "", "symbols": []})
    add("safeguards", "no suite result and no red-team finding has been recorded yet",
        {"findings": [], "suites": []})
    add("spend", "no ledger month has any recorded line yet",
        {"gate_tripped": False, "malformed_lines": [], "months": [], "streak_months": 0})
    add("trials", "the trial counter is reachable and has counted nothing yet",
        {"by_scope": [], "counter_of_record": "MLflow", "global_n": 0})
    add("registry", "RULES.md was read and carries no hypothesis slate, amendment or "
        "holdout table yet",
        {"hypotheses": [], "amendments": [], "holdout": []})

    add("observatory", "RULES.md was read and carries no §5 tilt table yet, and neither the "
        "regime journal nor a counterfactual journal holds anything",
        {"tilt_table": {"rows": []}, "regime": {}, "hysteresis": {}, "counterfactual": {"series": []}})

    out["meta"] = envelope("meta", "empty",
                           "every source was read successfully and every one is empty",
                           {"clock": {"accepted": False}, "files": files})
    return out


# --------------------------------------------------- all-unavailable world

def unavailable_world():
    reasons = {
        "arena_map": "no snapshot could be assembled: every upstream source failed to read",
        "cornucopia": "data/qc/2026-08-10.md could not be parsed (unexpected front-matter)",
        "recorder": "no data/arctic/ store on this machine — the recorder writes on the "
                    "droplet, and this snapshot is only truthful where the store is",
        "tributes": "tributes/ is not readable from this machine",
        "verdicts": "no Supabase credentials configured",
        "factors": "no Supabase credentials configured",
        "dsr": "the dsr_recheck artifact could not be read on this machine",
        "calibration": "fixtures/real/ is absent, so build_calibration_report() cannot run",
        "fillsim": "tests/fillsim_validation/REPORT.md could not be read",
        "safeguards": "docs/redteam-report.md could not be read",
        "spend": "ledger/ is not readable from this machine",
        "trials": "no Supabase mirror and no credentials configured",
        "registry": "RULES.md could not be read from this machine",
        "datasets": "docs/wrds.md could not be read from this machine, so which research "
                    "datasets are licensed is unknown here — NOT 'District 2 has no "
                    "research data'",
        "observatory": "RULES.md could not be read from this machine, so its §5 tilt "
                       "table cannot be quoted",
    }
    files = []
    out = {}
    out["alerts"] = envelope(
        "alerts", "unavailable",
        "the snapshots this board is derived from could not be read on this machine, so it "
        "cannot say whether anything needs you — which is NOT the same as all clear",
        {"state": "warn",
         "counts": {"blocking": 0, "warn": 2},
         "alerts": [
             {"id": "qc.unreadable", "severity": "warn",
              "title": "Could not read the nightly audit",
              "means": "The audit's reports are not on this machine, so nothing here has "
                       "checked the recorded data for gaps. Not a verdict — an absence "
                       "of one.",
              "do": "Run the export where data/qc/ lives, or install the QC timer.",
              "where": "the droplet"},
             {"id": "recorder.unreadable", "severity": "warn",
              "title": "Could not read the recorder",
              "means": "This machine cannot see the store, so it cannot say whether "
                       "anything is being recorded. It does NOT mean the recorder has "
                       "stopped.",
              "do": "Run the export on the recorder node, or point it at the droplet "
                    "with --recorder-url.",
              "where": "the recorder node"}],
         "clear_sentence": ""})
    files.append({"name": "alerts", "status": "unavailable", "rows": 0,
                  "note": "the snapshots this board is derived from could not be read on "
                          "this machine, so it cannot say whether anything needs you — "
                          "which is NOT the same as all clear"})

    for name, why in reasons.items():
        empty_data = {
            "arena_map": {"center": {}, "zones": []},
            "cornucopia": {"latest_report": {}, "recent_reports": [], "feeds": []},
            "recorder": {"feeds": []},
            "tributes": {"tributes": []},
            "verdicts": {"verdicts": []},
            "factors": {"factors": []},
            "dsr": {"rows": []},
            "calibration": {"symbols": []},
            "fillsim": {"symbols": []},
            "safeguards": {"findings": [], "suites": []},
            "spend": {"malformed_lines": [], "months": []},
            "trials": {"by_scope": [], "counter_of_record": "MLflow"},
            "registry": {"hypotheses": [], "amendments": [], "holdout": []},
            "datasets": {"datasets": [], "access": DS_ACCESS, "sentence": DS_SENTENCE},
            "observatory": {"tilt_table": {"rows": []}, "regime": {}, "hysteresis": {},
                            "counterfactual": {"series": []}},
        }[name]
        out[name] = envelope(name, "unavailable", why, empty_data)
        files.append({"name": name, "status": "unavailable", "rows": 0, "note": why})
    out["meta"] = envelope("meta", "unavailable",
                           "the exporter ran but could not read a single source",
                           {"clock": {"accepted": False}, "files": files})
    return out


# ----------------------------------------------------------- populated world

def populated_world():
    out = {}
    files = []

    def add(name, status, note, data, rows):
        out[name] = envelope(name, status, note, data)
        entry = {"name": name, "status": status, "rows": rows}
        if status != "live":
            entry["note"] = note
        files.append(entry)

    # --- arena map: some organs lit, most still awaiting -------------------
    def dots(spec):
        return [dict(d) for d in spec]

    zone_dots = {
        "cornucopia_feeds": dots([
            {"kind": "filled", "label": "kraken BTC-USD trades 2026-08-09"},
            {"kind": "filled", "label": "kraken ETH-USD trades 2026-08-09"},
            {"kind": "accent", "label": "kraken SOL-USD trades 2026-08-10"},
            {"kind": "hollow", "label": "kalshi weather 2026-08-10",
             "milestone": "lights when the Kalshi poller records a full day"},
        ]),
        "arena": dots([
            {"kind": "filled", "label": "TG-001 basis-carry", "href": "tributes.html"},
            {"kind": "hollow", "label": "slot 2",
             "milestone": "lights at the second registered tribute"},
        ]),
        "gauntlet": dots([
            {"kind": "hollow", "label": "gate 1 · llm_audit",
             "milestone": "lights when TG-001 reaches the first gate"},
            {"kind": "hollow", "label": "gate 2 · purged_cv",
             "milestone": "lights when TG-001 reaches the second gate"},
        ]),
        "graveyard": [],
        "victors_village": [],
        "observatory": [],
        "cryochamber": [],
        "bench": [],
        "ledger": dots([
            {"kind": "filled", "label": "2026-07"},
            {"kind": "accent", "label": "2026-08"},
        ]),
    }
    lit = {"cornucopia_feeds", "arena", "ledger"}
    add("arena_map", "live", "", {
        "center": {"label": "Cornucopia", "sublabel": "the recorded tape",
                   "motes": 37, "state": "live"},
        "zones": [
            {"id": zid, "label": label, "sublabel": sub, "href": href,
             "state": "live" if zid in lit else "awaiting",
             "milestone": milestone, "dots": zone_dots[zid]}
            for zid, label, sub, href, milestone in ZONES
        ],
    }, len(ZONES))

    add("cornucopia", "live", "", {
        "latest_report": {"date": "2026-08-10", "ok": True, "gap_count": 0,
                          "missing_feeds": [], "edge_notes": ["book depth capped at 3 levels"]},
        "recent_reports": [
            {"date": "2026-08-10", "ok": True, "gap_count": 0},
            {"date": "2026-08-09", "ok": False, "gap_count": 2},
        ],
        "feeds": [
            {"venue": "kraken", "symbol": "BTC-USD", "channel": "trades", "expected": True,
             "last_seen_utc": "2026-08-11T00:12:00Z"},
            {"venue": "kraken", "symbol": "ETH-USD", "channel": "book_l2", "expected": True,
             "last_seen_utc": "2026-08-11T00:12:00Z"},
        ],
    }, 2)

    # --- the recorder, right now: two crypto feeds live, the book paused, one
    # Kraken feed silent, a few Kalshi markets across two series, one late ----
    def feed(venue, channel, symbol, state, expected, tol, last=None, age=None):
        entry = {"venue": venue, "channel": channel, "symbol": symbol, "expected": expected,
                 "state": state, "tolerance_seconds": tol}
        if last is not None:
            entry["last_known_utc"] = last
            entry["age_seconds"] = age
        return entry
    add("recorder", "live", "", {
        "as_of": "2026-08-11T00:19:58Z",
        "feeds": [
            feed("KRAKEN", "trades", "BTC-USD", "live", True, 900.0, "2026-08-11T00:19:41Z", 17.0),
            feed("KRAKEN", "trades", "ETH-USD", "live", True, 900.0, "2026-08-11T00:19:12Z", 46.0),
            feed("KRAKEN", "trades", "SOL-USD", "silent", True, 900.0, "2026-08-10T21:03:55Z", 11763.0),
            feed("KRAKEN", "book_l2", "BTC-USD", "off", False, 60.0, "2026-08-06T05:48:22Z", 412296.0),
            feed("kalshi", "kalshi_book", "KXFED-26SEP-T4.00", "live", False, 600.0, "2026-08-11T00:18:30Z", 88.0),
            feed("kalshi", "kalshi_book", "KXFED-26SEP-T4.25", "live", False, 600.0, "2026-08-11T00:18:30Z", 88.0),
            feed("kalshi", "kalshi_trades", "KXFED-26SEP-T4.00", "late", False, 600.0, "2026-08-10T23:31:02Z", 2936.0),
            feed("kalshi", "kalshi_book", "KXCPIYOY-26NOV-T4.1", "live", False, 600.0, "2026-08-11T00:18:31Z", 87.0),
            feed("kalshi", "kalshi_resolutions", "KXFED-26JUL-T4.00", "final", False, 7200.0, "2026-07-31T18:00:04Z", 973194.0),
        ],
    }, 9)


    # --- the research datasets: District 2's WRDS/CRSP licence. No feed here
    # and never one — all three per-dataset states, so the page is exercised in
    # the world where one query is proved, one is merely licensed, and one
    # could not be looked at from this machine (D-154).
    def dataset(dataset_id, library, what, used_for, status, **extra):
        entry = {"id": dataset_id, "label": dataset_id, "library": library,
                 "what": what, "used_for": used_for, "access": DS_ACCESS,
                 "note": DS_SENTENCE, "status": status}
        entry.update(extra)
        return entry

    crsp_what = ("daily/monthly prices, volume, total returns, share codes, "
                 "delisting returns")
    crsp_who = "every D2 backtest; H5 residual momentum, H7 volume-conditioned reversal"
    add("datasets", "live", "", {
        "access": DS_ACCESS,
        "sentence": DS_SENTENCE,
        "datasets": [
            dataset("crsp.dsf", "crsp", crsp_what, crsp_who, "licensed",
                    district="D2", hypotheses=["H5", "H7"], holdout=dict(DS_HOLDOUT),
                    status_note="licensed and credentials are configured on this machine; "
                                "nothing has been pulled to a local artefact yet."),
            dataset("crsp.dsenames", "crsp", crsp_what, crsp_who, "ready",
                    district="D2", hypotheses=["H5", "H7"], holdout=dict(DS_HOLDOUT),
                    evidence="data/d2/universe.csv.gz",
                    coverage={"listing_intervals": 104216, "distinct_tickers": 32871,
                              "with_delisting_date": 21590,
                              "first_listed": "1925-12-31", "last_listed": "2026-08-29"}),
            dataset("crsp.dsedelist", "crsp", crsp_what, crsp_who, "licensed",
                    district="D2", hypotheses=["H5", "H7"], holdout=dict(DS_HOLDOUT),
                    status_note="licensed and credentials are configured on this machine; "
                                "nothing has been pulled to a local artefact yet."),
            dataset("comp.funda", "comp", "audited fundamentals, quarterly and annual",
                    "H6 PEAD (earnings + liquidity), cross-check of our EDGAR PIT loader",
                    "licensed", district="D2", hypotheses=["H6"], holdout=dict(DS_HOLDOUT),
                    status_note="licensed and credentials are configured on this machine; "
                                "nothing has been pulled to a local artefact yet."),
            dataset("ff", "ff", "Fama–French factor returns, risk-free rate",
                    "H5 (neutralise the momentum factor)", "licensed",
                    district="D2", hypotheses=["H5"], holdout=dict(DS_HOLDOUT),
                    status_note="licensed and credentials are configured on this machine; "
                                "nothing has been pulled to a local artefact yet."),
            dataset("optionm", "optionm",
                    "OptionMetrics IvyDB: option prices, implied vols, greeks",
                    "Options Lab (SPEC §14) research surface", "unavailable",
                    status_note="licensed, but no WRDS credentials are configured on this "
                                "machine, so we could not look. This is the expected state "
                                "in CI and on the droplet — it means 'not looked at here', "
                                "NOT 'not licensed'."),
        ],
    }, 6)

    add("tributes", "live", "", {"tributes": [{
        "id": "TG-001",
        "name": "Perp basis carry, funding-aware",
        "status": "registered",
        "family": "carry",
        "district": "D1",
        "mechanism": (
            "Perpetual futures pay a funding rate that resets every eight hours to pull the "
            "perp price back to spot. When leveraged long demand is crowded, funding turns "
            "persistently positive and a long-spot / short-perp position is paid to hold the "
            "spread. The payer is the crowded directional trader who wants leverage and is "
            "willing to rent it; the risk being taken is a gap in the spot-perp basis during a "
            "liquidation cascade, when the hedge can widen faster than funding compensates. "
            "This is a rent, not a forecast: no price prediction is required, and the position "
            "is flat in direction."
        ),
        "predicted_sign": "positive",
        "horizon": "8h funding periods, held in weeks",
        "kill_criteria": {"max_drawdown_pct": 12.0, "min_funding_bps": 1.5,
                          "review_after_days": 90},
        "holdout_period": "LOCKED",
        "trials_at_entry": 0,
        "manifest_path": "tributes/d1/TG-001.md",
    }]}, 1)

    add("verdicts", "empty",
        "no verdict yet — TG-001 is registered but has not been run through the gauntlet",
        {"verdicts": []}, 0)
    add("factors", "empty",
        "no verdict yet — TG-001 is registered but has not been run through the gauntlet, "
        "so there is nothing to attribute",
        {"factors": []}, 0)
    add("dsr", "empty",
        "the last re-check ran and found no tribute currently judged/ALIVE — TG-001 has "
        "not been run through the gauntlet yet",
        {"rows": []}, 0)

    cal_reason_a4 = (
        "RULES Amendment 4 (2026-08-09, DECISIONS D-104, operator-approved) authorizes adopting "
        "this measurement despite it being less conservative than the pre-registered guess."
    )
    cal_reason_a5 = (
        "RULES Amendment 5 (2026-08-09, DECISIONS D-117, operator-approved) rescinds Amendment "
        "4's adoption for this field: the book stream feeding the spread calibration is "
        "depth-capped without removal events, so the crossed-state filter silently discarded "
        ">95% of samples on this symbol."
    )
    cal_reason_tod = (
        "book_l2 fixture coverage is two short bursts inside a ~50.6h recorder gap, touching "
        "only 4 of 24 UTC hours — 20 hours have zero book samples. Flat 1.0 guess kept."
    )
    add("calibration", "live", "", {"symbols": [
        {"symbol": "BTC-USD", "fields": [
            {"field": "spread_bps_median", "guess": 2.0, "measured": 0.0154, "applied": 2.0,
             "status": "rescinded_amendment5", "reason": cal_reason_a5},
            {"field": "sigma_daily", "guess": 0.03, "measured": 0.0217, "applied": 0.0217,
             "status": "applied_amendment4", "reason": cal_reason_a4},
            {"field": "adv_usd", "guess": 150000000.0, "measured": 96000000.0,
             "applied": 96000000.0, "status": "applied",
             "reason": "measured lower than the guess, which raises modelled impact cost — "
                       "more conservative, so it applies under RULES §3 with no amendment."},
            {"field": "tod_spread_mult", "status": "not_estimable", "reason": cal_reason_tod},
        ]},
        {"symbol": "ETH-USD", "fields": [
            {"field": "spread_bps_median", "guess": 3.0, "measured": 0.0523, "applied": 3.0,
             "status": "rescinded_amendment5", "reason": cal_reason_a5},
            {"field": "sigma_daily", "guess": 0.04, "measured": 0.0461, "applied": 0.0461,
             "status": "applied",
             "reason": "measured higher than the guess, which raises modelled impact cost — "
                       "more conservative, so it applies under RULES §3."},
            {"field": "tod_spread_mult", "status": "not_estimable", "reason": cal_reason_tod},
        ]},
        {"symbol": "SOL-USD", "fields": [
            {"field": "spread_bps_median", "guess": 5.0, "measured": 1.38, "applied": 1.38,
             "status": "applied_amendment4", "reason": cal_reason_a4},
            {"field": "maker_adverse_bps", "guess": 2.0,
             "status": "withheld_rules3",
             "reason": "the adverse-selection term needs our own fills to measure, and the "
                       "fixture contains only anonymous public prints — the pessimistic guess "
                       "ships."},
        ]},
    ]}, 3)

    add("fillsim", "live", "", {
        "root_cause": (
            "Every snapshot in the committed fixture carries exactly three bids and three asks: "
            "the recorder ran with book_max_depth=3 and the stream is missing the size-0 removal "
            "events, so the reconstructed book degrades into a crossed or one-sided state within "
            "seconds of each snapshot. The fill arithmetic is correct — on SOL-USD, where the "
            "book is coherent, it reproduces the realised price to floating-point noise. What is "
            "wrong is the book it is handed."
        ),
        "report_path": "tests/fillsim_validation/REPORT.md",
        "symbols": [
            {"symbol": "BTC-USD", "verdict": "NOT VALIDATABLE", "sweeps": 677, "clean": 80,
             "clean_pct": 11.8, "median_optimism_bps": 4.708, "mean_optimism_bps": 7.24,
             "pct_optimistic": 77.4},
            {"symbol": "ETH-USD", "verdict": "NOT VALIDATABLE", "sweeps": 330, "clean": 6,
             "clean_pct": 1.8, "median_optimism_bps": 4.365, "mean_optimism_bps": 10.253,
             "pct_optimistic": 87.9},
            {"symbol": "SOL-USD", "verdict": "VALIDATED", "sweeps": 252, "clean": 248,
             "clean_pct": 98.4, "median_optimism_bps": 0.0, "mean_optimism_bps": 0.005,
             "pct_optimistic": 0.8},
        ],
    }, 3)

    add("safeguards", "live", "", {
        "suites": [
            {"name": "lookahead audit", "status": "green", "source": "tests/lookahead/"},
            {"name": "red-team regression", "status": "green", "source": "tests/redteam/"},
            {"name": "fill-sim validation", "status": "unknown",
             "source": "tests/fillsim_validation/ (needs pyarrow; not run in CI)"},
        ],
        "findings": [
            {"id": "H1", "title": "A hand-built verdict object can report 'graduated'",
             "severity": "high", "status": "closed",
             "where": "gamemaker.verdict.Verdict / funnel.record.TributeRecord",
             "closed_by": "D-115 constructor guards"},
            {"id": "H2", "title": "The raw data loaders have no holdout awareness",
             "severity": "high", "status": "open",
             "where": "cornucopia.loaders.pit.PITLoader, districts/d2/"},
        ],
    }, 5)

    add("spend", "live", "", {
        "gate_tripped": False,
        "malformed_lines": ["ledger/2026-07.md:41 — amount column unparseable"],
        "months": [
            {"month": "2026-07", "total_usd": 74.12,
             "by_category": {"llm": 61.4, "infra": 12.72}},
            {"month": "2026-08", "total_usd": 38.9,
             "by_category": {"llm": 31.5, "infra": 7.4}},
        ],
        "run_rate_usd": 82.0,
        "streak_months": 0,
        "subscriptions": [
            {"name": "VPS — recorder", "plan": "$6/mo", "amount_usd": 6.0, "since": "2026-08-05",
             "status": "ON", "note": "1 vCPU / 1 GB; the primary recorder under systemd"},
            {"name": "Supabase", "plan": "free ($0/mo)", "amount_usd": 0.0, "since": "2026-08-03",
             "status": "PENDING", "note": "free tier"},
        ],
        "lines": [
            {"date": "2026-08-05", "category": "infra", "amount_usd": 7.4,
             "note": "VPS, prorated", "file": "ledger/2026-08.md"},
            {"date": "2026-08-03", "category": "llm", "amount_usd": 31.5,
             "note": "Claude Code sessions, estimate", "file": "ledger/2026-08.md"},
            {"date": "2026-07-28", "category": "infra", "amount_usd": 12.72,
             "note": "VPS", "file": "ledger/2026-07.md"},
            {"date": "2026-07-14", "category": "llm", "amount_usd": 61.4,
             "note": "Claude Code sessions, estimate", "file": "ledger/2026-07.md"},
        ],
    }, 2)

    add("registry", "live", "", {
        "registered_at": "2026-08-03",
        "hypotheses": [
            {"id": "H1", "title": "Cross-sectional funding carry", "district": "D1",
             "mechanism": "Leveraged retail longs pay financing; we are the counterparty",
             "predicted_sign": "Short crowded-funding side earns carry",
             "added_by": "original slate", "registered": "2026-08-03"},
            {"id": "H2", "title": "Order-flow imbalance (Cont-Kukanov-Stoikov)", "district": "D1",
             "mechanism": "Mechanical price impact of net aggressive flow",
             "predicted_sign": "OFI positively predicts short-horizon returns",
             "added_by": "original slate", "registered": "2026-08-03"},
            {"id": "H11", "title": "Passive liquidity provision on Kraken spot", "district": "D1",
             "mechanism": "Impatient takers pay the half-spread for immediacy",
             "predicted_sign": "net NEGATIVE at the entry fee tier; destination Cryochamber",
             "added_by": "Amendment 6", "registered": "2026-09-06"},
        ],
        "amendments": [
            {"number": 3, "date": "2026-08-05",
             "title": "Plateau test: the neighbourhood median must be positive",
             "summary": "The sensitivity gate now requires a positive median across neighbours."},
            {"number": 6, "date": "2026-09-06",
             "title": "Add H11 and H12 to the pre-registered slate",
             "summary": "Two market-making hypotheses join the slate with their kill criteria."},
        ],
        "holdout": [
            {"district": "D1", "period": "forward from each tribute's registration; historical 20% locked"},
            {"district": "D2", "period": "2024-07-01 → 2026-06-30"},
            {"district": "D3", "period": "natively out-of-sample (contracts resolving after registration)"},
        ],
    }, 3)

    add("trials", "live", "", {
        "by_scope": [{"family": "carry", "district": "D1", "n": 12}],
        "counter_of_record": "MLflow",
        "global_n": 12,
    }, 1)

    # --- the Observatory: a live regime reading not yet persisted long enough
    # to earn a tilt, and a counterfactual line whose honest finding is that
    # the dynamic overlay currently COSTS a little versus static equal-risk
    # (SPEC §11: "if dynamic adds nothing, that is the finding and it ships").
    cf_rows = [
        ("2026-08-20", "2026-08-19", 1.0100, 1.0120),
        ("2026-08-21", "2026-08-20", 1.0155, 1.0190),
        ("2026-08-22", "2026-08-21", 1.0090, 1.0165),
        ("2026-08-23", "2026-08-22", 1.0210, 1.0240),
    ]
    cf_series = []
    prev_dyn, prev_sta = 1.0, 1.0
    for known_ts, decision_ts, dyn_eq, sta_eq in cf_rows:
        cf_series.append({
            "known_ts": known_ts, "decision_ts": decision_ts,
            "dynamic_return": round(dyn_eq / prev_dyn - 1, 6),
            "static_return": round(sta_eq / prev_sta - 1, 6),
            "dynamic_equity": dyn_eq, "static_equity": sta_eq,
            "dynamic_minus_static": round(dyn_eq - sta_eq, 6),
        })
        prev_dyn, prev_sta = dyn_eq, sta_eq
    add("observatory", "live", "", {
        "tilt_table": {
            "rows": OBS_TILT_ROWS,
            "hysteresis_text": OBS_HYSTERESIS_TEXT,
            "persistence_days_required": 5,
            "min_days_between_rotations": 14,
            "max_rotations_per_window": 1,
            "is_placeholder": True,
            "placeholder_note": OBS_PLACEHOLDER_NOTE,
        },
        "regime": {"status": "live", "label": "vol_spike", "confidence": 0.62,
                   "as_of": "2026-08-23T00:00:00Z", "known_ts": "2026-08-23T00:05:00Z",
                   "explanation": "vol_spike: observatory.realized_vol=0.071 >= 0.05 "
                                  "(confidence=0.620)"},
        "hysteresis": {"status": "live", "persistence_days_required": 5,
                       "min_days_between_rotations": 14, "days_persisted": 3,
                       "eligible_for_tilt": False,
                       "reason": "regime 'vol_spike' has persisted 3/5 days; holding current "
                                 "positioning",
                       "candidate_regime": "vol_spike",
                       "earliest_persistence_met_date": "2026-08-25"},
        "counterfactual": {"status": "live", "series": cf_series,
                           "gap": cf_series[-1]["dynamic_minus_static"]},
    }, len(OBS_TILT_ROWS))

    out["meta"] = envelope("meta", "live", "", {
        "clock": {"started_utc": "2026-08-09T09:00:00Z",
                  "completes_utc": "2026-08-12T09:00:00Z",
                  "elapsed_hours": 39.3,
                  "accepted": False},
        "files": files,
    })
    # the populated world is the one where something IS wrong: one feed silent
    # while the rest record, which is how a hole opens with nothing looking
    # broken. The chip reads "needs you · 1" on every page of this world.
    add("alerts", "live", "",
        {"state": "blocking",
         "counts": {"blocking": 1, "warn": 1},
         "alerts": [
             {"id": "recorder.feed_silent", "severity": "blocking",
              "title": "1 expected feed has gone quiet",
              "means": "Part of the tape is missing while the rest keeps recording, which "
                       "is how a hole opens up without anything looking broken.",
              "do": "Check the recorder's log on the droplet and the feed's own venue: "
                    "runbook § \"Restart the recorder\".",
              "where": "the droplet",
              "detail": ["kraken SOL-USD trades"]},
             {"id": "qc.stale", "severity": "warn", "title": "The newest audit is 61h old",
              "means": "The nightly audit has not run recently, so nobody has looked at "
                       "the recorded data. A stale report is not a passing one.",
              "do": "Install or check the QC timer: runbook § \"Install the standing "
                    "units on the droplet\".",
              "where": "the droplet"}],
         "clear_sentence": ""}, 2)

    return out


def write(world, name):
    d = ROOT / name
    d.mkdir(parents=True, exist_ok=True)
    assert sorted(world) == sorted(NAMES), sorted(world)
    for fname, payload in world.items():
        p = d / (fname + ".json")
        p.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("wrote", name, len(world), "files")


write(empty_world(), "empty")
write(unavailable_world(), "unavailable")
write(populated_world(), "populated")
