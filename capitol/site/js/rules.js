/* The Capitol — presentation rules, as DATA.
 *
 * Everything in this file is a lookup table, never logic. It is written as a
 * single strict-JSON object between the two marker comments below so that the
 * Python test suite can extract and parse the SAME table the browser uses
 * (tests/capitol_site/mirror.py). A mapping rule therefore cannot drift
 * between the shipped site and its tests: there is exactly one copy of it.
 *
 * Strict JSON inside the markers: double-quoted keys, no trailing commas, no
 * comments, no JS expressions. tests/capitol_site/test_static_hygiene.py
 * asserts the block still parses as JSON.
 */

/* CAPITOL-RULES-JSON-BEGIN */
var CAPITOL_RULES = {
  "missing": "—",
  "freshness": {
    "amber_after_hours": 24,
    "red_after_hours": 72,
    "unknown": {
      "tone": "bad",
      "label": "SNAPSHOT AGE UNKNOWN",
      "detail": "No readable meta.json. Treat every number on this page as of unknown vintage."
    },
    "bands": {
      "ok": {"tone": "ok", "label": "FRESH"},
      "amber": {"tone": "warn", "label": "STALE"},
      "red": {"tone": "bad", "label": "VERY STALE"}
    }
  },
  "status": {
    "live": {
      "tone": "live",
      "label": "LIVE RECORD",
      "glyph": "●",
      "plain": "Real records were read from the source."
    },
    "empty": {
      "tone": "empty",
      "label": "AWAITING FIRST RECORD",
      "glyph": "○",
      "plain": "The source was read successfully and truthfully holds nothing yet."
    },
    "unavailable": {
      "tone": "unavailable",
      "label": "COULD NOT READ",
      "glyph": "⊘",
      "plain": "The source could not be read at all. This is NOT an all-clear and NOT an empty result — nothing is known here."
    },
    "unknown": {
      "tone": "unavailable",
      "label": "COULD NOT READ",
      "glyph": "⊘",
      "plain": "The snapshot file is missing or malformed, so nothing is known here."
    }
  },
  "dots": {
    "filled": {"tone": "filled", "plain": "a real record exists"},
    "hollow": {"tone": "hollow", "plain": "a record slot that does not exist yet"},
    "accent": {"tone": "accent", "plain": "touched in the last 24 hours"}
  },
  "zone_states": {
    "live": {"tone": "live", "label": "LIT"},
    "awaiting": {"tone": "empty", "label": "AWAITING"},
    "dark": {"tone": "unavailable", "label": "DARK"}
  },
  "calibration_status": {
    "applied": {
      "tone": "ok",
      "label": "APPLIED",
      "plain": "the measurement replaced the guess — it was the more conservative number"
    },
    "withheld_rules3": {
      "tone": "warn",
      "label": "WITHHELD (RULES §3)",
      "plain": "the measurement was less conservative than the pre-registered guess, so the guess still ships"
    },
    "not_estimable": {
      "tone": "neutral",
      "label": "NOT ESTIMABLE",
      "plain": "the data cannot support a measurement at all, so nothing was changed"
    },
    "applied_amendment4": {
      "tone": "ok",
      "label": "APPLIED (AMENDMENT 4)",
      "plain": "adopted under a written, operator-approved amendment rather than the plain rule"
    },
    "rescinded_amendment5": {
      "tone": "bad",
      "label": "RESCINDED (AMENDMENT 5)",
      "plain": "an earlier adoption was taken back — the guess ships again"
    }
  },
  "fillsim_verdict": {
    "VALIDATED": {
      "tone": "ok",
      "plain": "the simulator reproduced what the venue actually gave"
    },
    "NOT VALIDATABLE": {
      "tone": "bad",
      "plain": "too few orders could be scored against a book that could have existed — no claim either way is honest"
    }
  },
  "suite_status": {
    "green": {"tone": "ok", "label": "GREEN"},
    "red": {"tone": "bad", "label": "RED"},
    "unknown": {"tone": "unavailable", "label": "UNKNOWN"}
  },
  "finding_status": {
    "open": {"tone": "warn", "label": "OPEN"},
    "closed": {"tone": "ok", "label": "CLOSED"}
  },
  "dsr_status": {
    "clears": {
      "tone": "ok",
      "label": "CLEARS",
      "plain": "recomputed against today's N, this tribute's DSR is still at or above the 0.80 bar"
    },
    "decayed": {
      "tone": "bad",
      "label": "DECAYED",
      "plain": "recomputed against today's N, this tribute's DSR has fallen below the 0.80 bar"
    },
    "unreadable": {
      "tone": "unavailable",
      "label": "UNREADABLE",
      "plain": "N or this tribute's returns could not be read, so it was not re-scored — never waved through, never frozen on a guess"
    },
    "error": {
      "tone": "bad",
      "label": "ERROR",
      "plain": "the nightly re-check hit an unexpected error scoring this tribute"
    },
    "unknown": {
      "tone": "unavailable",
      "label": "UNKNOWN STATUS",
      "plain": "this status is not one the site knows how to explain; treat it as unread"
    }
  },
  "d012_gate": {
    "threshold_usd": 100,
    "months_required": 3,
    "plain": "DECISIONS D-012: no local-LLM machine is bought until the ledger shows more than $100/month of LLM spend for three consecutive months. The meter is that streak, not a budget."
  },
  "gate_order": [
    "llm_audit",
    "purged_cv",
    "dsr",
    "pbo",
    "regime_splits",
    "sensitivity",
    "prosecutor",
    "holdout"
  ],
  "gate_plain": {
    "llm_audit": "a reader looks for lookahead and nonsense before any statistic is trusted",
    "purged_cv": "cross-validation with a gap cut around each test window so later data cannot leak into an earlier fit",
    "dsr": "the Sharpe ratio after subtracting the luck you would expect from having tried this many strategies",
    "pbo": "the chance that the best-looking strategy in-sample lands below median out-of-sample",
    "regime_splits": "does the result survive when the market changes character, or only in one weather",
    "sensitivity": "does the result survive small changes to the knobs, or is it balanced on a pin",
    "prosecutor": "an adversarial pass whose job is to argue the strategy is luck",
    "holdout": "the locked slice of history nobody may look at until this final step"
  },
  "glossary": {
    "DSR": "Deflated Sharpe Ratio — the Sharpe ratio after subtracting the luck you would expect from having tried this many strategies.",
    "PBO": "Probability of Backtest Overfitting — the chance the in-sample winner is below median out-of-sample.",
    "purged CV": "cross-validation with a gap cut around each test window so later data cannot leak into an earlier fit.",
    "holdout": "a locked slice of history nobody is allowed to read until a strategy's final judgment.",
    "N (the sacred N)": "every strategy configuration ever evaluated, counted — the number the Deflated Sharpe divides your result by.",
    "mechanism": "the plain-English reason an edge should exist, written down before any backtest is run.",
    "kill criteria": "the conditions that retire a strategy, pre-registered before it trades so they cannot be moved afterwards.",
    "optimism (bps)": "how much better the fill simulator filled than the real venue did, in hundredths of one percent.",
    "clean sample": "the share of orders where the reconstructed order book was two-sided and uncrossed — a book that could actually have existed.",
    "72h clock": "the unbroken recording window Phase 0 acceptance requires before the season may start.",
    "snapshot age": "how long ago the exporter read the sources. Every number on this site is exactly that old.",
    "regime": "a named market condition (calm, a vol spike, a funding inversion...) the Observatory reads off a fixed set of measured features — never a fitted or learned guess.",
    "hysteresis": "a new regime must hold for several days, and the book may not rotate more than once every couple of weeks, so a label that flickers day to day cannot force a trade every day.",
    "walk-forward": "at each decision point the comparison sees only what was knowable then, and is scored on the period after — never on data it has already seen.",
    "dynamic-vs-static counterfactual": "the mandatory comparison of the real, regime-aware allocator against a static equal-risk baseline that never sees a regime label. If the dynamic one adds nothing, that is the finding, and it ships.",
    "factor attribution": "how much of a tribute's return moves with known, priced exposures (market, size, momentum, carry) versus genuinely unexplained — a report filed after the verdict, never an input to it.",
    "repackaged beta": "a return dominated by known factor exposures rather than by anything the strategy itself found — reported when R² against the named factors is high, whatever the headline return looks like.",
    "standing DSR re-check": "RULES §2's DSR bar is never checked just once — the bar rises with every new trial in the same family, so a pass is re-checked nightly rather than being permanent."
  },
  "empty_frames": {
    "trading": {
      "title": "Trading",
      "sub": "Victors' Village & the Bench",
      "milestone": "the first pod arms after Phase 4 acceptance (human-approved)."
    },
    "graveyard": {
      "title": "Graveyard",
      "sub": "the kill wall",
      "milestone": "the first verdict lands with trial #1."
    },
    "cryochamber": {
      "title": "Cryochamber",
      "sub": "frozen, not dead",
      "milestone": "the first conditional death; H11 is pre-registered to arrive here."
    },
    "gauntlet": {
      "title": "The Gauntlet Walk",
      "sub": "eight gates, one verdict",
      "milestone": "the first tribute is judged — which requires a registered tribute and a completed gauntlet run."
    },
    "killwall": {
      "title": "The Kill Wall",
      "sub": "cause-of-death plaques",
      "milestone": "the first tribute is killed — which requires a registered tribute tripping one of its own pre-registered kill criteria."
    }
  },
  "href_pattern": "^([A-Za-z0-9_-]+\\.html(#[A-Za-z0-9_-]+)?|#[A-Za-z0-9_-]+)$",
  "pages": [
    "index.html",
    "trading.html",
    "testing.html",
    "research.html",
    "graveyard.html",
    "data.html",
    "ledger.html",
    "arenamap.html",
    "cockpit.html",
    "tributes.html",
    "calibration.html",
    "fillsim.html",
    "safeguards.html",
    "gauntlet.html",
    "killwall.html",
    "glossary.html",
    "observatory.html"
  ],
  "destinations": [
    {"id": "data", "label": "DATA", "sub": "recorder, QC, costs & calibration", "href": "data.html", "source": "cornucopia", "lights": "with the first clean QC report on the tape"},
    {"id": "cryochamber", "label": "CRYOCHAMBER", "sub": "frozen, with revival predicates", "href": "graveyard.html#cryochamber", "source": "verdicts", "lights": "when a strategy is frozen"},
    {"id": "graveyard", "label": "GRAVEYARD", "sub": "the kill wall", "href": "graveyard.html", "source": "verdicts", "lights": "at the first kill"},
    {"id": "research", "label": "RESEARCH", "sub": "tributes, hypotheses, rules", "href": "research.html", "source": "tributes", "lights": "at the first registered tribute"},
    {"id": "testing", "label": "TESTING", "sub": "Arena & Gauntlet", "href": "testing.html", "source": "verdicts", "lights": "at trial #1"},
    {"id": "trading", "label": "TRADING", "sub": "Village & Bench", "href": "trading.html", "source": "", "lights": "at the first live position, after Phase 4 acceptance"},
    {"id": "ledger", "label": "LEDGER", "sub": "spend & the hardware gate", "href": "ledger.html", "source": "spend", "lights": "at the first ledger line"}
  ],
  "gate_names": {
    "llm_audit": "LLM audit",
    "purged_cv": "Purged CV",
    "dsr": "Deflated Sharpe",
    "pbo": "PBO",
    "regime_splits": "Regime splits",
    "sensitivity": "Plateau",
    "prosecutor": "Prosecutor",
    "holdout": "Holdout"
  },
  "gate_short": {
    "llm_audit": "code and logic review",
    "purged_cv": "leak-free cross-validation",
    "dsr": "raw Sharpe corrected for N",
    "pbo": "probability of backtest overfit",
    "regime_splits": "survives each regime",
    "sensitivity": "stable across neighbours",
    "prosecutor": "adversarial memo",
    "holdout": "run once, at graduation"
  },
  "gate_verdicts": {
    "pass": {"tone": "verdict-pass", "label": "PASS"},
    "fail": {"tone": "verdict-fail", "label": "FAIL"},
    "conditional": {"tone": "verdict-cond", "label": "COND"},
    "not_run": {"tone": "empty", "label": "not run"},
    "unknown": {"tone": "empty", "label": "—"}
  },
  "death_causes": ["lookahead", "no mechanism", "failed holdout", "PBO", "leakage", "shadow_refuted", "other"],
  "running_cost_categories": ["infra", "market_data", "fees", "llm_run"],
  "spend_category_labels": {
    "llm_run": "LLM-run",
    "llm_build": "LLM-build",
    "llm_api": "LLM-build (legacy label)",
    "llm": "LLM",
    "infra": "Infra",
    "market_data": "Data",
    "fees": "Fees",
    "other": "Other"
  },
  "asset_classes": [
    {"id": "prediction", "label": "Prediction markets", "sub": "Kalshi · District 3 · the live district",
     "district": "D3", "venues": ["kalshi"], "channels": ["kalshi_book", "kalshi_trades", "kalshi_resolutions"],
     "lights": "with the first Kalshi poll", "grouped_by": "series"},
    {"id": "crypto", "label": "Crypto", "sub": "Kraken spot · District 1 · recorded, live deferred",
     "district": "D1", "venues": ["kraken"], "channels": ["trades", "book_l2", "funding", "open_interest"],
     "lights": "with the recorder's first row"},
    {"id": "equities", "label": "Equities", "sub": "WRDS / CRSP · District 2 · research only, queried at research time",
     "district": "D2", "venues": ["wrds"], "channels": ["crsp_dsf", "crsp_dsenames"],
     "kind": "research", "tag": "RESEARCH",
     "tag_meaning": "this data is queried for research and is never traded on",
     "health": "not recorded",
     "lights": "at the first universe pull — there is no recorder for equities; WRDS is read when a study runs"},
    {"id": "other", "label": "Other feeds", "sub": "anything recorded outside the three districts",
     "district": "", "venues": [], "channels": [], "lights": "only if something unexpected is ever recorded"}
  ],
  "regime_labels": {
    "calm": {"label": "CALM", "tone": "ok",
             "plain": "no measured condition has tripped its threshold"},
    "growth_expansion": {"label": "GROWTH EXPANSION", "tone": "ok",
                          "plain": "price has trended up over the growth window past its threshold"},
    "growth_contraction": {"label": "GROWTH CONTRACTION", "tone": "warn",
                            "plain": "price has trended down over the growth window past its threshold"},
    "liquidity_drain": {"label": "LIQUIDITY DRAIN", "tone": "bad",
                         "plain": "traded volume has dropped sharply against its own recent baseline"},
    "funding_inversion": {"label": "FUNDING INVERSION", "tone": "warn",
                           "plain": "perpetual funding has turned persistently negative"},
    "vol_spike": {"label": "VOL SPIKE", "tone": "bad",
                  "plain": "realized volatility has jumped past its threshold"},
    "vol_surface_stress": {"label": "VOL SURFACE STRESS", "tone": "bad",
                            "plain": "the fitted options vol surface is pricing an elevated level, a steep skew, or a backwardated term structure"}
  },
  "feed_state_words": {
    "live": "recording", "late": "late", "silent": "silent", "off": "off", "never": "never written",
    "final": "settled", "stale": "stale", "unknown": "unknown"
  },
  "dataset_state_words": {
    "ready": "ready", "licensed": "licensed", "unavailable": "could not look"
  },
  "dataset_state_tones": {
    "ready": "ok", "licensed": "research", "unavailable": "unavailable"
  },
  "alert_words": {
    "blocking": "needs you", "warn": "worth a look", "clear": "all clear", "unknown": "could not read"
  },
  "alert_tones": {
    "blocking": "bad", "warn": "warn", "clear": "ok", "unknown": "unavailable"
  },
  "alert_clear_sentence": "Nothing needs you. Every check that could be made was made, and passed.",
  "alert_unknown_sentence": "The alert board could not be read, so this page cannot say whether anything needs you. That is not the same as all clear.",
  "phase4_sentence": "No pod is live. The first pod arms after Phase 4 acceptance (human-approved).",
  "no_page_yet": "no page for this yet — it arrives in a later round"
};
/* CAPITOL-RULES-JSON-END */

if (typeof module !== "undefined" && module.exports) {
  module.exports = CAPITOL_RULES;
}
if (typeof globalThis !== "undefined") {
  globalThis.CAPITOL_RULES = CAPITOL_RULES;
}
