"""
Prediction log and Brier score tracker.

All predictions are appended to data/predictions.jsonl.
When a market resolves, update_resolution() fills in outcome + brier_score.
Brier score = (probability - outcome)^2; lower is better.
  Perfect calibration at 0.0, coin-flip baseline at 0.25, worst at 1.0.
"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

DATA_DIR = Path("data")
PREDICTIONS_FILE = DATA_DIR / "predictions.jsonl"


def _ensure_data_dir():
    DATA_DIR.mkdir(exist_ok=True)


def log_prediction(
    market_id: str,
    question: str,
    thesis_prob: float,
    market_price: float,
    edge_pp: float,
    confidence: str,
    direction: str,
    risk_result,
    thesis: dict,
    trigger: str = "scheduled",
) -> dict:
    """Append a candidate prediction to the JSONL log."""
    _ensure_data_dir()

    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "trigger": trigger,
        "market_id": market_id,
        "question": question,
        "thesis_probability": thesis_prob,
        "market_price": market_price,
        "edge_pp": round(edge_pp, 2),
        "direction": direction,
        "confidence": confidence,
        "risk_filters_passed": risk_result.passed,
        "risk_failures": risk_result.failures,
        "risk_warnings": risk_result.warnings,
        "reasoning": thesis.get("reasoning", ""),
        "key_factors_yes": thesis.get("key_factors_yes", []),
        "key_factors_no": thesis.get("key_factors_no", []),
        "risks_to_thesis": thesis.get("risks_to_thesis", []),
        # Filled on resolution:
        "outcome": None,
        "brier_score": None,
    }

    with open(PREDICTIONS_FILE, "a") as f:
        f.write(json.dumps(record) + "\n")

    log.debug(f"Logged prediction: {market_id} edge={edge_pp:+.1f}pp conf={confidence}")
    return record


def update_resolution(market_id: str, outcome: bool) -> int:
    """
    Mark all unresolved predictions for market_id with outcome and Brier score.
    Returns number of records updated.
    """
    _ensure_data_dir()
    if not PREDICTIONS_FILE.exists():
        return 0

    records = []
    updated = 0

    with open(PREDICTIONS_FILE) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if rec["market_id"] == market_id and rec["outcome"] is None:
                rec["outcome"] = bool(outcome)
                rec["brier_score"] = round((rec["thesis_probability"] - float(outcome)) ** 2, 6)
                updated += 1
            records.append(rec)

    with open(PREDICTIONS_FILE, "w") as f:
        for rec in records:
            f.write(json.dumps(rec) + "\n")

    log.info(f"Resolved {updated} predictions for {market_id} (outcome={outcome})")
    return updated


def get_calibration_stats() -> dict:
    """Aggregate Brier score statistics over all resolved predictions."""
    if not PREDICTIONS_FILE.exists():
        return {"total_predictions": 0, "resolved": 0, "mean_brier_score": None}

    total = 0
    resolved = 0
    brier_sum = 0.0
    by_confidence: dict[str, list[float]] = {"high": [], "medium": [], "low": []}
    by_direction: dict[str, list[float]] = {"YES": [], "NO": []}

    with open(PREDICTIONS_FILE) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            total += 1
            if rec.get("brier_score") is not None:
                resolved += 1
                bs = rec["brier_score"]
                brier_sum += bs
                conf = rec.get("confidence", "medium")
                by_confidence.setdefault(conf, []).append(bs)
                direction = rec.get("direction", "YES")
                by_direction.setdefault(direction, []).append(bs)

    mean_brier = brier_sum / resolved if resolved > 0 else None

    def _agg(scores: list[float]) -> dict:
        if not scores:
            return {"count": 0, "mean_brier": None}
        return {"count": len(scores), "mean_brier": round(sum(scores) / len(scores), 4)}

    return {
        "total_predictions": total,
        "resolved": resolved,
        "mean_brier_score": round(mean_brier, 4) if mean_brier is not None else None,
        "by_confidence": {k: _agg(v) for k, v in by_confidence.items()},
        "by_direction": {k: _agg(v) for k, v in by_direction.items()},
    }


def list_open_predictions() -> list[dict]:
    """Return all predictions that haven't resolved yet."""
    if not PREDICTIONS_FILE.exists():
        return []
    result = []
    with open(PREDICTIONS_FILE) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if rec.get("outcome") is None:
                result.append(rec)
    return result
