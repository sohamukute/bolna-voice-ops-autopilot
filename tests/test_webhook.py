"""Tests for Bolna-shaped execution webhook ingestion (idempotency, terminal gating, PII/injection)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from voiceops.config import PROJECT_ROOT


def test_bolna_webhook_ignores_non_terminal_and_dedups_and_sanitizes(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("VOICEOPS_DB_PATH", str(tmp_path / "wh.db"))
    import importlib

    import voiceops.api as api_mod

    importlib.reload(api_mod)
    client = TestClient(api_mod.app)

    sample = json.loads((PROJECT_ROOT / "examples" / "bolna_webhook_sample.json").read_text(encoding="utf-8"))

    # 1) Non-terminal status ignored
    r_mid = client.post("/api/webhooks/bolna", json={**sample, "id": "exec_mid_1", "status": "in-progress"})
    assert r_mid.status_code == 200
    assert r_mid.json()["accepted"] is False
    assert r_mid.json()["reason"] == "non_terminal_status:in-progress"

    # 2) Terminal payload accepted, PII redacted, vague promise flagged deterministically
    r_ok = client.post("/api/webhooks/bolna", json=sample)
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["accepted"] is True
    assert body["idempotent_duplicate"] is False
    assert body["pii_redacted"] is True
    assert body["vague_promise_flagged"] is True

    # 3) Duplicate idempotent retry
    r_dup = client.post("/api/webhooks/bolna", json=sample)
    assert r_dup.status_code == 200
    assert r_dup.json()["idempotent_duplicate"] is True
