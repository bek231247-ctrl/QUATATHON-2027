"""Contract schemas and constants matching contracts/api.json v0.1.0."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

CONTRACT_VERSION = "0.1.0"

REQUIRED_COLUMNS: tuple[str, ...] = (
    "tx_id",
    "timestamp",
    "from_account",
    "to_account",
    "amount",
    "currency",
)

OPTIONAL_COLUMNS: tuple[str, ...] = (
    "channel",
    "mcc",
    "description",
)

MEDIUM_RISK_THRESHOLD = 0.4
HIGH_RISK_THRESHOLD = 0.7

RiskLevel = Literal["low", "medium", "high"]


class Reason(BaseModel):
    code: str
    severity: RiskLevel
    message: str


class NormalizedTransaction(BaseModel):
    tx_id: str
    timestamp: str
    from_account: str
    to_account: str
    amount: float
    currency: str
    channel: Optional[str] = None
    mcc: Optional[str] = None
    description: Optional[str] = None


class TransactionOut(BaseModel):
    tx_id: str
    timestamp: str
    from_account: str
    to_account: str
    amount: float
    currency: str
    risk_score: float = Field(ge=0.0, le=1.0)
    risk_level: RiskLevel
    reasons: list[Reason] = Field(default_factory=list)


class AccountOut(BaseModel):
    account_id: str
    risk_score: float = Field(ge=0.0, le=1.0)
    in_count: int = Field(ge=0)
    out_count: int = Field(ge=0)
    total_volume: float = Field(ge=0.0)
    tags: list[str] = Field(default_factory=list)


class EdgeOut(BaseModel):
    source: str
    target: str
    tx_count: int = Field(ge=0)
    total_amount: float = Field(ge=0.0)
    risk_score: float = Field(ge=0.0, le=1.0)
    is_suspicious: bool


class SummaryOut(BaseModel):
    total_transactions: int = Field(ge=0)
    flagged_transactions: int = Field(ge=0)
    total_accounts: int = Field(ge=0)
    max_risk_score: float = Field(ge=0.0, le=1.0)


class AnalyzeResponse(BaseModel):
    job_id: str
    summary: SummaryOut
    transactions: list[TransactionOut]
    accounts: list[AccountOut]
    edges: list[EdgeOut]
