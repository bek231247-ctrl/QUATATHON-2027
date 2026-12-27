"""Unit and integration tests for TRACE Lite backend."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.main import app
from backend.schemas import AnalyzeResponse, CONTRACT_VERSION

client = TestClient(app)


def test_health_endpoint() -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["version"] == CONTRACT_VERSION
    assert isinstance(data["fraud_engine_connected"], bool)
    assert isinstance(data["sample_file_present"], bool)


def test_analyze_use_sample_matches_contract_and_is_deterministic() -> None:
    resp1 = client.post("/api/analyze", json={"use_sample": True})
    resp2 = client.post("/api/analyze", json={"use_sample": True})

    assert resp1.status_code == 200
    assert resp2.status_code == 200
    assert resp1.json() == resp2.json()

    body = resp1.json()
    # Validate strictly against Pydantic contract schema
    parsed = AnalyzeResponse.model_validate(body)
    assert parsed.job_id.startswith("job_")
    assert parsed.summary.total_transactions == len(parsed.transactions) > 0
    assert parsed.summary.total_accounts == len(parsed.accounts) > 0
    assert len(parsed.edges) > 0
    assert set(body.keys()) == {"job_id", "summary", "transactions", "accounts", "edges"}
    assert set(body["summary"].keys()) == {
        "total_transactions",
        "flagged_transactions",
        "total_accounts",
        "max_risk_score",
    }

    for tx in parsed.transactions:
        assert 0.0 <= tx.risk_score <= 1.0
        assert tx.risk_level in {"low", "medium", "high"}
        assert tx.reasons == []
        assert tx.timestamp.endswith("Z")

    for acc in parsed.accounts:
        assert 0.0 <= acc.risk_score <= 1.0
        assert acc.in_count >= 0
        assert acc.out_count >= 0
        assert acc.total_volume >= 0.0

    for edge in parsed.edges:
        assert edge.tx_count > 0
        assert edge.total_amount >= 0.0
        assert edge.is_suspicious == (edge.risk_score >= 0.7)


def test_analyze_csv_upload_with_bom_spaces_and_aggregates() -> None:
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
    assert data["transactions"][0]["timestamp"] == "2026-12-27T05:00:00Z"
    assert data["transactions"][0]["currency"] == "KZT"

    accounts = {a["account_id"]: a for a in data["accounts"]}
    assert accounts["A1"]["out_count"] == 2
    assert accounts["A1"]["in_count"] == 0
    assert accounts["A1"]["total_volume"] == 300.5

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


def test_missing_required_columns_returns_400() -> None:
    csv_content = b"tx_id,timestamp,from_account,amount\nt1,2026-12-27T10:00:00Z,A1,100\n"
    resp = client.post(
        "/api/analyze",
        files={"file": ("bad.csv", csv_content, "text/csv")},
    )
    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert detail["missing_columns"] == ["to_account", "currency"]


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
