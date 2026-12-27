"""Contract schemas and constants aligned with CASE.md and contracts/api.json v0.1.0."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

CONTRACT_VERSION = "0.1.0"

CASE_REQUIRED_COLUMNS: tuple[str, ...] = (
    "transaction_id",
    "timestamp",
    "sender_account",
    "receiver_account",
    "amount",
    "channel",
    "city",
    "sender_account_age_days",
)

LEGACY_REQUIRED_COLUMNS: tuple[str, ...] = (
    "tx_id",
    "timestamp",
    "from_account",
    "to_account",
    "amount",
    "currency",
)

# Kept for backward compatibility with existing imports.
REQUIRED_COLUMNS: tuple[str, ...] = LEGACY_REQUIRED_COLUMNS

OPTIONAL_COLUMNS: tuple[str, ...] = (
    "channel",
    "mcc",
    "description",
    "city",
    "sender_account_age_days",
    "currency",
)

MEDIUM_RISK_THRESHOLD = 40
HIGH_RISK_THRESHOLD = 70
ALERT_THRESHOLD = 70

RiskLevel = Literal["low", "medium", "high"]


class Reason(BaseModel):
    code: str
    severity: RiskLevel
    message: str


class NormalizedTransaction(BaseModel):
    tx_id: str
    transaction_id: str
    timestamp: str
    from_account: str
    to_account: str
    amount: float
    currency: str = "KZT"
    channel: Optional[str] = None
    city: Optional[str] = None
    sender_account_age_days: Optional[int] = None
    mcc: Optional[str] = None
    description: Optional[str] = None


class TransactionOut(BaseModel):
    tx_id: str
    transaction_id: str
    timestamp: str
    from_account: str
    to_account: str
    amount: float
    currency: str
    channel: Optional[str] = None
    city: Optional[str] = None
    sender_account_age_days: Optional[int] = None
    risk_score: int = Field(ge=0, le=100)
    risk_level: RiskLevel
    reasons: list[Reason] = Field(default_factory=list)


class AccountOut(BaseModel):
    account_id: str
    risk_score: int = Field(ge=0, le=100)
    risk_level: RiskLevel
    in_count: int = Field(ge=0)
    out_count: int = Field(ge=0)
    total_volume: float = Field(ge=0.0)
    tags: list[str] = Field(default_factory=list)
    reasons: list[Reason] = Field(default_factory=list)
    community_id: Optional[str] = None


class EdgeOut(BaseModel):
    source: str
    target: str
    tx_count: int = Field(ge=0)
    total_amount: float = Field(ge=0.0)
    risk_score: int = Field(ge=0, le=100)
    is_suspicious: bool


class CommunityOut(BaseModel):
    community_id: str
    label: str
    accounts: list[str]
    size: int = Field(ge=2)
    tx_count: int = Field(ge=0)
    total_volume: float = Field(ge=0.0)
    max_risk_score: int = Field(ge=0, le=100)
    risk_level: RiskLevel
    has_cycle: bool = False
    has_relay: bool = False
    reason_codes: list[str] = Field(default_factory=list)


class SummaryOut(BaseModel):
    total_transactions: int = Field(ge=0)
    flagged_transactions: int = Field(ge=0)
    total_accounts: int = Field(ge=0)
    max_risk_score: int = Field(ge=0, le=100)
    total_amount: float = Field(default=0.0, ge=0.0)


class AnalyzeResponse(BaseModel):
    job_id: str
    summary: SummaryOut
    transactions: list[TransactionOut]
    accounts: list[AccountOut]
    edges: list[EdgeOut]
    communities: list[CommunityOut] = Field(default_factory=list)


class AccountExplainRequest(BaseModel):
    account_id: str
    job_id: Optional[str] = None
    analyst_status: Optional[str] = None
    analyst_note: Optional[str] = None


class AccountExplainResponse(BaseModel):
    account_id: str
    is_draft: Literal[True] = True
    source: Literal["llm", "deterministic_fallback"]
    disclaimer: str
    summary: str
    risk_score: int = Field(ge=0, le=100)
    risk_level: RiskLevel
    reasons: list[Reason] = Field(default_factory=list)
    neighbors: list[str] = Field(default_factory=list)
    transaction_ids: list[str] = Field(default_factory=list)
    community_id: Optional[str] = None
