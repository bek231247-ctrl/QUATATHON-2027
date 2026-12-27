"""Export results.csv (transaction_id,risk_score) matching CASE.md §4."""

from __future__ import annotations

import argparse
import csv
import io
from pathlib import Path

from backend.csv_loader import load_sample_csv_bytes, parse_and_validate_csv
from backend.engine_adapter import analyze_transactions
from backend.schemas import ALERT_THRESHOLD, AnalyzeResponse

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RESULTS_PATH = REPO_ROOT / "results.csv"


def format_results_csv(response: AnalyzeResponse) -> str:
    """Format analysis results as CSV with exact header transaction_id,risk_score."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["transaction_id", "risk_score"])
    for tx in response.transactions:
        writer.writerow([tx.transaction_id, int(tx.risk_score)])
    return buffer.getvalue()


def save_results_csv(response: AnalyzeResponse, output_path: Path | None = None) -> Path:
    """Write results.csv (UTF-8 without BOM) to repo root or specified path."""
    target = Path(output_path) if output_path is not None else DEFAULT_RESULTS_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(format_results_csv(response), encoding="utf-8", newline="")
    return target.resolve()


def _cli() -> None:
    parser = argparse.ArgumentParser(
        description="Analyze a transactions CSV and export results.csv (transaction_id,risk_score)."
    )
    parser.add_argument(
        "input_csv",
        nargs="?",
        type=Path,
        default=None,
        help="Path to input CSV (defaults to contract sample, root transactions.csv, or fallback).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_RESULTS_PATH,
        help="Output path for results.csv (default: <repo_root>/results.csv).",
    )
    args = parser.parse_args()

    if args.input_csv is not None:
        raw_bytes = args.input_csv.read_bytes()
        source = str(args.input_csv)
    else:
        raw_bytes, source = load_sample_csv_bytes(REPO_ROOT)

    transactions = parse_and_validate_csv(raw_bytes)
    response = analyze_transactions(transactions)
    saved_path = save_results_csv(response, output_path=args.output)
    flagged = sum(1 for tx in response.transactions if tx.risk_score >= ALERT_THRESHOLD)
    print(
        f"Saved {saved_path} from {source}: "
        f"{len(response.transactions)} rows, {flagged} flagged (risk_score >= {ALERT_THRESHOLD})."
    )


if __name__ == "__main__":
    _cli()
