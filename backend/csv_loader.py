"""CSV parsing, validation, normalization, and stdlib multipart extraction."""

from __future__ import annotations

import csv
import io
import math
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from pathlib import Path
from typing import Any

from backend.sample_data import FALLBACK_SAMPLE_CSV
from backend.schemas import (
    CASE_REQUIRED_COLUMNS,
    CsvDiagnosticsOut,
    LEGACY_REQUIRED_COLUMNS,
    NormalizedTransaction,
)

MAX_ROW_ERRORS = 20

CASE_MARKER_COLUMNS = frozenset(
    {"transaction_id", "sender_account", "receiver_account", "city", "sender_account_age_days"}
)
LEGACY_MARKER_COLUMNS = frozenset({"tx_id", "from_account", "to_account", "currency"})


class CSVValidationError(ValueError):
    """Structured validation error mapped to HTTP 400."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


def extract_multipart_file(body: bytes, content_type: str, field_name: str = "file") -> bytes:
    """Extract a single uploaded file from a multipart/form-data body using stdlib."""
    if not body:
        raise CSVValidationError("Multipart request body is empty.")

    try:
        header = (
            f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1")
        )
    except UnicodeEncodeError as exc:
        raise CSVValidationError("Invalid Content-Type header encoding.") from exc

    message = BytesParser(policy=policy.default).parsebytes(header + body)
    if not message.is_multipart():
        raise CSVValidationError("Request body is not valid multipart/form-data.")

    for part in message.iter_parts():
        if part.get_param("name", header="content-disposition") == field_name:
            payload = part.get_payload(decode=True)
            if payload is None:
                raw_content = part.get_content()
                if isinstance(raw_content, bytes):
                    payload = raw_content
                elif isinstance(raw_content, str):
                    payload = raw_content.encode("utf-8")
            if not payload:
                raise CSVValidationError(f"Uploaded file in field '{field_name}' is empty.")
            return payload

    raise CSVValidationError(
        f"Missing required multipart file field '{field_name}'.",
        details={"expected_field": field_name},
    )


def load_sample_csv_bytes(repo_root: Path) -> tuple[bytes, str]:
    """Load official root transactions.csv, contract sample, or built-in CASE.md fallback."""
    demo_sample = repo_root / "transactions.csv"
    if demo_sample.is_file():
        return demo_sample.read_bytes(), "transactions.csv"

    contract_sample = repo_root / "contracts" / "sample_transactions.csv"
    if contract_sample.is_file():
        return contract_sample.read_bytes(), "contracts/sample_transactions.csv"

    return FALLBACK_SAMPLE_CSV.encode("utf-8"), "backend/sample_data.py"


def _normalize_timestamp(raw_value: str) -> str:
    value = raw_value.strip()
    if not value:
        raise ValueError("timestamp is empty")
    candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(candidate)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    else:
        parsed = parsed.astimezone(timezone.utc)
    return parsed.strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


def _parse_non_negative_int(raw_value: str, field_name: str) -> int:
    value = raw_value.strip()
    if not value:
        raise ValueError(f"{field_name} is required")
    if value.startswith("-"):
        raise ValueError(f"{field_name} must be a non-negative integer (got {value!r})")
    if not value.isdigit():
        raise ValueError(f"{field_name} must be a non-negative integer (got {value!r})")
    return int(value)


def _detect_schema(header_set: set[str]) -> tuple[str, tuple[str, ...]]:
    if header_set & CASE_MARKER_COLUMNS:
        return "case", CASE_REQUIRED_COLUMNS
    if header_set & LEGACY_MARKER_COLUMNS:
        return "legacy", LEGACY_REQUIRED_COLUMNS
    return "case", CASE_REQUIRED_COLUMNS


def parse_and_validate_csv(raw_bytes: bytes) -> list[NormalizedTransaction]:
    """Decode, validate headers and rows (CASE.md or legacy schema), and normalize."""
    transactions, _diagnostics = parse_and_validate_csv_with_diagnostics(raw_bytes)
    return transactions


def parse_and_validate_csv_with_diagnostics(
    raw_bytes: bytes,
) -> tuple[list[NormalizedTransaction], CsvDiagnosticsOut]:
    """Parse/validate CSV and return deterministic normalization & quality diagnostics."""
    if not raw_bytes:
        raise CSVValidationError("CSV file is empty.")

    had_utf8_bom = raw_bytes.startswith(b"\xef\xbb\xbf")

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CSVValidationError("CSV file must be UTF-8 encoded.") from exc

    if not text.strip():
        raise CSVValidationError("CSV file is empty.")

    reader = csv.DictReader(io.StringIO(text, newline=""))
    if not reader.fieldnames:
        raise CSVValidationError("CSV file is missing a header row.")

    normalized_headers = [h.strip() if h is not None else "" for h in reader.fieldnames]
    reader.fieldnames = normalized_headers

    header_set = {h for h in normalized_headers if h}
    schema_format, required_columns = _detect_schema(header_set)
    missing_columns = [col for col in required_columns if col not in header_set]
    if missing_columns:
        raise CSVValidationError(
            f"Missing required CSV columns: {', '.join(missing_columns)}.",
            details={
                "missing_columns": missing_columns,
                "required_columns": list(required_columns),
                "found_columns": [h for h in normalized_headers if h],
                "detected_schema": schema_format,
            },
        )

    transactions: list[NormalizedTransaction] = []
    row_errors: list[dict[str, Any]] = []
    seen_tx_ids: set[str] = set()
    duplicate_tx_ids: set[str] = set()
    duplicate_tx_count = 0
    normalized_timestamps_count = 0
    default_currency_applied_count = 0
    total_rows_read = 0

    for row_number, row in enumerate(reader, start=2):
        values_for_check = [
            v for k, v in row.items() if k is not None and isinstance(v, str)
        ]
        if all(not v.strip() for v in values_for_check):
            continue

        total_rows_read += 1
        row_issues: list[str] = []

        tx_id = (row.get("transaction_id") or row.get("tx_id") or "").strip()
        if not tx_id:
            row_issues.append(
                "transaction_id is required" if schema_format == "case" else "tx_id is required"
            )

        from_account = (row.get("sender_account") or row.get("from_account") or "").strip()
        if not from_account:
            row_issues.append(
                "sender_account is required"
                if schema_format == "case"
                else "from_account is required"
            )

        to_account = (row.get("receiver_account") or row.get("to_account") or "").strip()
        if not to_account:
            row_issues.append(
                "receiver_account is required"
                if schema_format == "case"
                else "to_account is required"
            )

        raw_currency = (row.get("currency") or "").strip().upper()
        used_default_currency = False
        if schema_format == "case":
            if raw_currency:
                currency = raw_currency
            else:
                currency = "KZT"
                used_default_currency = True
        else:
            currency = raw_currency
            if not currency:
                row_issues.append("currency is required")

        raw_amount = (row.get("amount") or "").strip()
        amount = 0.0
        try:
            amount = float(raw_amount)
            if not math.isfinite(amount) or amount < 0:
                row_issues.append(
                    f"amount must be a finite non-negative number (got {raw_amount!r})"
                )
        except ValueError:
            row_issues.append(f"amount is not a valid number (got {raw_amount!r})")

        raw_timestamp = row.get("timestamp") or ""
        timestamp = ""
        try:
            timestamp = _normalize_timestamp(raw_timestamp)
        except ValueError:
            row_issues.append(f"timestamp is not valid ISO-8601 (got {raw_timestamp.strip()!r})")

        channel = _clean_optional(row.get("channel"))
        city = _clean_optional(row.get("city"))
        raw_age = (row.get("sender_account_age_days") or "").strip()
        sender_account_age_days: int | None = None

        if schema_format == "case":
            if not channel:
                row_issues.append("channel is required")
            if not city:
                row_issues.append("city is required")
            try:
                sender_account_age_days = _parse_non_negative_int(
                    raw_age, "sender_account_age_days"
                )
            except ValueError as exc:
                row_issues.append(str(exc))
        elif raw_age:
            try:
                sender_account_age_days = _parse_non_negative_int(
                    raw_age, "sender_account_age_days"
                )
            except ValueError as exc:
                row_issues.append(str(exc))

        if row_issues:
            if len(row_errors) < MAX_ROW_ERRORS:
                row_errors.append({"row": row_number, "errors": row_issues})
            continue

        if tx_id in seen_tx_ids:
            duplicate_tx_count += 1
            duplicate_tx_ids.add(tx_id)
        else:
            seen_tx_ids.add(tx_id)

        if raw_timestamp.strip() != timestamp:
            normalized_timestamps_count += 1

        if used_default_currency:
            default_currency_applied_count += 1

        transactions.append(
            NormalizedTransaction(
                tx_id=tx_id,
                transaction_id=tx_id,
                timestamp=timestamp,
                from_account=from_account,
                to_account=to_account,
                amount=amount,
                currency=currency,
                channel=channel,
                city=city,
                sender_account_age_days=sender_account_age_days,
                mcc=_clean_optional(row.get("mcc")),
                description=_clean_optional(row.get("description")),
            )
        )

    if row_errors:
        raise CSVValidationError(
            "CSV contains invalid transaction rows.",
            details={"row_errors": row_errors},
        )

    if not transactions:
        raise CSVValidationError("CSV contains no transaction rows.")

    diagnostics = CsvDiagnosticsOut(
        detected_schema=schema_format,  # type: ignore[arg-type]
        had_utf8_bom=had_utf8_bom,
        total_rows_read=total_rows_read,
        duplicate_tx_count=duplicate_tx_count,
        duplicate_tx_ids=sorted(duplicate_tx_ids)[:20],
        normalized_timestamps_count=normalized_timestamps_count,
        default_currency_applied_count=default_currency_applied_count,
    )
    return transactions, diagnostics
