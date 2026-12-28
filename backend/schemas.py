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
DemoRole = Literal["analyst", "lead", "auditor"]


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


class CsvDiagnosticsOut(BaseModel):
    detected_schema: Literal["case", "legacy"]
    had_utf8_bom: bool = False
    total_rows_read: int = Field(ge=0)
    duplicate_tx_count: int = Field(default=0, ge=0)
    duplicate_tx_ids: list[str] = Field(default_factory=list)
    normalized_timestamps_count: int = Field(default=0, ge=0)
    default_currency_applied_count: int = Field(default=0, ge=0)
    profile_only_high_risk_count: int = Field(default=0, ge=0)


class AnalyzeResponse(BaseModel):
    job_id: str
    summary: SummaryOut
    transactions: list[TransactionOut]
    accounts: list[AccountOut]
    edges: list[EdgeOut]
    communities: list[CommunityOut] = Field(default_factory=list)
    diagnostics: Optional[CsvDiagnosticsOut] = None


class TimeBucketOut(BaseModel):
    date: str
    tx_count: int = Field(ge=0)
    flagged_count: int = Field(ge=0)
    total_amount: float = Field(ge=0.0)
    max_risk_score: int = Field(ge=0, le=100)


class HourBucketOut(BaseModel):
    hour: int = Field(ge=0, le=23)
    tx_count: int = Field(ge=0)
    flagged_count: int = Field(ge=0)
    total_amount: float = Field(ge=0.0)
    is_night: bool


class CategoryBucketOut(BaseModel):
    key: str
    tx_count: int = Field(ge=0)
    flagged_count: int = Field(ge=0)
    total_amount: float = Field(ge=0.0)
    max_risk_score: int = Field(ge=0, le=100)


class RuleStatOut(BaseModel):
    code: str
    tx_count: int = Field(ge=0)
    flagged_tx_count: int = Field(ge=0)
    max_risk_score: int = Field(ge=0, le=100)
    sample_message: str


class TagStatOut(BaseModel):
    tag: str
    account_count: int = Field(ge=0)
    flagged_account_count: int = Field(ge=0)


class CommunitiesSummaryOut(BaseModel):
    total_communities: int = Field(ge=0)
    cycle_communities: int = Field(ge=0)
    relay_communities: int = Field(ge=0)
    high_risk_communities: int = Field(ge=0)
    accounts_in_communities: int = Field(ge=0)
    items: list[CommunityOut] = Field(default_factory=list)


class JobAnalyticsResponse(BaseModel):
    job_id: str
    ethics_note: str
    summary: SummaryOut
    diagnostics: Optional[CsvDiagnosticsOut] = None
    by_day: list[TimeBucketOut]
    by_hour: list[HourBucketOut]
    by_channel: list[CategoryBucketOut]
    by_city: list[CategoryBucketOut]
    by_rule: list[RuleStatOut]
    by_account_tag: list[TagStatOut]
    communities: CommunitiesSummaryOut


class JobSummaryBrief(BaseModel):
    job_id: str
    total_transactions: int = Field(ge=0)
    flagged_count: int = Field(ge=0)
    max_risk_score: int = Field(ge=0, le=100)
    total_amount: float = Field(ge=0.0)


class ScoreDiffItem(BaseModel):
    transaction_id: str
    base_score: int = Field(ge=0, le=100)
    target_score: int = Field(ge=0, le=100)
    delta: int
    base_level: RiskLevel
    target_level: RiskLevel


class JobCompareResponse(BaseModel):
    base: JobSummaryBrief
    target: JobSummaryBrief
    flagged_delta: int
    max_risk_delta: int
    total_transactions_delta: int
    common_transactions: int = Field(ge=0)
    only_in_base_count: int = Field(ge=0)
    only_in_target_count: int = Field(ge=0)
    changed_scores_count: int = Field(ge=0)
    newly_flagged_ids: list[str] = Field(default_factory=list)
    no_longer_flagged_ids: list[str] = Field(default_factory=list)
    score_diffs: list[ScoreDiffItem] = Field(default_factory=list)


class AuditEventCreate(BaseModel):
    action: str = Field(min_length=1, max_length=120)
    subject_type: Optional[Literal["transaction", "account", "job", "export"]] = None
    subject_id: Optional[str] = Field(default=None, max_length=120)
    job_id: Optional[str] = Field(default=None, max_length=120)
    status: Optional[str] = Field(default=None, max_length=64)
    details: Optional[str] = Field(default=None, max_length=500)


class AuditEventOut(BaseModel):
    event_id: str
    timestamp: str
    role: DemoRole
    action: str
    subject_type: Optional[str] = None
    subject_id: Optional[str] = None
    job_id: Optional[str] = None
    status: Optional[str] = None
    details: Optional[str] = None
    is_draft_log: Literal[True] = True


class AuditLogResponse(BaseModel):
    is_draft_log: Literal[True] = True
    disclaimer: str
    active_role: DemoRole
    total: int = Field(ge=0)
    events: list[AuditEventOut] = Field(default_factory=list)


class AccountExplainRequest(BaseModel):
    account_id: str
    job_id: Optional[str] = None
    analyst_status: Optional[str] = None
    analyst_note: Optional[str] = None


class AccountExplainResponse(BaseModel):
    account_id: str
    is_draft: Literal[True] = True
    source: Literal["llm", "deterministic_fallback"]
    mode: Literal["llm", "deterministic_fallback"] = "deterministic_fallback"
    features_anonymized: Literal[True] = True
    anonymization_note: str = (
        "Передаются только обезличенные идентификаторы счетов/операций и "
        "агрегированные признаки риска (без ФИО, номеров карт и ИИН)."
    )
    disclaimer: str
    summary: str
    risk_score: int = Field(ge=0, le=100)
    risk_level: RiskLevel
    reasons: list[Reason] = Field(default_factory=list)
    neighbors: list[str] = Field(default_factory=list)
    transaction_ids: list[str] = Field(default_factory=list)
    community_id: Optional[str] = None
