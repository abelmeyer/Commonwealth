"""Microstructure family (SPEC §7): slate hypothesis H2, order-flow imbalance.

Family note (flagged for the integrator): the Round 10 charter split the
slate as "momentum + reversal" (AS) and "carry + vol" (AT), which leaves H2
unassigned — OFI's mechanism ("mechanical price impact of net aggressive
flow", Cont–Kukanov–Stoikov) is microstructure, the family SPEC §7 provides
for exactly this. The family label matters beyond taxonomy: DSR's N is the
MLflow trial count for the family+district scope (SPEC §8), so mislabelling
H2 "momentum" would pool its trials with H4's. The honest label is used and
the assignment is flagged in the PR for ratification.
"""
from tributes.microstructure.order_flow_imbalance import OrderFlowImbalanceStrategy

__all__ = ["OrderFlowImbalanceStrategy"]
