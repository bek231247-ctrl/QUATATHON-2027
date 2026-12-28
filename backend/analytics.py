"""Analytics summaries and run-comparison helpers for TRACE Lite backend."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from backend.schemas import (
    ALERT_THRESHOLD,
    AnalyzeResponse,
    CategoryBucketOut,
    CommunitiesSummaryOut,
    HourBucketOut,
    JobAnalyticsResponse,
    JobCompareResponse,
    JobSummaryBrief,
    RuleStatOut,
    ScoreDiffItem,
    TagStatOut,
    TimeBucketOut,
)

ANALYTICS_ETHICS_NOTE = (
    "Сводки по городам и каналам носят исключительно описательный характер: "
    "город, канал и возраст счёта не влияют на скор в одиночку и не могут сами по себе "
    "присвоить высокий риск (>= 70)."
)

PROFILE_ONLY_CODES = frozenset({"NEW_ACCOUNT_HIGH_VALUE", "NIGHT_OPERATION"})
BASELINE_REASON_CODES = frozenset({"NORMAL_ACTIVITY", "NORMAL_ACCOUNT_ACTIVITY"})


def _parse_utc(timestamp: str) -> datetime:
    candidate = timestamp[:-1] + "+00:00" if timestamp.endswith("Z") else timestamp
    parsed = datetime.fromisoformat(candidate)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def count_profile_only_warnings(response: AnalyzeResponse) -> int:
    """Count high-risk (>=70) transactions whose reasons contain only profile/night codes."""
    count = 0
    for tx in response.transactions:
        if tx.risk_score < ALERT_THRESHOLD or not tx.reasons:
            continue
        if all(r.code in PROFILE_ONLY_CODES for r in tx.reasons):
            count += 1
    return count


def build_job_summary_brief(response: AnalyzeResponse) -> JobSummaryBrief:
    """Return a compact job summary suitable for run lists and comparisons."""
    return JobSummaryBrief(
        job_id=response.job_id,
        total_transactions=response.summary.total_transactions,
        flagged_count=response.summary.flagged_transactions,
        max_risk_score=response.summary.max_risk_score,
        total_amount=response.summary.total_amount,
    )


def build_job_analytics(response: AnalyzeResponse) -> JobAnalyticsResponse:
    """Aggregate descriptive stats by day, hour, channel, city, rule, tag, and community."""
    by_day_raw: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"tx_count": 0, "flagged_count": 0, "total_amount": 0.0, "max_risk_score": 0}
    )
    by_hour_raw: dict[int, dict[str, Any]] = {
        h: {"tx_count": 0, "flagged_count": 0, "total_amount": 0.0} for h in range(24)
    }
    by_channel_raw: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"tx_count": 0, "flagged_count": 0, "total_amount": 0.0, "max_risk_score": 0}
    )
    by_city_raw: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"tx_count": 0, "flagged_count": 0, "total_amount": 0.0, "max_risk_score": 0}
    )
    by_rule_raw: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"tx_count": 0, "flagged_tx_count": 0, "max_risk_score": 0, "sample_message": ""}
    )

    for tx in response.transactions:
        is_flagged = tx.risk_score >= ALERT_THRESHOLD
        dt = _parse_utc(tx.timestamp)
        day_key = dt.strftime("%Y-%m-%d")

        day = by_day_raw[day_key]
        day["tx_count"] += 1
        day["flagged_count"] += int(is_flagged)
        day["total_amount"] += tx.amount
        if tx.risk_score > day["max_risk_score"]:
            day["max_risk_score"] = tx.risk_score

        hour_bucket = by_hour_raw[dt.hour]
        hour_bucket["tx_count"] += 1
        hour_bucket["flagged_count"] += int(is_flagged)
        hour_bucket["total_amount"] += tx.amount

        channel_key = (tx.channel or "").strip() or "unknown"
        ch = by_channel_raw[channel_key]
        ch["tx_count"] += 1
        ch["flagged_count"] += int(is_flagged)
        ch["total_amount"] += tx.amount
        if tx.risk_score > ch["max_risk_score"]:
            ch["max_risk_score"] = tx.risk_score

        city_key = (tx.city or "").strip() or "unknown"
        ct = by_city_raw[city_key]
        ct["tx_count"] += 1
        ct["flagged_count"] += int(is_flagged)
        ct["total_amount"] += tx.amount
        if tx.risk_score > ct["max_risk_score"]:
            ct["max_risk_score"] = tx.risk_score

        seen_codes: set[str] = set()
        for reason in tx.reasons:
            if reason.code in BASELINE_REASON_CODES or reason.code in seen_codes:
                continue
            seen_codes.add(reason.code)
            stat = by_rule_raw[reason.code]
            stat["tx_count"] += 1
            stat["flagged_tx_count"] += int(is_flagged)
            if tx.risk_score > stat["max_risk_score"]:
                stat["max_risk_score"] = tx.risk_score
            if not stat["sample_message"]:
                stat["sample_message"] = reason.message

    by_tag_raw: dict[str, dict[str, int]] = defaultdict(
        lambda: {"account_count": 0, "flagged_account_count": 0}
    )
    for acc in response.accounts:
        is_flagged_acc = acc.risk_score >= ALERT_THRESHOLD
        for tag in set(acc.tags):
            stat = by_tag_raw[tag]
            stat["account_count"] += 1
            stat["flagged_account_count"] += int(is_flagged_acc)

    by_day = [
        TimeBucketOut(
            date=day_key,
            tx_count=stat["tx_count"],
            flagged_count=stat["flagged_count"],
            total_amount=round(stat["total_amount"], 2),
            max_risk_score=stat["max_risk_score"],
        )
        for day_key, stat in sorted(by_day_raw.items())
    ]

    by_hour = [
        HourBucketOut(
            hour=h,
            tx_count=by_hour_raw[h]["tx_count"],
            flagged_count=by_hour_raw[h]["flagged_count"],
            total_amount=round(by_hour_raw[h]["total_amount"], 2),
            is_night=h <= 5,
        )
        for h in range(24)
    ]

    by_channel = [
        CategoryBucketOut(
            key=key,
            tx_count=stat["tx_count"],
            flagged_count=stat["flagged_count"],
            total_amount=round(stat["total_amount"], 2),
            max_risk_score=stat["max_risk_score"],
        )
        for key, stat in sorted(by_channel_raw.items(), key=lambda kv: (-kv[1]["tx_count"], kv[0]))
    ]

    by_city = [
        CategoryBucketOut(
            key=key,
            tx_count=stat["tx_count"],
            flagged_count=stat["flagged_count"],
            total_amount=round(stat["total_amount"], 2),
            max_risk_score=stat["max_risk_score"],
        )
        for key, stat in sorted(by_city_raw.items(), key=lambda kv: (-kv[1]["tx_count"], kv[0]))
    ]

    by_rule = [
        RuleStatOut(
            code=code,
            tx_count=stat["tx_count"],
            flagged_tx_count=stat["flagged_tx_count"],
            max_risk_score=stat["max_risk_score"],
            sample_message=stat["sample_message"],
        )
        for code, stat in sorted(by_rule_raw.items(), key=lambda kv: (-kv[1]["tx_count"], kv[0]))
    ]

    by_account_tag = [
        TagStatOut(
            tag=tag,
            account_count=stat["account_count"],
            flagged_account_count=stat["flagged_account_count"],
        )
        for tag, stat in sorted(
            by_tag_raw.items(), key=lambda kv: (-kv[1]["account_count"], kv[0])
        )
    ]

    comm_items = response.communities
    communities_summary = CommunitiesSummaryOut(
        total_communities=len(comm_items),
        cycle_communities=sum(1 for c in comm_items if c.has_cycle),
        relay_communities=sum(1 for c in comm_items if c.has_relay),
        high_risk_communities=sum(1 for c in comm_items if c.max_risk_score >= ALERT_THRESHOLD),
        accounts_in_communities=len({acc for c in comm_items for acc in c.accounts}),
        items=comm_items,
    )

    return JobAnalyticsResponse(
        job_id=response.job_id,
        ethics_note=ANALYTICS_ETHICS_NOTE,
        summary=response.summary,
        diagnostics=response.diagnostics,
        by_day=by_day,
        by_hour=by_hour,
        by_channel=by_channel,
        by_city=by_city,
        by_rule=by_rule,
        by_account_tag=by_account_tag,
        communities=communities_summary,
    )


def compare_jobs(base: AnalyzeResponse, target: AnalyzeResponse) -> JobCompareResponse:
    """Compare two analysis runs by flagged count delta and per-transaction score diffs."""
    base_brief = build_job_summary_brief(base)
    target_brief = build_job_summary_brief(target)

    base_map = {tx.transaction_id: tx for tx in base.transactions}
    target_map = {tx.transaction_id: tx for tx in target.transactions}

    common_ids = sorted(set(base_map) & set(target_map))
    only_in_base_count = len(set(base_map) - set(target_map))
    only_in_target_count = len(set(target_map) - set(base_map))

    newly_flagged: list[str] = []
    no_longer_flagged: list[str] = []
    score_diffs: list[ScoreDiffItem] = []

    for tx_id in common_ids:
        b_tx = base_map[tx_id]
        t_tx = target_map[tx_id]
        if b_tx.risk_score != t_tx.risk_score:
            score_diffs.append(
                ScoreDiffItem(
                    transaction_id=tx_id,
                    base_score=b_tx.risk_score,
                    target_score=t_tx.risk_score,
                    delta=t_tx.risk_score - b_tx.risk_score,
                    base_level=b_tx.risk_level,
                    target_level=t_tx.risk_level,
                )
            )
        b_flag = b_tx.risk_score >= ALERT_THRESHOLD
        t_flag = t_tx.risk_score >= ALERT_THRESHOLD
        if not b_flag and t_flag:
            newly_flagged.append(tx_id)
        elif b_flag and not t_flag:
            no_longer_flagged.append(tx_id)

    score_diffs.sort(key=lambda d: (-abs(d.delta), d.transaction_id))

    return JobCompareResponse(
        base=base_brief,
        target=target_brief,
        flagged_delta=target_brief.flagged_count - base_brief.flagged_count,
        max_risk_delta=target_brief.max_risk_score - base_brief.max_risk_score,
        total_transactions_delta=target_brief.total_transactions - base_brief.total_transactions,
        common_transactions=len(common_ids),
        only_in_base_count=only_in_base_count,
        only_in_target_count=only_in_target_count,
        changed_scores_count=len(score_diffs),
        newly_flagged_ids=newly_flagged,
        no_longer_flagged_ids=no_longer_flagged,
        score_diffs=score_diffs,
    )
