"""Ethical investigation assistant: optional env-configured LLM + deterministic draft fallback."""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from collections import defaultdict
from typing import Any

from backend.schemas import AccountExplainResponse, AnalyzeResponse, RiskLevel

logger = logging.getLogger(__name__)

ETHICS_DISCLAIMER = (
    "Черновик подсказки для аналитика. Оценка риска не доказывает нарушение — "
    "решение всегда принимает человек."
)

ANONYMIZATION_NOTE = (
    "Передаются только обезличенные идентификаторы счетов/операций и "
    "агрегированные признаки риска (без ФИО, номеров карт и ИИН)."
)

FORBIDDEN_TERMS: tuple[str, ...] = ("винов", "заблок", "преступник", "мошенник")

LEVEL_LABELS_RU: dict[RiskLevel, str] = {
    "low": "низкий",
    "medium": "средний",
    "high": "высокий",
}

DEFAULT_LLM_URL = "https://api.openai.com/v1/chat/completions"
DEFAULT_LLM_MODEL = "gpt-4o-mini"
LLM_TIMEOUT_SECONDS = 12


def _has_forbidden_language(text: str) -> bool:
    lowered = text.lower()
    return any(term in lowered for term in FORBIDDEN_TERMS)


def _format_money(amount: float) -> str:
    return f"{amount:,.0f}".replace(",", " ") + " ₸"


def _collect_account_context(
    response: AnalyzeResponse,
    account_id: str,
) -> dict[str, Any]:
    account = next((a for a in response.accounts if a.account_id == account_id), None)
    if account is None:
        raise KeyError(f"Account '{account_id}' not found")

    txs = [
        tx
        for tx in response.transactions
        if tx.from_account == account_id or tx.to_account == account_id
    ]
    # Sort descending by risk_score, then newest timestamp first.
    txs.sort(key=lambda t: (t.risk_score, t.timestamp), reverse=True)

    in_txs = [t for t in txs if t.to_account == account_id]
    out_txs = [t for t in txs if t.from_account == account_id]
    in_volume = round(sum(t.amount for t in in_txs), 2)
    out_volume = round(sum(t.amount for t in out_txs), 2)

    neighbor_stats: dict[str, tuple[int, float]] = defaultdict(lambda: (0, 0.0))
    for tx in txs:
        other = tx.to_account if tx.from_account == account_id else tx.from_account
        if other == account_id:
            continue
        prev_risk, prev_vol = neighbor_stats[other]
        neighbor_stats[other] = (max(prev_risk, tx.risk_score), prev_vol + tx.amount)

    neighbors = [
        acc
        for acc, _ in sorted(
            neighbor_stats.items(),
            key=lambda kv: (-kv[1][0], -kv[1][1], kv[0]),
        )
    ]

    community = None
    if account.community_id:
        community = next(
            (c for c in response.communities if c.community_id == account.community_id),
            None,
        )

    chain_hints: list[str] = []
    seen_hints: set[str] = set()
    for tx in txs:
        for reason in tx.reasons:
            if reason.code in {"CYCLE_RETURN", "RELAY_CHAIN"} and reason.message not in seen_hints:
                seen_hints.add(reason.message)
                chain_hints.append(reason.message)

    return {
        "account": account,
        "txs": txs,
        "in_count": len(in_txs),
        "out_count": len(out_txs),
        "in_volume": in_volume,
        "out_volume": out_volume,
        "neighbors": neighbors,
        "tx_ids": [t.transaction_id for t in txs],
        "community": community,
        "chain_hints": chain_hints[:3],
    }


