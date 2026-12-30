from app.guardrails.safety import deterministic_extract, verify_explanation
from app.schemas.contracts import AlertExtraction
from app.db.cache import AlertCache
import json
import pytest
import subprocess
import sys

def test_deterministic_extract_schema():
    value = deterministic_extract("Port strike causing a halt for 12 days", "East Asia")
    assert isinstance(value, AlertExtraction)
    assert 1 <= value.sev <= 5

@pytest.mark.parametrize(("text", "days"), [
    ("Port delay for 13 days", 13),
    ("A three-day port delay", 3),
    ("Port delay for 0 days", 0),
])
def test_extract_uses_explicit_day_count(text, days):
    assert deterministic_extract(text, "East").d_days == days

@pytest.mark.parametrize("text", [
    "Port delay with unknown duration",
    "Port delay between 3 days and 12 days",
    "Port delay between 3 and 12 days",
    "Port delay for 3-12 days",
    "Port delay for -3 days",
    "Port delay for 1.5 days",
])
def test_extract_rejects_missing_or_ambiguous_duration(text):
    from app.guardrails.safety import MissingDelayError
    with pytest.raises(MissingDelayError):
        deterministic_extract(text, "East")

def test_math_verifier_replaces_mismatch():
    plan = {"status": "OPTIMAL", "splits": [], "total_cost": 125.50, "risk_score": 0.2}
    text = "Total cost is 999.00."
    assert "125.50" in verify_explanation(text, plan)

def test_sha_cache(tmp_path, monkeypatch):
    cache = AlertCache()
    cache.path = tmp_path / "cache.json"
    text = "unique seeded port delay"
    cache.put(text, {"reg": "West", "cat": "port", "sev": 2, "d_days": 3})
    assert cache.get(text)["cat"] == "port"

def test_json_fallback_preserves_concurrent_process_writes(tmp_path):
    script = (
        "import sys; from pathlib import Path; from app.db.cache import AlertCache; "
        "c=AlertCache(); c.mongo=None; c.path=Path(sys.argv[1]); "
        "[(c.put(f'{sys.argv[2]}-{i}', {'value':i})) for i in range(15)]"
    )
    path = tmp_path / "concurrent.json"
    processes = [subprocess.Popen([sys.executable, "-c", script, str(path), str(i)])
                 for i in range(4)]
    for process in processes:
        assert process.wait(timeout=45) == 0
    assert len(json.loads(path.read_text(encoding="utf-8"))) == 60

def test_cached_delay_must_match_alert(monkeypatch):
    from app.guardrails import safety

    class Cache:
        def get(self, text):
            return {"reg": "East", "cat": "port", "sev": 2, "d_days": 7}
        def put(self, text, value):
            self.value = value

    monkeypatch.setattr(safety, "USE_LLM", False)
    result = safety.extract_alert("Port delay for 13 days", "East", Cache())
    assert result[0].d_days == 13
    assert result[1] is False

def test_mongo_failure_preserves_cache_and_alerts_locally(tmp_path):
    from pymongo.errors import ServerSelectionTimeoutError

    class Unavailable:
        def find_one(self, query):
            raise ServerSelectionTimeoutError("offline")
        def replace_one(self, *args, **kwargs):
            raise ServerSelectionTimeoutError("offline")

    class Mongo:
        alert_cache = Unavailable()
        alerts = Unavailable()

    cache = AlertCache()
    cache.path = tmp_path / "cache.json"
    cache.alerts_path = tmp_path / "alerts.json"
    cache.mongo = Mongo()
    cache.put("port delay", {"reg": "East", "cat": "port", "sev": 2, "d_days": 3})
    cache.record_alert("thread-1", {"alert_text": "port delay", "supplier_id": "S", "sku_id": "M"})
    assert cache.get("port delay")["d_days"] == 3
    assert json.loads(cache.alerts_path.read_text(encoding="utf-8"))["thread-1"]["text"] == "port delay"

def test_explanation_rejects_unverified_numbers():
    plan = {"status": "OPTIMAL", "splits": [], "total_cost": 125.50, "risk_score": 0.2}
    response = json.dumps({"bullets": ["Total 125.50", "Order 9999 units", "Done"]})
    assert "9999" not in verify_explanation(response, plan)

