"""Unit and integration tests for TRACE Lite backend (CASE.md + v0.1.0 compatibility)."""

from __future__ import annotations

import csv
import io
from pathlib import Path

from fastapi.testclient import TestClient

from backend import engine_adapter, main as main_module
from backend.main import app
from backend.results_exporter import save_results_csv
from backend.schemas import ALERT_THRESHOLD, AnalyzeResponse, CONTRACT_VERSION

client = TestClient(app)


def _expected_level(score: int) -> str:
    if score >= 70:
        return "high"
    if score >= 40:
        return "medium"
    return "low"


def test_health_endpoint() -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["version"] == CONTRACT_VERSION
    assert data["risk_scale"] == "0-100"
    assert data["alert_threshold"] == ALERT_THRESHOLD == 70
    assert isinstance(data["fraud_engine_connected"], bool)
    assert isinstance(data["sample_file_present"], bool)


def test_analyze_use_sample_case_scale_reasons_and_determinism() -> None:
    resp1 = client.post("/api/analyze", json={"use_sample": True})
    resp2 = client.post("/api/analyze", json={"use_sample": True})

    assert resp1.status_code == 200
    assert resp2.status_code == 200
    assert resp1.json() == resp2.json()

    body = resp1.json()
    parsed = AnalyzeResponse.model_validate(body)
    assert parsed.job_id.startswith("job_")
    assert parsed.summary.total_transactions == len(parsed.transactions) > 0
    assert parsed.summary.total_accounts == len(parsed.accounts) > 0
    assert len(parsed.edges) > 0
    assert parsed.summary.total_amount == round(
        sum(tx.amount for tx in parsed.transactions), 2
    )
    assert parsed.summary.flagged_transactions == sum(
        1 for tx in parsed.transactions if tx.risk_score >= ALERT_THRESHOLD
    )
    assert parsed.summary.max_risk_score == max(
        tx.risk_score for tx in parsed.transactions
    )
    assert {"job_id", "summary", "transactions", "accounts", "edges"}.issubset(body.keys())
    assert isinstance(body.get("communities"), list)
    assert set(body["summary"].keys()) == {
        "total_transactions",
        "flagged_transactions",
        "total_accounts",
        "max_risk_score",
        "total_amount",
    }

    for tx in parsed.transactions:
        assert isinstance(tx.risk_score, int)
        assert 0 <= tx.risk_score <= 100
        assert tx.risk_level == _expected_level(tx.risk_score)
        assert 1 <= len(tx.reasons) <= 3
        assert tx.tx_id == tx.transaction_id
        assert tx.timestamp.endswith("Z")
        for reason in tx.reasons:
            assert reason.code
            assert reason.message
            assert reason.severity in {"low", "medium", "high"}

    for acc in parsed.accounts:
        assert isinstance(acc.risk_score, int)
        assert 0 <= acc.risk_score <= 100
        assert acc.risk_level == _expected_level(acc.risk_score)
        assert 1 <= len(acc.reasons) <= 3
        assert acc.in_count >= 0
        assert acc.out_count >= 0
        assert acc.total_volume >= 0.0

    for edge in parsed.edges:
        assert isinstance(edge.risk_score, int)
        assert 0 <= edge.risk_score <= 100
        assert edge.tx_count > 0
        assert edge.total_amount >= 0.0
        assert edge.is_suspicious == (edge.risk_score >= ALERT_THRESHOLD)