def build_deterministic_explanation(
    response: AnalyzeResponse,
    account_id: str,
    analyst_status: str | None = None,
    analyst_note: str | None = None,
) -> AccountExplainResponse:
    """Build a structured, deterministic Russian draft note for an analyst."""
    ctx = _collect_account_context(response, account_id)
    account = ctx["account"]
    neighbors: list[str] = ctx["neighbors"][:8]
    tx_ids: list[str] = ctx["tx_ids"][:8]
    community = ctx["community"]

    lines: list[str] = [
        f"Черновик справки по счёту {account.account_id} (подсказка аналитику)",
        "",
        (
            f"Оценка риска: {account.risk_score}/100 "
            f"(уровень: {LEVEL_LABELS_RU[account.risk_level]})."
        ),
        (
            f"Поток операций: входящих {ctx['in_count']} ({_format_money(ctx['in_volume'])}), "
            f"исходящих {ctx['out_count']} ({_format_money(ctx['out_volume'])})."
        ),
    ]

    if account.reasons:
        lines.append("")
        lines.append("Ключевые причины оценки:")
        for reason in account.reasons[:3]:
            lines.append(f"- {reason.message}")

    if community is not None:
        lines.append("")
        lines.append(
            f"Сообщество на графе: {community.community_id} «{community.label}» "
            f"(счетов: {community.size}, макс. риск: {community.max_risk_score}, "
            f"оборот: {_format_money(community.total_volume)})."
        )

    if ctx["chain_hints"]:
        lines.append("")
        lines.append("Связанные маршруты:")
        for hint in ctx["chain_hints"]:
            lines.append(f"- {hint}")

    if neighbors:
        lines.append("")
        lines.append("Ближайшие контрагенты: " + ", ".join(neighbors) + ".")

    if tx_ids:
        lines.append("Приоритетные ID операций: " + ", ".join(tx_ids) + ".")

    if analyst_status or analyst_note:
        lines.append("")
        if analyst_status:
            lines.append(f"Текущий статус разбора: {analyst_status}.")
        if analyst_note:
            lines.append(f"Заметка аналитика: {analyst_note.strip()}")

    lines.extend(
        [
            "",
            "Рекомендуемые шаги проверки:",
            "- Сверить назначение ключевых переводов и связь с контрагентами.",
            "- Проверить соседние узлы на графе в радиусе 1–2 шагов.",
            "- При необходимости отметить операции для дополнительной проверки.",
            "",
            ETHICS_DISCLAIMER,
        ]
    )

    return AccountExplainResponse(
        account_id=account.account_id,
        is_draft=True,
        source="deterministic_fallback",
        mode="deterministic_fallback",
        features_anonymized=True,
        anonymization_note=ANONYMIZATION_NOTE,
        disclaimer=ETHICS_DISCLAIMER,
        summary="\n".join(lines),
        risk_score=account.risk_score,
        risk_level=account.risk_level,
        reasons=account.reasons[:3],
        neighbors=neighbors,
        transaction_ids=tx_ids,
        community_id=account.community_id,
    )


def _call_llm_if_configured(anonymized_payload: dict[str, Any]) -> str | None:
    """Optionally call an OpenAI-compatible chat completions endpoint using env vars."""
    api_key = (os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or "").strip()
    if not api_key:
        return None

    api_url = (os.getenv("LLM_API_URL") or DEFAULT_LLM_URL).strip()
    model = (os.getenv("LLM_MODEL") or DEFAULT_LLM_MODEL).strip()

    system_prompt = (
        "Ты помощник банковского аналитика. Напиши краткую справку-черновик (5–8 предложений) "
        "на русском языке строго по переданным обезличенным признакам риска. "
        "Обязательно укажи, что это черновик и решение принимает человек. "
        "Не делай выводов о вине и не предлагай блокировки — только шаги проверки."
    )

    body = json.dumps(
        {
            "model": model,
            "temperature": 0.2,
            "max_tokens": 450,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(anonymized_payload, ensure_ascii=False)},
            ],
        },
        ensure_ascii=False,
    ).encode("utf-8")

    request = urllib.request.Request(
        api_url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=LLM_TIMEOUT_SECONDS) as resp:
            raw = resp.read().decode("utf-8")
        data = json.loads(raw)
        content = data["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            return None
        cleaned = content.strip()
        if not cleaned or _has_forbidden_language(cleaned):
            logger.warning("LLM output rejected by ethics/empty guardrail; using fallback.")
            return None
        return cleaned
    except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError) as exc:
        logger.warning("LLM explanation failed; using deterministic fallback: %s", exc)
        return None


def explain_account(
    response: AnalyzeResponse,
    account_id: str,
    analyst_status: str | None = None,
    analyst_note: str | None = None,
) -> AccountExplainResponse:
    """Return an ethical draft explanation via LLM (if configured) or deterministic fallback."""
    base = build_deterministic_explanation(
        response,
        account_id,
        analyst_status=analyst_status,
        analyst_note=analyst_note,
    )

    ctx = _collect_account_context(response, account_id)
    community = ctx["community"]
    anonymized_payload = {
        "account_id": base.account_id,
        "risk_score": base.risk_score,
        "risk_level": base.risk_level,
        "reasons": [r.model_dump() for r in base.reasons],
        "in_count": ctx["in_count"],
        "out_count": ctx["out_count"],
        "in_volume": ctx["in_volume"],
        "out_volume": ctx["out_volume"],
        "neighbors": base.neighbors,
        "transaction_ids": base.transaction_ids,
        "community": (
            {
                "community_id": community.community_id,
                "label": community.label,
                "size": community.size,
                "max_risk_score": community.max_risk_score,
            }
            if community is not None
            else None
        ),
        "chain_hints": ctx["chain_hints"],
    }

    llm_text = _call_llm_if_configured(anonymized_payload)
    if llm_text is not None:
        return base.model_copy(
            update={
                "source": "llm",
                "mode": "llm",
                "features_anonymized": True,
                "anonymization_note": ANONYMIZATION_NOTE,
                "is_draft": True,
                "disclaimer": ETHICS_DISCLAIMER,
                "summary": f"Черновик (ИИ-подсказка аналитику):\n\n{llm_text}\n\n{ETHICS_DISCLAIMER}",
            }
        )

    return base
