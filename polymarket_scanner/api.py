"""Polymarket Gamma API client."""

import json
import time
import logging
import requests
from typing import Optional

log = logging.getLogger(__name__)

GAMMA_BASE = "https://gamma-api.polymarket.com"
_SESSION = requests.Session()
_SESSION.headers["User-Agent"] = "polymarket-edge-scanner/1.0"


def _get(url: str, params: dict = None, retries: int = 3) -> dict | list:
    for attempt in range(retries):
        try:
            resp = _SESSION.get(url, params=params, timeout=30)
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as e:
            if attempt == retries - 1:
                raise
            wait = 2 ** attempt
            log.warning(f"Request failed ({e}), retrying in {wait}s")
            time.sleep(wait)


def fetch_active_markets(limit: int = 200, min_volume: float = 1_000) -> list[dict]:
    """Fetch active binary markets from Polymarket, filtered by minimum volume."""
    markets: list[dict] = []
    offset = 0
    page_size = 100

    while len(markets) < limit:
        batch = _get(
            f"{GAMMA_BASE}/markets",
            params={
                "active": "true",
                "closed": "false",
                "limit": page_size,
                "offset": offset,
            },
        )
        if not batch:
            break
        markets.extend(batch)
        offset += len(batch)
        if len(batch) < page_size:
            break

    # Keep only binary markets (2 outcomes) with sufficient volume
    result = []
    for m in markets:
        volume = float(m.get("volume") or 0)
        if volume < min_volume:
            continue
        outcomes = _parse_json_field(m.get("outcomes"), [])
        if len(outcomes) != 2:
            continue
        result.append(m)

    log.info(f"Fetched {len(result)} qualifying binary markets (from {len(markets)} total)")
    return result


def fetch_market(market_id: str) -> Optional[dict]:
    """Fetch a single market by ID."""
    try:
        return _get(f"{GAMMA_BASE}/markets/{market_id}")
    except requests.HTTPError as e:
        if e.response.status_code == 404:
            return None
        raise


def get_market_price(market: dict) -> Optional[float]:
    """
    Extract YES probability (first outcome price) from market data.
    Returns float in [0, 1] or None if price is unavailable.
    """
    raw = market.get("outcomePrices")
    prices = _parse_json_field(raw, [])
    if not prices:
        return None
    try:
        return max(0.001, min(0.999, float(prices[0])))
    except (ValueError, TypeError):
        return None


def get_market_metadata_only(market: dict) -> dict:
    """
    Return market metadata with NO price information.
    This is the only input to the thesis generator, enforcing
    independence between thesis and market price.
    """
    return {
        "id": market.get("id", ""),
        "question": market.get("question", ""),
        "description": (market.get("description") or "")[:600],
        "resolution_source": (market.get("resolutionSource") or "")[:200],
        "end_date": market.get("endDate", ""),
        "category": market.get("category", "General"),
        "tags": _parse_json_field(market.get("tags"), []),
        "outcomes": _parse_json_field(market.get("outcomes"), ["Yes", "No"]),
    }


def _parse_json_field(value, default):
    if value is None:
        return default
    if isinstance(value, (list, dict)):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (json.JSONDecodeError, ValueError):
            return default
    return default
