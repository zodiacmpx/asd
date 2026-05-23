"""
Main scan orchestrator.

Full scan cadence : every SCAN_INTERVAL_HOURS (default 4h)
Price watch cadence: every PRICE_CHECK_INTERVAL_MIN (default 30min)
  → re-evaluates any tracked candidate that moved >10% since last check
"""

import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from . import api, thesis, edge as edge_mod, filters, tracker, alerts

log = logging.getLogger(__name__)

PRICE_MOVEMENT_TRIGGER = 0.10   # 10% absolute move triggers re-evaluation
PRICE_CHECK_INTERVAL_SEC = 30 * 60  # 30 minutes


class PolymarketScanner:
    def __init__(
        self,
        scan_interval_hours: int = 4,
        min_volume: float = 10_000,
    ):
        self.scan_interval_hours = scan_interval_hours
        self.min_volume = min_volume
        # market_id → last known YES price
        self._last_prices: dict[str, float] = {}
        # market_ids currently tracked as edge candidates
        self._candidates: set[str] = set()

    # ------------------------------------------------------------------ #
    # Public API                                                           #
    # ------------------------------------------------------------------ #

    def run_forever(self):
        """
        Continuous loop:
          - Full scan at startup and every scan_interval_hours.
          - Price check every 30 minutes for tracked candidates.
        """
        log.info(
            f"Polymarket Edge Scanner starting — "
            f"full scan every {self.scan_interval_hours}h, "
            f"price watch every {PRICE_CHECK_INTERVAL_SEC // 60}min"
        )
        Path("data").mkdir(exist_ok=True)

        last_full_scan = 0.0

        while True:
            now = time.time()

            if now - last_full_scan >= self.scan_interval_hours * 3600:
                self.run_scan(trigger="scheduled")
                last_full_scan = now

            self._check_price_movements()

            log.info(f"Sleeping {PRICE_CHECK_INTERVAL_SEC // 60}min until next price check")
            time.sleep(PRICE_CHECK_INTERVAL_SEC)

    def run_scan(self, trigger: str = "scheduled") -> list[dict]:
        """
        Full scan: fetch all active markets, evaluate each for edge.
        Returns list of candidate result dicts (edge >= 15pp).
        """
        log.info(f"[{trigger.upper()}] Starting full market scan")
        start = time.time()

        try:
            markets = api.fetch_active_markets(limit=300, min_volume=self.min_volume)
        except Exception as e:
            log.error(f"Failed to fetch markets: {e}")
            return []

        new_candidates: set[str] = set()
        results: list[dict] = []

        for market in markets:
            result = self._evaluate_market(market, trigger)
            if result:
                results.append(result)
                new_candidates.add(market["id"])

        self._candidates = new_candidates
        elapsed = time.time() - start
        alert_count = sum(1 for r in results if r.get("is_alert"))
        log.info(
            f"Scan done in {elapsed:.1f}s — "
            f"{len(results)} candidates, {alert_count} alerts fired"
        )
        return results

    # ------------------------------------------------------------------ #
    # Internal                                                             #
    # ------------------------------------------------------------------ #

    def _evaluate_market(self, market: dict, trigger: str) -> Optional[dict]:
        """
        Evaluate one market:
          1. Get price (update tracker)
          2. Generate thesis from metadata ONLY (no price)
          3. Calculate edge
          4. Apply risk filters
          5. Log to tracker
          6. Fire alert if conditions met
        Returns result dict if edge >= 15pp, else None.
        """
        market_id = market.get("id")
        if not market_id:
            return None

        # Step 1: price
        current_price = api.get_market_price(market)
        if current_price is None:
            return None
        self._last_prices[market_id] = current_price
        market["_current_price"] = current_price  # for risk filters only

        # Step 2: thesis — receives metadata with NO price
        metadata = api.get_market_metadata_only(market)
        log.debug(f"Thesis: {metadata['question'][:60]!r}")
        market_thesis = thesis.generate_thesis(metadata)

        # Step 3: edge
        edge_result = edge_mod.calculate_edge(
            market_id=market_id,
            question=metadata["question"],
            thesis=market_thesis,
            market_price=current_price,
        )

        if not edge_result.is_candidate:
            return None  # |edge| < 15pp — not interesting

        # Step 4: risk filters
        risk_result = filters.apply_risk_filters(market, market_thesis)

        # Step 5: log prediction
        tracker.log_prediction(
            market_id=market_id,
            question=metadata["question"],
            thesis_prob=edge_result.thesis_probability,
            market_price=edge_result.market_price,
            edge_pp=edge_result.edge_pp,
            confidence=edge_result.confidence,
            direction=edge_result.direction,
            risk_result=risk_result,
            thesis=market_thesis,
            trigger=trigger,
        )

        # Step 6: alert if |edge| >= 20pp AND confidence high AND filters clean
        is_full_alert = edge_result.is_alert and risk_result.passed

        if is_full_alert:
            alert_text = alerts.save_alert(
                edge_result=edge_result,
                thesis=market_thesis,
                risk_result=risk_result,
                market=market,
                trigger=trigger,
            )
            print(alert_text, flush=True)
        else:
            log.info(
                f"Candidate: {edge_result.question[:55]!r} "
                f"edge={edge_result.edge_pp:+.1f}pp "
                f"conf={edge_result.confidence} "
                f"risk={'OK' if risk_result.passed else 'FAIL'}"
            )

        return {
            "market_id": market_id,
            "question": metadata["question"],
            "edge_pp": edge_result.edge_pp,
            "direction": edge_result.direction,
            "confidence": edge_result.confidence,
            "risk_passed": risk_result.passed,
            "is_candidate": True,
            "is_alert": is_full_alert,
        }

    def _check_price_movements(self):
        """Re-evaluate candidates that moved more than 10% since last scan."""
        if not self._candidates:
            return
        log.info(f"Price check for {len(self._candidates)} tracked candidates")

        for market_id in list(self._candidates):
            try:
                market = api.fetch_market(market_id)
                if not market:
                    self._candidates.discard(market_id)
                    continue

                current_price = api.get_market_price(market)
                if current_price is None:
                    continue

                last_price = self._last_prices.get(market_id)
                if last_price is None or last_price == 0:
                    self._last_prices[market_id] = current_price
                    continue

                movement = abs(current_price - last_price) / last_price
                if movement >= PRICE_MOVEMENT_TRIGGER:
                    log.info(
                        f"Price moved {movement:.1%} on {market_id} — re-evaluating"
                    )
                    self._last_prices[market_id] = current_price
                    self._evaluate_market(market, trigger="price_movement")

            except Exception as e:
                log.warning(f"Price check error for {market_id}: {e}")