def test_extraction_retry_counts_all_response_tokens(monkeypatch):
    from app.guardrails import safety

    class Cache:
        def get(self, text):
            return None
        def put(self, text, value):
            self.value = value

    class Response:
        def __init__(self, value):
            self.value = value
        def raise_for_status(self):
            pass
        def json(self):
            return {"response": self.value, "prompt_eval_count": 10, "eval_count": 5}

    replies = iter([Response("invalid"), Response('{"reg":"East","cat":"port","sev":4,"d_days":12}')])
    monkeypatch.setattr(safety, "USE_LLM", True)
    monkeypatch.setattr(safety.requests, "post", lambda *args, **kwargs: next(replies))
    result = safety.extract_alert("port strike for 12 days", "East", Cache())
    assert result[2:] == (20, 10, 2, 0)

def test_extraction_retries_invalid_category(monkeypatch):
    from app.guardrails import safety

    class Cache:
        def get(self, text):
            return None
        def put(self, text, value):
            pass

    class Response:
        def __init__(self, category):
            self.category = category
        def raise_for_status(self):
            pass
        def json(self):
            return {"response": json.dumps({"reg": "East", "cat": self.category, "sev": 4, "d_days": 12}),
                    "prompt_eval_count": 10, "eval_count": 5}

    replies = iter([Response("entire alert text"), Response("port")])
    monkeypatch.setattr(safety, "USE_LLM", True)
    monkeypatch.setattr(safety.requests, "post", lambda *args, **kwargs: next(replies))
    result = safety.extract_alert("port strike for 12 days", "East", Cache())
    assert result[0].cat == "port"
    assert result[2:] == (20, 10, 2, 0)

def test_unknown_token_usage_is_not_reported_as_zero(monkeypatch):
    import requests
    from app.guardrails import safety

    class Cache:
        def get(self, text):
            return None
        def put(self, text, value):
            pass

    def timeout(*args, **kwargs):
        raise requests.Timeout("unavailable")

    monkeypatch.setattr(safety, "USE_LLM", True)
    monkeypatch.setattr(safety.requests, "post", timeout)
    result = safety.extract_alert("port strike for 12 days", "East", Cache())
    assert result[2:] == (0, 0, 2, 2)

def test_explanation_uses_only_solver_facts():
    plan = {"status": "OPTIMAL", "splits": [{"qty": 10}], "total_cost": 125.50, "risk_score": 0.2}
    result = verify_explanation('{"order":["cost","risk","allocation"]}', plan)
    assert result.splitlines()[0] == "- Total PO cost is 125.50."
    assert "10.00" in result

def test_workflow_records_unknown_token_usage(monkeypatch, tmp_path):
    import requests
    from sqlalchemy import select
    from app.agents import graph
    from app.db.database import SessionLocal
    from app.db.models import TokenUsageGap
    from app.guardrails import safety
    from app.main import app
    from fastapi.testclient import TestClient

    cache = AlertCache()
    cache.path = tmp_path / "cache.json"
    cache.alerts_path = tmp_path / "alerts.json"
    monkeypatch.setattr(graph, "cache", cache)
    monkeypatch.setattr(graph, "USE_LLM", True)
    monkeypatch.setattr(safety, "USE_LLM", True)
    def timeout(*args, **kwargs):
        raise requests.Timeout("unavailable")
    monkeypatch.setattr(safety.requests, "post", timeout)
    result = TestClient(app).post("/api/v1/workflows/trigger", json={
        "sku_id": "SKU-CHIP", "supplier_id": "SUP-BETA", "scenario": "B",
    })
    assert result.status_code == 200
    state = result.json()
    assert state["token_metrics"]["llm_calls"] == 2
    assert state["token_metrics"]["unmeasured_calls"] == 2
    with SessionLocal() as db:
        gap = db.scalar(select(TokenUsageGap).where(TokenUsageGap.thread_id == state["thread_id"]))
        assert gap.unmeasured_calls == 2