def test_analyze_legacy_csv_upload_with_bom_spaces_and_aggregates() -> None:
    csv_content = (
        "\ufeff tx_id , timestamp , from_account , to_account , amount , currency , channel , mcc , description \n"
        "t1,2026-12-27T10:00:00+05:00,A1,A2,100.50,kzt,mobile,4829,first\n"
        "t2,2026-12-27T10:05:00Z,A1,A2,200.00,KZT,web,,second\n"
        "t3,2026-12-27T10:10:00Z,A2,A3,50.25,KZT,,,\n"
        "\n"
    ).encode("utf-8")

    resp = client.post(
        "/api/analyze",
        files={"file": ("txns.csv", csv_content, "text/csv")},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["summary"]["total_transactions"] == 3
    assert data["summary"]["total_accounts"] == 3
    assert data["summary"]["total_amount"] == 350.75
    assert data["transactions"][0]["timestamp"] == "2026-12-27T05:00:00Z"
    assert data["transactions"][0]["currency"] == "KZT"
    assert data["transactions"][0]["tx_id"] == data["transactions"][0]["transaction_id"] == "t1"

    accounts = {a["account_id"]: a for a in data["accounts"]}
    assert accounts["A1"]["out_count"] == 2
    assert accounts["A1"]["in_count"] == 0
    assert accounts["A1"]["total_volume"] == 300.5
    assert 1 <= len(accounts["A1"]["reasons"]) <= 3

    assert accounts["A2"]["in_count"] == 2
    assert accounts["A2"]["out_count"] == 1
    assert accounts["A2"]["total_volume"] == 350.75
    assert "pass_through" in accounts["A2"]["tags"]

    assert accounts["A3"]["in_count"] == 1
    assert accounts["A3"]["out_count"] == 0
    assert accounts["A3"]["total_volume"] == 50.25

    edges = {(e["source"], e["target"]): e for e in data["edges"]}
    assert edges[("A1", "A2")]["tx_count"] == 2
    assert edges[("A1", "A2")]["total_amount"] == 300.5
    assert edges[("A2", "A3")]["tx_count"] == 1
    assert edges[("A2", "A3")]["total_amount"] == 50.25

    expected_max = max(tx["risk_score"] for tx in data["transactions"])
    assert data["summary"]["max_risk_score"] == expected_max


def test_analyze_case_csv_upload_rules_and_ethics() -> None:
    csv_content = (
        "transaction_id,timestamp,sender_account,receiver_account,amount,channel,city,sender_account_age_days\n"
        "T000001,2026-11-14 03:12:45,ACC0001,ACC0002,49900,mobile,Актобе,10\n"
        "T000002,2026-11-14 03:20:00,ACC0001,ACC0002,49800,mobile,Актобе,10\n"
        "T000003,2026-11-14 03:30:00,ACC0001,ACC0002,49700,mobile,Актобе,10\n"
        "T000004,2026-11-14 03:45:00,ACC0002,ACC0003,49500,web,Астана,5\n"
        "T000005,2026-11-14 14:00:00,ACC0009,ACC0010,2500,mobile,Актобе,2\n"
    ).encode("utf-8")

    resp = client.post(
        "/api/analyze",
        files={"file": ("transactions.csv", csv_content, "text/csv")},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["summary"]["total_transactions"] == 5
    tx_by_id = {tx["transaction_id"]: tx for tx in data["transactions"]}

    # Structuring + burst + night + young account high value -> high risk >= 70
    assert tx_by_id["T000001"]["risk_score"] >= 70
    assert tx_by_id["T000001"]["risk_level"] == "high"
    assert tx_by_id["T000001"]["currency"] == "KZT"
    assert tx_by_id["T000001"]["city"] == "Актобе"
    assert tx_by_id["T000001"]["channel"] == "mobile"
    assert tx_by_id["T000001"]["sender_account_age_days"] == 10
    assert 1 <= len(tx_by_id["T000001"]["reasons"]) <= 3

    # Pass-through transit + structuring + night -> high risk >= 70
    assert tx_by_id["T000004"]["risk_score"] >= 70
    assert any(r["code"] == "PASS_THROUGH_TRANSIT" for r in tx_by_id["T000004"]["reasons"])

    # Ethics check: young account + city + channel on a small daytime transfer must NOT be high risk
    assert tx_by_id["T000005"]["risk_score"] < 40
    assert tx_by_id["T000005"]["risk_level"] == "low"
    assert 1 <= len(tx_by_id["T000005"]["reasons"]) <= 3


def test_missing_required_columns_legacy_and_case_return_400() -> None:
    legacy_csv = b"tx_id,timestamp,from_account,amount\nt1,2026-12-27T10:00:00Z,A1,100\n"
    resp_legacy = client.post(
        "/api/analyze",
        files={"file": ("bad_legacy.csv", legacy_csv, "text/csv")},
    )
    assert resp_legacy.status_code == 400
    detail_legacy = resp_legacy.json()["detail"]
    assert detail_legacy["missing_columns"] == ["to_account", "currency"]
    assert detail_legacy["detected_schema"] == "legacy"

    case_csv = b"transaction_id,timestamp,sender_account,amount\nT1,2026-11-14 10:00:00,ACC1,100\n"
    resp_case = client.post(
        "/api/analyze",
        files={"file": ("bad_case.csv", case_csv, "text/csv")},
    )
    assert resp_case.status_code == 400
    detail_case = resp_case.json()["detail"]
    assert detail_case["detected_schema"] == "case"
    assert detail_case["missing_columns"] == [
        "receiver_account",
        "channel",
        "city",
        "sender_account_age_days",
    ]


def test_invalid_sender_account_age_days_returns_400() -> None:
    csv_content = (
        "transaction_id,timestamp,sender_account,receiver_account,amount,channel,city,sender_account_age_days\n"
        "T1,2026-11-14 10:00:00,A1,A2,1000,mobile,Алматы,-3\n"
        "T2,2026-11-14 10:05:00,A1,A2,1000,mobile,Алматы,1.5\n"
        "T3,2026-11-14 10:10:00,A1,A2,1000,mobile,Алматы,abc\n"
    ).encode("utf-8")
    resp = client.post(
        "/api/analyze",
        files={"file": ("bad_age.csv", csv_content, "text/csv")},
    )
    assert resp.status_code == 400
    assert len(resp.json()["detail"]["row_errors"]) == 3


def test_invalid_amount_returns_400() -> None:
    csv_content = (
        b"tx_id,timestamp,from_account,to_account,amount,currency\n"
        b"t1,2026-12-27T10:00:00Z,A1,A2,not_a_number,KZT\n"
        b"t2,2026-12-27T10:01:00Z,A1,A2,-5,KZT\n"
    )
    resp = client.post(
        "/api/analyze",
        files={"file": ("bad_amount.csv", csv_content, "text/csv")},
    )
    assert resp.status_code == 400
    assert len(resp.json()["detail"]["row_errors"]) == 2


def test_invalid_timestamp_returns_400() -> None:
    csv_content = (
        b"tx_id,timestamp,from_account,to_account,amount,currency\n"
        b"t1,not-a-date,A1,A2,10.0,KZT\n"
    )
    resp = client.post(
        "/api/analyze",
        files={"file": ("bad_ts.csv", csv_content, "text/csv")},
    )
    assert resp.status_code == 400
    assert resp.json()["detail"]["row_errors"][0]["row"] == 2


def test_header_only_csv_returns_400() -> None:
    csv_content = b"tx_id,timestamp,from_account,to_account,amount,currency\n"
    resp = client.post(
        "/api/analyze",
        files={"file": ("empty.csv", csv_content, "text/csv")},
    )
    assert resp.status_code == 400
    assert "no transaction rows" in resp.json()["detail"]["error"].lower()


def test_json_use_sample_false_and_malformed_json_return_400() -> None:
    resp_false = client.post("/api/analyze", json={"use_sample": False})
    assert resp_false.status_code == 400

    resp_bad = client.post(
        "/api/analyze",
        content=b"{not valid json",
        headers={"Content-Type": "application/json"},
    )
    assert resp_bad.status_code == 400


def test_multipart_missing_file_field_returns_400() -> None:
    resp = client.post(
        "/api/analyze",
        files={"wrong_field": ("txns.csv", b"tx_id\n1\n", "text/csv")},
    )
    assert resp.status_code == 400
    assert "file" in resp.json()["detail"]["error"].lower()


def test_unsupported_content_type_returns_415() -> None:
    resp = client.post(
        "/api/analyze",
        content=b"plain text",
        headers={"Content-Type": "text/plain"},
    )
    assert resp.status_code == 415


def test_results_csv_download_save_and_helper(tmp_path: Path, monkeypatch) -> None:
    target_path = tmp_path / "results.csv"
    monkeypatch.setattr(main_module, "RESULTS_OUTPUT_PATH", target_path)

    analyze_resp = client.post("/api/analyze", json={"use_sample": True})
    assert analyze_resp.status_code == 200
    data = analyze_resp.json()
    expected_rows = [
        [tx["transaction_id"], str(tx["risk_score"])] for tx in data["transactions"]
    ]

    # 1. GET /api/results.csv matches API scores exactly
    dl_resp = client.get("/api/results.csv", params={"job_id": data["job_id"]})
    assert dl_resp.status_code == 200
    assert "text/csv" in dl_resp.headers.get("content-type", "")
    parsed_dl = list(csv.reader(io.StringIO(dl_resp.text)))
    assert parsed_dl[0] == ["transaction_id", "risk_score"]
    assert parsed_dl[1:] == expected_rows

    # 2. POST /api/results/save writes exact file
    save_resp = client.post("/api/results/save", json={"job_id": data["job_id"]})
    assert save_resp.status_code == 200
    save_body = save_resp.json()
    assert save_body["status"] == "saved"
    assert save_body["job_id"] == data["job_id"]
    assert save_body["rows"] == len(expected_rows)
    assert save_body["alert_threshold"] == 70
    assert target_path.is_file()
    parsed_saved = list(csv.reader(io.StringIO(target_path.read_text(encoding="utf-8"))))
    assert parsed_saved == [["transaction_id", "risk_score"], *expected_rows]

    # 3. POST /api/analyze?save_results=true writes automatically
    auto_target = tmp_path / "auto_results.csv"
    monkeypatch.setattr(main_module, "RESULTS_OUTPUT_PATH", auto_target)
    auto_resp = client.post("/api/analyze?save_results=true", json={"use_sample": True})
    assert auto_resp.status_code == 200
    assert auto_target.is_file()
    parsed_auto = list(csv.reader(io.StringIO(auto_target.read_text(encoding="utf-8"))))
    assert parsed_auto == [["transaction_id", "risk_score"], *expected_rows]

    # 4. Direct helper save_results_csv
    helper_target = tmp_path / "helper_results.csv"
    parsed_model = AnalyzeResponse.model_validate(data)
    written = save_results_csv(parsed_model, output_path=helper_target)
    assert written == helper_target.resolve()
    parsed_helper = list(csv.reader(io.StringIO(helper_target.read_text(encoding="utf-8"))))
    assert parsed_helper == [["transaction_id", "risk_score"], *expected_rows]


def test_results_csv_404_when_job_missing() -> None:
    resp = client.get("/api/results.csv", params={"job_id": "job_nonexistent"})
    assert resp.status_code == 404


def test_cors_headers_on_preflight_and_post() -> None:
    preflight = client.options(
        "/api/analyze",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "*"

    post_resp = client.post(
        "/api/analyze",
        json={"use_sample": True},
        headers={"Origin": "http://localhost:5173"},
    )
    assert post_resp.status_code == 200
    assert post_resp.headers.get("access-control-allow-origin") == "*"


def test_engine_adapter_accepts_fraud_engine_list_format(monkeypatch) -> None:
    def fake_engine(rows):
        out = []
        for idx, row in enumerate(rows):
            item = dict(row)
            if idx == 0:
                item["risk_score"] = 85
                item["risk_level"] = "high"
                item["reasons"] = [
                    {
                        "code": "CYCLE_RETURN",
                        "severity": "high",
                        "message": "Деньги вернулись по кругу: A → B → C → A",
                    },
                    {
                        "code": "PASS_THROUGH_SOURCE",
                        "severity": "medium",
                        "message": "Получатель в течение часа переслал почти всю эту сумму дальше",
                    },
                ]
            else:
                item["risk_score"] = 0
                item["risk_level"] = "low"
                item["reasons"] = [
                    {
                        "code": "NORMAL_ACTIVITY",
                        "severity": "low",
                        "message": "Явных признаков риска не выявлено",
                    }
                ]
            out.append(item)
        return out

    monkeypatch.setattr(engine_adapter, "_get_engine_callable", lambda: fake_engine)

    resp = client.post("/api/analyze", json={"use_sample": True})
    assert resp.status_code == 200
    data = AnalyzeResponse.model_validate(resp.json())

    assert data.transactions[0].risk_score == 85
    assert data.transactions[0].risk_level == "high"
    assert [r.code for r in data.transactions[0].reasons] == [
        "CYCLE_RETURN",
        "PASS_THROUGH_SOURCE",
    ]
    assert data.transactions[1].risk_score == 0
    assert data.transactions[1].risk_level == "low"
    assert data.transactions[1].reasons[0].code == "NORMAL_ACTIVITY"
    assert data.summary.flagged_transactions == 1
    assert data.summary.max_risk_score == 85

    for acc in data.accounts:
        assert 1 <= len(acc.reasons) <= 3
        assert acc.risk_level == _expected_level(acc.risk_score)
    assert any(edge.is_suspicious for edge in data.edges)


def test_engine_adapter_normalizes_aliases_scores_and_reasons(monkeypatch) -> None:
    def messy_engine(rows):
        # Drop metadata fields, use CASE aliases, out-of-range floats, wrong risk_level, empty/excess reasons
        return [
            {
                "transaction_id": rows[0]["tx_id"],
                "sender_account": rows[0]["from_account"],
                "receiver_account": rows[0]["to_account"],
                "risk_score": 125.7,
                "risk_level": "LOW",
                "reasons": [
                    {"code": "R1", "severity": "low", "message": "m1"},
                    {"code": "R2", "severity": "HIGH", "message": "m2"},
                    {"code": "R3", "severity": "medium", "message": "m3"},
                    {"code": "R4", "severity": "high", "message": "m4"},
                    {"code": "R5", "severity": "low", "message": "m5"},
                ],
            },
            {
                "transaction_id": rows[1]["tx_id"],
                "sender_account": rows[1]["from_account"],
                "receiver_account": rows[1]["to_account"],
                "risk_score": -3.2,
                "risk_level": "HIGH",
                "reasons": [],
            },
            {
                "transaction_id": rows[2]["tx_id"],
                "risk_score": 55,
                "reasons": [],
            },
        ]

    csv_content = (
        "transaction_id,timestamp,sender_account,receiver_account,amount,channel,city,sender_account_age_days\n"
        "T1,2026-11-14 10:00:00,A1,A2,1000,mobile,Алматы,100\n"
        "T2,2026-11-14 11:00:00,A2,A3,2000,web,Астана,200\n"
        "T3,2026-11-14 12:00:00,A3,A1,3000,card,Актобе,300\n"
    ).encode("utf-8")

    monkeypatch.setattr(engine_adapter, "_get_engine_callable", lambda: messy_engine)

    resp = client.post(
        "/api/analyze",
        files={"file": ("tx.csv", csv_content, "text/csv")},
    )
    assert resp.status_code == 200
    parsed = AnalyzeResponse.model_validate(resp.json())
    by_id = {tx.transaction_id: tx for tx in parsed.transactions}

    # Clamped score, corrected risk_level, 3 reasons prioritized by severity, backfilled metadata
    assert by_id["T1"].risk_score == 100
    assert by_id["T1"].risk_level == "high"
    assert len(by_id["T1"].reasons) == 3
    assert by_id["T1"].reasons[0].severity == "high"
    assert by_id["T1"].reasons[1].severity == "high"
    assert by_id["T1"].currency == "KZT"
    assert by_id["T1"].channel == "mobile"
    assert by_id["T1"].city == "Алматы"

    assert by_id["T2"].risk_score == 0
    assert by_id["T2"].risk_level == "low"
    assert len(by_id["T2"].reasons) == 1
    assert by_id["T2"].reasons[0].code == "NORMAL_ACTIVITY"

    assert by_id["T3"].risk_score == 55
    assert by_id["T3"].risk_level == "medium"
    assert len(by_id["T3"].reasons) == 1
    assert by_id["T3"].reasons[0].code == "RISK_SIGNAL_DETECTED"


def test_engine_adapter_normalizes_dict_response(monkeypatch) -> None:
    def dict_engine(rows):
        # Missing job_id, summary.total_amount, accounts[].risk_level, accounts[].reasons
        return {
            "transactions": [
                {
                    "tx_id": row["tx_id"],
                    "risk_score": 80 if idx == 0 else 10,
                    "reasons": (
                        [{"code": "CYCLE_RETURN", "severity": "high", "message": "cycle"}]
                        if idx == 0
                        else []
                    ),
                }
                for idx, row in enumerate(rows)
            ],
            "accounts": [
                {
                    "account_id": rows[0]["from_account"],
                    "risk_score": 80,
                }
            ],
        }

    csv_content = (
        "transaction_id,timestamp,sender_account,receiver_account,amount,channel,city,sender_account_age_days\n"
        "T1,2026-11-14 10:00:00,A1,A2,5000,mobile,Алматы,100\n"
        "T2,2026-11-14 11:00:00,A2,A3,3000,web,Астана,200\n"
    ).encode("utf-8")

    monkeypatch.setattr(engine_adapter, "_get_engine_callable", lambda: dict_engine)

    resp = client.post(
        "/api/analyze",
        files={"file": ("tx.csv", csv_content, "text/csv")},
    )
    assert resp.status_code == 200
    parsed = AnalyzeResponse.model_validate(resp.json())

    assert parsed.job_id.startswith("job_")
    assert parsed.summary.total_amount == 8000.0
    assert parsed.summary.flagged_transactions == 1
    assert parsed.summary.max_risk_score == 80
    assert parsed.summary.total_accounts == 1
    assert parsed.accounts[0].account_id == "A1"
    assert parsed.accounts[0].risk_level == "high"
    assert parsed.accounts[0].out_count == 1
    assert parsed.accounts[0].total_volume == 5000.0
    assert 1 <= len(parsed.accounts[0].reasons) <= 3


def test_engine_adapter_falls_back_when_engine_crashes_or_bad_length(monkeypatch) -> None:
    monkeypatch.setattr(engine_adapter, "_get_engine_callable", lambda: None)
    baseline_resp = client.post("/api/analyze", json={"use_sample": True})
    assert baseline_resp.status_code == 200
    baseline_body = baseline_resp.json()

    def crashing_engine(_rows):
        raise RuntimeError("boom")

    monkeypatch.setattr(engine_adapter, "_get_engine_callable", lambda: crashing_engine)
    crash_resp = client.post("/api/analyze", json={"use_sample": True})
    assert crash_resp.status_code == 200
    assert crash_resp.json() == baseline_body

    def wrong_len_engine(_rows):
        return []

    monkeypatch.setattr(engine_adapter, "_get_engine_callable", lambda: wrong_len_engine)
    bad_len_resp = client.post("/api/analyze", json={"use_sample": True})
    assert bad_len_resp.status_code == 200
    assert bad_len_resp.json() == baseline_body


def test_communities_detected_with_cycle_and_relay() -> None:
    resp = client.post("/api/analyze", json={"use_sample": True})
    assert resp.status_code == 200
    parsed = AnalyzeResponse.model_validate(resp.json())

    assert len(parsed.communities) > 0
    assert any(comm.has_cycle for comm in parsed.communities)
    assert any(comm.has_relay for comm in parsed.communities)

    comm_ids = {comm.community_id for comm in parsed.communities}
    for comm in parsed.communities:
        assert comm.size == len(comm.accounts) >= 2
        assert 0 <= comm.max_risk_score <= 100
        assert comm.risk_level == _expected_level(comm.max_risk_score)
        assert comm.total_volume >= 0.0

    for acc in parsed.accounts:
        if acc.community_id is not None:
            assert acc.community_id in comm_ids


def test_assistant_explain_account_deterministic_fallback(monkeypatch) -> None:
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    analyze_resp = client.post("/api/analyze", json={"use_sample": True})
    assert analyze_resp.status_code == 200
    data = analyze_resp.json()
    top_acc = max(data["accounts"], key=lambda a: a["risk_score"])["account_id"]

    exp_resp = client.post(
        "/api/assistant/explain-account",
        json={
            "account_id": top_acc,
            "job_id": data["job_id"],
            "analyst_status": "На проверке",
            "analyst_note": "Сверить назначение платежей",
        },
    )
    assert exp_resp.status_code == 200
    exp = exp_resp.json()
    assert exp["account_id"] == top_acc
    assert exp["is_draft"] is True
    assert exp["source"] == "deterministic_fallback"
    assert "черновик" in exp["disclaimer"].lower()
    assert "Сверить назначение платежей" in exp["summary"]
    assert 1 <= len(exp["reasons"]) <= 3
    assert len(exp["neighbors"]) > 0
    assert len(exp["transaction_ids"]) > 0
    lowered = exp["summary"].lower()
    for bad in ("винов", "заблок", "преступник", "мошенник"):
        assert bad not in lowered


def test_assistant_explain_account_404_unknown_account() -> None:
    analyze_resp = client.post("/api/analyze", json={"use_sample": True})
    assert analyze_resp.status_code == 200
    job_id = analyze_resp.json()["job_id"]

    resp = client.post(
        "/api/assistant/explain-account",
        json={"account_id": "ACC_DOES_NOT_EXIST", "job_id": job_id},
    )
    assert resp.status_code == 404


def test_assistant_llm_error_falls_back_cleanly(monkeypatch) -> None:
    import urllib.error
    import urllib.request

    monkeypatch.setenv("LLM_API_KEY", "test-key-not-real")

    def boom(*_args, **_kwargs):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", boom)

    analyze_resp = client.post("/api/analyze", json={"use_sample": True})
    assert analyze_resp.status_code == 200
    data = analyze_resp.json()
    acc_id = data["accounts"][0]["account_id"]

    exp_resp = client.post(
        "/api/assistant/explain-account",
        json={"account_id": acc_id, "job_id": data["job_id"]},
    )
    assert exp_resp.status_code == 200
    exp = exp_resp.json()
    assert exp["is_draft"] is True
    assert exp["source"] == "deterministic_fallback"


def test_analyze_diagnostics_and_job_analytics() -> None:
    csv_content = (
        "\ufefftransaction_id,timestamp,sender_account,receiver_account,amount,channel,city,sender_account_age_days\n"
        "T1,2026-11-14 03:12:45,A1,A2,49900,mobile,Актобе,10\n"
        "T1,2026-11-14 03:20:00,A1,A2,49800,mobile,Актобе,10\n"
        "T2,2026-11-14 14:00:00,A2,A3,5000,card,Алматы,200\n"
    ).encode("utf-8")

    resp = client.post(
        "/api/analyze",
        files={"file": ("diag.csv", csv_content, "text/csv")},
    )
    assert resp.status_code == 200
    data = resp.json()
    diag = data["diagnostics"]
    assert diag["detected_schema"] == "case"
    assert diag["had_utf8_bom"] is True
    assert diag["total_rows_read"] == 3
    assert diag["duplicate_tx_count"] == 1
    assert diag["duplicate_tx_ids"] == ["T1"]
    assert diag["normalized_timestamps_count"] == 3
    assert diag["default_currency_applied_count"] == 3
    assert diag["profile_only_high_risk_count"] == 0

    ar = client.get(f"/api/jobs/{data['job_id']}/analytics")
    assert ar.status_code == 200
    analytics = ar.json()
    assert analytics["job_id"] == data["job_id"]
    assert "город" in analytics["ethics_note"].lower() and "канал" in analytics["ethics_note"].lower()
    assert len(analytics["by_hour"]) == 24
    assert any(h["hour"] == 3 and h["is_night"] is True and h["tx_count"] == 2 for h in analytics["by_hour"])
    assert analytics["by_day"][0]["date"] == "2026-11-14"
    assert {c["key"] for c in analytics["by_channel"]} == {"mobile", "card"}
    assert {c["key"] for c in analytics["by_city"]} == {"Актобе", "Алматы"}
    assert isinstance(analytics["by_rule"], list)
    assert isinstance(analytics["by_account_tag"], list)
    assert "items" in analytics["communities"]


def test_jobs_list_and_compare_runs(monkeypatch) -> None:
    csv_a = (
        "transaction_id,timestamp,sender_account,receiver_account,amount,channel,city,sender_account_age_days\n"
        "T1,2026-11-14 10:00:00,A1,A2,5000,card,Алматы,200\n"
        "T2,2026-11-14 11:00:00,A2,A3,7000,web,Астана,300\n"
    ).encode("utf-8")

    # Base run: low scores
    def engine_base(rows):
        return [
            {**r, "risk_score": 15 if idx == 0 else 20, "risk_level": "low", "reasons": [{"code": "NORMAL_ACTIVITY", "severity": "low", "message": "ok"}]}
            for idx, r in enumerate(rows)
        ]

    # Target run: T1 jumps to high (82), T2 shifts slightly (25)
    def engine_target(rows):
        return [
            {**r, "risk_score": 82 if idx == 0 else 25, "risk_level": "high" if idx == 0 else "low", "reasons": [{"code": "CYCLE_RETURN", "severity": "high", "message": "ring"}] if idx == 0 else [{"code": "NORMAL_ACTIVITY", "severity": "low", "message": "ok"}]}
            for idx, r in enumerate(rows)
        ]

    monkeypatch.setattr(engine_adapter, "_get_engine_callable", lambda: engine_base)
    r_base = client.post("/api/analyze", files={"file": ("a.csv", csv_a, "text/csv")})
    assert r_base.status_code == 200
    base_id = r_base.json()["job_id"]

    # Slightly different input file so job_id differs deterministically
    csv_b = (
        "transaction_id,timestamp,sender_account,receiver_account,amount,channel,city,sender_account_age_days\n"
        "T1,2026-11-14 10:00:00,A1,A2,5000,card,Алматы,200\n"
        "T2,2026-11-14 11:00:00,A2,A3,7000,web,Астана,300\n"
        "T3,2026-11-14 12:00:00,A3,A1,6000,mobile,Актобе,150\n"
    ).encode("utf-8")

    monkeypatch.setattr(engine_adapter, "_get_engine_callable", lambda: engine_target)
    r_target = client.post("/api/analyze", files={"file": ("b.csv", csv_b, "text/csv")})
    assert r_target.status_code == 200
    target_id = r_target.json()["job_id"]

    jobs_resp = client.get("/api/jobs")
    assert jobs_resp.status_code == 200
    job_ids = {j["job_id"] for j in jobs_resp.json()}
    assert {base_id, target_id}.issubset(job_ids)

    cmp_resp = client.get(
        "/api/jobs/compare",
        params={"base_job_id": base_id, "target_job_id": target_id},
    )
    assert cmp_resp.status_code == 200
    cmp_body = cmp_resp.json()
    assert cmp_body["base"]["job_id"] == base_id
    assert cmp_body["target"]["job_id"] == target_id
    assert cmp_body["total_transactions_delta"] == 1
    assert cmp_body["flagged_delta"] == 1
    assert cmp_body["common_transactions"] == 2
    assert cmp_body["only_in_target_count"] == 1
    assert cmp_body["newly_flagged_ids"] == ["T1"]
    assert cmp_body["no_longer_flagged_ids"] == []
    assert cmp_body["changed_scores_count"] == 2
    assert cmp_body["score_diffs"][0]["transaction_id"] == "T1"
    assert cmp_body["score_diffs"][0]["delta"] == 67

    missing_cmp = client.get(
        "/api/jobs/compare",
        params={"base_job_id": "job_missing", "target_job_id": target_id},
    )
    assert missing_cmp.status_code == 404


def test_demo_roles_and_audit_log(tmp_path: Path, monkeypatch) -> None:
    from backend.audit import AuditStore

    monkeypatch.setattr(main_module, "AUDIT_STORE", AuditStore(storage_path=None))
    monkeypatch.setattr(main_module, "RESULTS_OUTPUT_PATH", tmp_path / "results.csv")

    # Read-only analyze works for auditor
    r_ro = client.post(
        "/api/analyze",
        json={"use_sample": True},
        headers={"X-Demo-Role": "auditor"},
    )
    assert r_ro.status_code == 200
    job_id = r_ro.json()["job_id"]

    # Mutating actions blocked (403) for auditor
    assert client.post("/api/analyze?save_results=true", json={"use_sample": True}, headers={"X-Demo-Role": "auditor"}).status_code == 403
    assert client.post("/api/results/save", json={"job_id": job_id}, headers={"X-Demo-Role": "auditor"}).status_code == 403
    assert client.post("/api/audit", json={"action": "mark_review", "subject_type": "account", "subject_id": "ACC0188"}, headers={"X-Demo-Role": "auditor"}).status_code == 403

    # Invalid role returns 400
    assert client.get("/api/audit", headers={"X-Demo-Role": "superadmin"}).status_code == 400

    # Analyst/lead can record audit events
    ev1 = client.post(
        "/api/audit",
        json={"action": "mark_review", "subject_type": "account", "subject_id": "ACC0188", "job_id": job_id, "status": "in_review", "details": "Check ring"},
        headers={"X-Demo-Role": "analyst"},
    )
    assert ev1.status_code == 201
    assert ev1.json()["role"] == "analyst"
    assert ev1.json()["is_draft_log"] is True

    # Lead saves results.csv (also writes an audit event)
    sv = client.post(
        "/api/results/save",
        json={"job_id": job_id},
        headers={"X-Demo-Role": "lead"},
    )
    assert sv.status_code == 200

    # Auditor can read audit log
    log_resp = client.get("/api/audit", headers={"X-Demo-Role": "auditor"})
    assert log_resp.status_code == 200
    log_body = log_resp.json()
    assert log_body["is_draft_log"] is True
    assert log_body["active_role"] == "auditor"
    assert log_body["total"] == 2
    assert "чернов" in log_body["disclaimer"].lower()


def test_assistant_transparency_fields_fallback_and_llm(monkeypatch) -> None:
    import io as _io
    import json as _json
    import urllib.request

    analyze_resp = client.post("/api/analyze", json={"use_sample": True})
    assert analyze_resp.status_code == 200
    data = analyze_resp.json()
    acc_id = data["accounts"][0]["account_id"]

    # Fallback mode
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    fb = client.post(
        "/api/assistant/explain-account",
        json={"account_id": acc_id, "job_id": data["job_id"]},
    ).json()
    assert fb["mode"] == "deterministic_fallback"
    assert fb["source"] == "deterministic_fallback"
    assert fb["features_anonymized"] is True
    assert "обезличен" in fb["anonymization_note"].lower()

    # Mocked clean LLM mode
    monkeypatch.setenv("LLM_API_KEY", "fake-key")

    class _FakeResp(_io.BytesIO):
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.close()

    def fake_urlopen(_req, timeout=12):
        payload = {
            "choices": [
                {"message": {"content": "Черновик анализа: рекомендуется сверить ключевые переводы и соседние счета."}}
            ]
        }
        return _FakeResp(_json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    llm = client.post(
        "/api/assistant/explain-account",
        json={"account_id": acc_id, "job_id": data["job_id"]},
    ).json()
    assert llm["mode"] == "llm"
    assert llm["source"] == "llm"
    assert llm["features_anonymized"] is True
    assert llm["is_draft"] is True
    assert "обезличен" in llm["anonymization_note"].lower()
