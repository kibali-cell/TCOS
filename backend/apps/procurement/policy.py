"""Procurement thresholds. PROVISIONAL (D-168): the Home must confirm these in writing; until
then they are the rules the system enforces. They are constants, so changing them is a reviewed
code change, not a screen."""

PRICE_TOLERANCE_PERCENT = 10  # D-167: an order may cost up to this much over the estimate.
ONE_QUOTATION_UP_TO_TZS = 100_000  # one quotation or a documented market-price check
TWO_QUOTATIONS_UP_TO_TZS = 500_000  # at least two written quotations; above this, three
AGGREGATE_DAYS = 30  # purchases from one supplier for one department are added together
EXCEPTION_KINDS = ("EMERGENCY", "SOLE_SOURCE")


def quotations_needed(total_tzs: int) -> int:
    if total_tzs <= ONE_QUOTATION_UP_TO_TZS:
        return 1
    if total_tzs <= TWO_QUOTATIONS_UP_TO_TZS:
        return 2
    return 3


def as_dict() -> dict:
    return {
        "provisional": True,
        "price_tolerance_percent": PRICE_TOLERANCE_PERCENT,
        "one_quotation_up_to_tzs": ONE_QUOTATION_UP_TO_TZS,
        "two_quotations_up_to_tzs": TWO_QUOTATIONS_UP_TO_TZS,
        "three_quotations_above_tzs": TWO_QUOTATIONS_UP_TO_TZS,
        "aggregate_days": AGGREGATE_DAYS,
        "note": "Provisional until the Home confirms the thresholds in writing.",
    }
