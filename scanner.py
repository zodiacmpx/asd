#!/usr/bin/env python3
"""
Polymarket Edge Scanner — entry point.

Commands:
  python scanner.py run      Run continuous scanner (default)
  python scanner.py scan     Single scan then exit
  python scanner.py stats    Show Brier calibration stats
  python scanner.py resolve  Mark a market as resolved (for Brier tracking)

Environment variables:
  ANTHROPIC_API_KEY   Required for Claude-powered thesis generation
  THESIS_MODEL        Override model (default: claude-sonnet-4-6)
  MIN_VOLUME          Minimum market volume in USD (default: 10000)
  SCAN_INTERVAL_HOURS Hours between full scans (default: 4)
"""

import argparse
import logging
import os
import sys
from pathlib import Path

Path("data").mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("data/scanner.log"),
    ],
)
log = logging.getLogger("scanner")


def cmd_run(args):
    from polymarket_scanner.scheduler import PolymarketScanner
    scanner = PolymarketScanner(
        scan_interval_hours=args.scan_interval,
        min_volume=args.min_volume,
    )
    scanner.run_forever()


def cmd_scan(args):
    from polymarket_scanner.scheduler import PolymarketScanner
    scanner = PolymarketScanner(
        scan_interval_hours=args.scan_interval,
        min_volume=args.min_volume,
    )
    results = scanner.run_scan(trigger="manual")
    candidates = [r for r in results if r.get("is_candidate")]
    alert_count = sum(1 for r in candidates if r.get("is_alert"))

    print(f"\n{'='*50}")
    print(f"Scan complete: {len(candidates)} candidates, {alert_count} full alerts")

    if candidates:
        print("\nCandidates (|edge| >= 15pp):")
        for r in sorted(candidates, key=lambda x: abs(x["edge_pp"]), reverse=True):
            alert_marker = " *** ALERT ***" if r.get("is_alert") else ""
            risk_marker = "" if r.get("risk_passed") else " [risk fail]"
            print(
                f"  {r['edge_pp']:+6.1f}pp {r['direction']:3s} "
                f"conf={r['confidence']:6s} "
                f"{r['question'][:55]}{risk_marker}{alert_marker}"
            )
    print(f"{'='*50}")


def cmd_stats(args):
    from polymarket_scanner import tracker
    stats = tracker.get_calibration_stats()

    print("\n=== Brier Score Calibration ===")
    print(f"Total predictions : {stats['total_predictions']}")
    print(f"Resolved          : {stats['resolved']}")

    if stats["mean_brier_score"] is not None:
        print(f"Mean Brier score  : {stats['mean_brier_score']:.4f}")
        print("  (0.000=perfect, 0.250=coin-flip baseline, 1.000=worst)")
        print()
        print("By confidence:")
        for conf, data in stats.get("by_confidence", {}).items():
            if data["count"] > 0:
                print(f"  {conf:6s}: n={data['count']:3d}  mean={data['mean_brier']:.4f}")
        print()
        print("By direction:")
        for direction, data in stats.get("by_direction", {}).items():
            if data["count"] > 0:
                print(f"  {direction:3s}: n={data['count']:3d}  mean={data['mean_brier']:.4f}")
    else:
        print("No resolved predictions yet — run the scanner and wait for markets to close.")

    open_preds = tracker.list_open_predictions()
    print(f"\nOpen (unresolved) predictions: {len(open_preds)}")


def cmd_resolve(args):
    from polymarket_scanner import tracker
    outcome_val = args.outcome.strip().lower()
    if outcome_val in ("yes", "1", "true"):
        outcome = True
    elif outcome_val in ("no", "0", "false"):
        outcome = False
    else:
        print(f"Unknown outcome '{args.outcome}'. Use: yes/no or 1/0")
        sys.exit(1)

    updated = tracker.update_resolution(args.market_id, outcome)
    print(f"Updated {updated} prediction record(s) for market {args.market_id} (outcome={outcome})")


def main():
    parser = argparse.ArgumentParser(
        description="Polymarket Edge Scanner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--min-volume", type=float,
        default=float(os.environ.get("MIN_VOLUME", "10000")),
        help="Minimum market volume USD (default: 10000)",
    )
    parser.add_argument(
        "--scan-interval", type=int,
        default=int(os.environ.get("SCAN_INTERVAL_HOURS", "4")),
        help="Hours between full scans (default: 4)",
    )

    sub = parser.add_subparsers(dest="command")

    sub.add_parser("run", help="Run continuous scanner (default)")
    sub.add_parser("scan", help="Single scan then exit")
    sub.add_parser("stats", help="Show Brier calibration stats")

    resolve_p = sub.add_parser("resolve", help="Mark a market resolved for Brier tracking")
    resolve_p.add_argument("market_id", help="Polymarket market ID")
    resolve_p.add_argument("outcome", help="yes/no or 1/0")

    args = parser.parse_args()

    if not args.command or args.command == "run":
        cmd_run(args)
    elif args.command == "scan":
        cmd_scan(args)
    elif args.command == "stats":
        cmd_stats(args)
    elif args.command == "resolve":
        cmd_resolve(args)


if __name__ == "__main__":
    main()
