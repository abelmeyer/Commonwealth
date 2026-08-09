---
paper_section: 6
title: "The kill list"
status: generated
---

# 6 · The kill list

This is the paper's centerpiece, and it comes before the survivors deliberately: the
headline artifact of this project is the record of what died, of what cause, at what
trial count (D-001; RULES §7). A kill list is the one artifact luck cannot produce.

## 6.1 How a tribute dies

The taxonomy is pre-specified (SPEC §9), and every death carries its cause:

**Graveyard — permanent, never revived**: confirmed lookahead or leakage; no coherent
mechanism; failed locked holdout; PBO > 0.5; irreproducible results; or `shadow_refuted`
— a benched tribute whose live shadow record refutes the edge, the live-data analogue of
a failed holdout (SPEC §7 death causes; D-098).

**Cryochamber — conditional, frozen with machine-checkable revival predicates**: costs
exceed edge at current fees/spreads; wrong regime; capacity below viable minimum;
insufficient data for significance. Predicates are evaluated nightly by the Warden;
a tripped predicate re-enters the tribute automatically — as a **new trial**, through
the full gauntlet, on data including its death period, at minimum allocation if it
graduates (SPEC §9; D-004). Revival raises the DSR bar for everyone, including the
revived tribute itself.

## 6.2 The record

Everything below this line is generated from the system of record by the Chronicle
(`chronicle/`), whose renderers take the complete set of records and structurally cannot
drop one (`tests/chronicle/test_honesty.py`); the paper's assembler separately refuses
to build if this section's marker is missing or if any table here were hand-written
(`paper/build.py`). If the record is empty, this section says so — an empty kill list at
skeleton time is the honest state, and a full one at judgment time will render here
without a word of this section changing.

<!-- chronicle:kill_list -->
