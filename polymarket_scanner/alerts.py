"""Alert formatting and persistence."""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

ALERTS_FILE = Path("data/alerts.jsonl")
_SEP = "=" * 72


def format_alert(edge_result, thesis: dict, risk_result, market: dict, trigger: str) -> str:
    """Return a human-readable alert block for stdout/log display."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    arrow = "↑ YES" if edge_result.direction == "YES" else "↓ NO"
    q = edge_result.question

    lines = [
        _SEP,
        f"  EDGE ALERT  [{trigger.upper()}]  {now}",
        _SEP,
        f"  {q[:72]}",
        "",
        f"  Market price   : {edge_result.market_price:.1%}",
        f"  Thesis estimate: {edge_result.thesis_probability:.1%}",
        f"  Edge           : {edge_result.edge_pp:+.1f}pp  ({arrow} underpriced)",
        f"  Confidence     : {edge_result.confidence.upper()}",
        "",
        "  Reasoning:",
    ]

    reasoning = thesis.get("reasoning", "N/A")
    for chunk in _wrap(reasoning, 68):
        lines.append(f"    {chunk}")

    yes_factors = thesis.get("key_factors_yes", [])[:3]
    no_factors = thesis.get("key_factors_no", [])[:3]
    risks = thesis.get("risks_to_thesis", [])[:2]

    if yes_factors:
        lines.append("")
        lines.append("  Factors → YES:")
        for f in yes_factors:
            lines.append(f"    + {f}")

    if no_factors:
        lines.append("")
        lines.append("  Factors → NO:")
        for f in no_factors:
            lines.append(f"    - {f}")

    if risks:
        lines.append("")
        lines.append("  Thesis risks:")
        for r in risks:
            lines.append(f"    ! {r}")

    if risk_result.warnings:
        lines.append("")
        lines.append("  Risk warnings:")
        for w in risk_result.warnings:
            lines.append(f"    ⚠  {w}")

    vol = float(market.get("volume") or 0)
    liq = float(market.get("liquidity") or 0)
    lines.append("")
    lines.append(f"  Volume: ${vol:,.0f}   Liquidity: ${liq:,.0f}")
    lines.append(_SEP)

    return "\n".join(lines)


def save_alert(edge_result, thesis: dict, risk_result, market: dict, trigger: str) -> str:
    """Persist alert to JSONL and return formatted string."""
    Path("data").mkdir(exist_ok=True)

    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "trigger": trigger,
        "market_id": edge_result.market_id,
        "question": edge_result.question,
        "market_price": edge_result.market_price,
        "thesis_probability": edge_result.thesis_probability,
        "edge_pp": round(edge_result.edge_pp, 2),
        "direction": edge_result.direction,
        "confidence": edge_result.confidence,
        "reasoning": thesis.get("reasoning", ""),
        "risk_warnings": risk_result.warnings,
    }

    with open(ALERTS_FILE, "a") as f:
        f.write(json.dumps(record) + "\n")

    text = format_alert(edge_result, thesis, risk_result, market, trigger)
    log.info(f"ALERT saved: {edge_result.market_id} edge={edge_result.edge_pp:+.1f}pp")
    return text


def _wrap(text: str, width: int) -> list[str]:
    words = text.split()
    lines, current = [], []
    length = 0
    for word in words:
        if length + len(word) + 1 > width and current:
            lines.append(" ".join(current))
            current, length = [], 0
        current.append(word)
        length += len(word) + 1
    if current:
        lines.append(" ".join(current))
    return lines or [""]
