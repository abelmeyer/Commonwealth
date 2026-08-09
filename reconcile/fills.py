"""Fill-level reconciliation: our internal fills vs a venue statement's fills.

Matching key is ``venue_fill_id`` ONLY (see ``reconcile.records.FillRecord``).
Symbol/side/qty/price are compared, never used to decide whether two records
are "the same trade" — that is what lets a genuine price or quantity
discrepancy on a real trade surface as a discrepancy instead of being
silently treated as two unrelated fills.
"""
from __future__ import annotations

from collections import defaultdict

from reconcile.records import FillRecord
from reconcile.report import Discrepancy, DiscrepancyCategory, decimal_str
from reconcile.tolerance import Tolerance


def _group_by_id(fills: tuple[FillRecord, ...]) -> dict[str, list[FillRecord]]:
    grouped: dict[str, list[FillRecord]] = defaultdict(list)
    for fill in fills:
        grouped[fill.venue_fill_id].append(fill)
    return grouped


def reconcile_fills(
    our_fills: tuple[FillRecord, ...],
    venue_fills: tuple[FillRecord, ...],
    *,
    qty_tolerance: Tolerance | None = None,
    price_tolerance: Tolerance | None = None,
) -> tuple[Discrepancy, ...]:
    """Match fills by ``venue_fill_id`` and return every discrepancy found.

    An empty return means every fill matched exactly (within the supplied,
    documented tolerances) — a clean statement reconciles silently.
    """
    qty_tolerance = qty_tolerance or Tolerance.exact()
    price_tolerance = price_tolerance or Tolerance.exact()

    ours_by_id = _group_by_id(our_fills)
    venues_by_id = _group_by_id(venue_fills)

    discrepancies: list[Discrepancy] = []

    for venue_fill_id in sorted(set(ours_by_id) | set(venues_by_id)):
        ours = ours_by_id.get(venue_fill_id, [])
        venues = venues_by_id.get(venue_fill_id, [])

        if len(ours) > 1:
            symbol = ours[0].symbol
            discrepancies.append(
                Discrepancy(
                    category=DiscrepancyCategory.DUPLICATE,
                    symbol=symbol,
                    key=venue_fill_id,
                    detail=(
                        f"our record contains {len(ours)} fills for "
                        f"venue_fill_id={venue_fill_id!r} (expected at most 1)"
                    ),
                )
            )
        if len(venues) > 1:
            symbol = venues[0].symbol
            discrepancies.append(
                Discrepancy(
                    category=DiscrepancyCategory.DUPLICATE,
                    symbol=symbol,
                    key=venue_fill_id,
                    detail=(
                        f"venue statement contains {len(venues)} fills for "
                        f"venue_fill_id={venue_fill_id!r} (expected at most 1)"
                    ),
                )
            )
        if len(ours) != 1 or len(venues) != 1:
            # Ambiguous or one-sided: report missing-side discrepancies for
            # the non-duplicated remainder, but do not attempt a 1:1 field
            # comparison when either side is duplicated or absent.
            if len(ours) == 0 and len(venues) >= 1:
                symbol = venues[0].symbol
                discrepancies.append(
                    Discrepancy(
                        category=DiscrepancyCategory.MISSING_ON_OUR_SIDE,
                        symbol=symbol,
                        key=venue_fill_id,
                        detail=(
                            f"venue_fill_id={venue_fill_id!r} present in venue statement "
                            "but absent from our fill record"
                        ),
                    )
                )
            elif len(venues) == 0 and len(ours) >= 1:
                symbol = ours[0].symbol
                discrepancies.append(
                    Discrepancy(
                        category=DiscrepancyCategory.MISSING_ON_THEIR_SIDE,
                        symbol=symbol,
                        key=venue_fill_id,
                        detail=(
                            f"venue_fill_id={venue_fill_id!r} present in our fill record "
                            "but absent from venue statement"
                        ),
                    )
                )
            continue

        our_fill, venue_fill = ours[0], venues[0]

        # Symbol and side are compared EXACTLY — no tolerance is meaningful on
        # a categorical, and both were documented as compared but were not
        # (D-106, found by Track AM's property suite). A side disagreement is a
        # 2x position error; a symbol disagreement means these are not the same
        # trade despite sharing a venue_fill_id. Both were reconciling cleanly.
        if our_fill.symbol != venue_fill.symbol:
            discrepancies.append(
                Discrepancy(
                    category=DiscrepancyCategory.SYMBOL_MISMATCH,
                    symbol=our_fill.symbol,
                    key=venue_fill_id,
                    detail=(
                        f"venue_fill_id={venue_fill_id!r} symbol mismatch: "
                        f"ours={our_fill.symbol!r} venue={venue_fill.symbol!r}"
                    ),
                )
            )
        if our_fill.side != venue_fill.side:
            discrepancies.append(
                Discrepancy(
                    category=DiscrepancyCategory.SIDE_MISMATCH,
                    symbol=our_fill.symbol,
                    key=venue_fill_id,
                    detail=(
                        f"venue_fill_id={venue_fill_id!r} side mismatch: "
                        f"ours={our_fill.side!r} venue={venue_fill.side!r} "
                        "— a side disagreement is a 2x position error"
                    ),
                )
            )
        if not qty_tolerance.matches(our_fill.qty, venue_fill.qty):
            discrepancies.append(
                Discrepancy(
                    category=DiscrepancyCategory.QUANTITY_MISMATCH,
                    symbol=our_fill.symbol,
                    key=venue_fill_id,
                    detail=(
                        f"venue_fill_id={venue_fill_id!r} qty mismatch: "
                        f"ours={decimal_str(our_fill.qty)} "
                        f"venue={decimal_str(venue_fill.qty)}"
                    ),
                )
            )
        if not price_tolerance.matches(our_fill.price, venue_fill.price):
            discrepancies.append(
                Discrepancy(
                    category=DiscrepancyCategory.PRICE_MISMATCH,
                    symbol=our_fill.symbol,
                    key=venue_fill_id,
                    detail=(
                        f"venue_fill_id={venue_fill_id!r} price mismatch: "
                        f"ours={decimal_str(our_fill.price)} "
                        f"venue={decimal_str(venue_fill.price)}"
                    ),
                )
            )

    return tuple(discrepancies)
