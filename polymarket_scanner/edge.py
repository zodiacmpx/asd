"""Edge calculation between independent thesis and market price."""

from dataclasses import dataclass

CANDIDATE_THRESHOLD_PP = 15.0  # Log as candidate when |edge| >= 15pp
ALERT_THRESHOLD_PP = 20.0      # Alert when |edge| >= 20pp (+ other conditions)


@dataclass
class EdgeResult:
    market_id: str
    question: str
    thesis_probability: float
    market_price: float
    edge_pp: float       # Signed: positive = YES underpriced, negative = NO underpriced
    abs_edge_pp: float
    direction: str       # "YES" or "NO"
    confidence: str      # from thesis
    is_candidate: bool   # abs_edge >= CANDIDATE_THRESHOLD_PP
    is_alert: bool       # abs_edge >= ALERT_THRESHOLD_PP and confidence == "high"


def calculate_edge(
    market_id: str,
    question: str,
    thesis: dict,
    market_price: float,
) -> EdgeResult:
    """
    Calculate the asymmetric edge between thesis probability and market price.

    Positive edge_pp → thesis says YES is underpriced → bet YES.
    Negative edge_pp → thesis says NO is underpriced → bet NO.
    """
    thesis_prob = float(thesis["probability"])
    confidence = thesis.get("confidence", "low")

    edge = thesis_prob - market_price
    edge_pp = edge * 100.0
    abs_edge_pp = abs(edge_pp)
    direction = "YES" if edge >= 0 else "NO"

    is_candidate = abs_edge_pp >= CANDIDATE_THRESHOLD_PP
    is_alert = abs_edge_pp >= ALERT_THRESHOLD_PP and confidence == "high"

    return EdgeResult(
        market_id=market_id,
        question=question,
        thesis_probability=thesis_prob,
        market_price=market_price,
        edge_pp=edge_pp,
        abs_edge_pp=abs_edge_pp,
        direction=direction,
        confidence=confidence,
        is_candidate=is_candidate,
        is_alert=is_alert,
    )
