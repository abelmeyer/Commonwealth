"""Vol family (SPEC §7): EMPTY, and deliberately so.

The pre-registered slate (RULES §4 + Amendment 1, H1-H10) contains zero
vol-family hypotheses. The Options Lab's future delta-hedged vol tribute
(SPEC §14, paper-only in v1) is a Phase 8 item that was never added to the
slate, and RULES §4 permits additions ONLY via dated amendment BEFORE any
related data analysis begins. Inventing a vol hypothesis here to fill the
directory would be silent slate expansion — precisely what pre-registration
exists to prevent — so this package records the fact instead of papering
over it.

If the operator wants a vol-family tribute, the path is: dated RULES
amendment first, implementation second. This package is the placeholder
that keeps the family's import path stable for that day.
"""

__all__: list = []
