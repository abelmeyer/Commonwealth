-- Mechanism floor raised 40 -> 200 chars; predicted_sign pinned to a binary enum.
-- Ratified 2026-08-05 under D-057 (user delegated the call to the integrator).
--
-- v1's 40-character CHECK admitted "Momentum works because investors underreact"
-- (43 chars) — a belief that answers neither of SPEC §7's two questions (who
-- pays us, and why they keep doing it). The database is the last line of the
-- "no mechanism, no entry" invariant, so it must agree with tools/lint_manifests.py
-- rather than being the weaker of the two gates.

alter table public.tributes
  drop constraint tributes_mechanism_check;

alter table public.tributes
  add constraint tributes_mechanism_check
  check (length(trim(mechanism)) >= 200);

-- predicted_sign was free text in v1. It exists to PRE-REGISTER the direction
-- of the claim, which is the whole defence against post-hoc sign-flipping
-- (flip the sign after seeing results and you have silently doubled your
-- trials). A nullable free-text column cannot enforce that; a binary enum can.
create type public.predicted_sign as enum ('positive', 'negative');

alter table public.tributes
  alter column predicted_sign type public.predicted_sign
  using predicted_sign::public.predicted_sign;
