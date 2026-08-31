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
    "snapshot age": "how long ago the exporter read the sources. Every number on this site is exactly that old."
  },
  "empty_frames": {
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
    "cockpit.html",
    "tributes.html",
    "calibration.html",
    "fillsim.html",
    "safeguards.html",
    "gauntlet.html",
    "killwall.html",
    "glossary.html"
  ],
  "no_page_yet": "no page for this yet — it arrives in a later round"
};
/* CAPITOL-RULES-JSON-END */

if (typeof module !== "undefined" && module.exports) {
  module.exports = CAPITOL_RULES;
}
if (typeof globalThis !== "undefined") {
  globalThis.CAPITOL_RULES = CAPITOL_RULES;
}
