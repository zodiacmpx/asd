"""Risk filters applied after edge calculation."""

from datetime import datetime, timezone
from dateutil import parser as date_parser

MIN_VOLUME_USD = 10_000
MIN_LIQUIDITY_USD = 5_000
MIN_DAYS_TO_RESOLUTION = 3
MAX_DAYS_TO_RESOLUTION = 365
PRICE_FLOOR = 0.03   # Markets priced below 3% are near-impossible (thin edge)
PRICE_CEIL = 0.97    # Markets priced above 97% are near-certain


class RiskFilterResult:
    def __init__(self):
        self.passed = True
        self.failures: list[str] = []
        self.warnings: list[str] = []

    def fail(self, reason: str):
        self.passed = False
        self.failures.append(reason)

    def warn(self, reason: str):
        self.warnings.append(reason)

    def __bool__(self):
        return self.passed

    def summary(self) -> str:
        if self.passed:
            parts = ["PASS"]
            if self.warnings:
                parts.append(f"({len(self.warnings)} warnings)")
            return " ".join(parts)
        return f"FAIL: {'; '.join(self.failures)}"


def apply_risk_filters(market: dict, thesis: dict) -> RiskFilterResult:
    """
    Run all risk filters for a market candidate.
    market must have '_current_price' injected before calling.
    """
    result = RiskFilterResult()

    _check_liquidity(market, result)
    _check_time_horizon(market, result)
    _check_price_extremity(market, result)
    _check_thesis_confidence(thesis, result)

    return result


def _check_liquidity(market: dict, result: RiskFilterResult):
    volume = float(market.get("volume") or 0)
    liquidity = float(market.get("liquidity") or 0)

    if volume < MIN_VOLUME_USD:
        result.fail(f"volume ${volume:,.0f} < ${MIN_VOLUME_USD:,} minimum")
    elif volume < 50_000:
        result.warn(f"moderate volume ${volume:,.0f}")

    if liquidity < MIN_LIQUIDITY_USD:
        result.fail(f"liquidity ${liquidity:,.0f} < ${MIN_LIQUIDITY_USD:,} minimum")


def _check_time_horizon(market: dict, result: RiskFilterResult):
    end_date_str = market.get("endDate")
    if not end_date_str:
        result.fail("no resolution date")
        return
    try:
        end_date = date_parser.parse(end_date_str)
        if end_date.tzinfo is None:
            end_date = end_date.replace(tzinfo=timezone.utc)
        days = (end_date - datetime.now(timezone.utc)).days
        if days < MIN_DAYS_TO_RESOLUTION:
            result.fail(f"resolves in {days} days (too soon)")
        elif days > MAX_DAYS_TO_RESOLUTION:
            result.fail(f"resolves in {days} days (too far out)")
        elif days < 14:
            result.warn(f"short time horizon: {days} days")
    except Exception:
        result.warn("could not parse resolution date")


def _check_price_extremity(market: dict, result: RiskFilterResult):
    price = float(market.get("_current_price") or 0.5)
    if price < PRICE_FLOOR:
        result.fail(f"market price {price:.1%} is near-impossible")
    elif price > PRICE_CEIL:
        result.fail(f"market price {price:.1%} is near-certain")
    elif price < 0.05 or price > 0.95:
        result.warn(f"extreme market price {price:.1%}")


def _check_thesis_confidence(thesis: dict, result: RiskFilterResult):
    if thesis.get("confidence") == "low":
        result.warn("low thesis confidence — high model uncertainty")
