"""Tests for BudgetGovernor, SingleWriterLock, and CheckpointStore durability."""

from __future__ import annotations

from pathlib import Path

import pytest

from voiceops.config import BudgetLimits
from voiceops.control_plane import (
    BudgetExceededError,
    BudgetGovernor,
    CheckpointStore,
    SingleWriterLock,
    WriterLockConflict,
)
from voiceops.db import create_db_engine, init_db, session_scope


def test_budget_governor_halts_no_progress_loop() -> None:
    gov = BudgetGovernor(BudgetLimits(no_progress_window=3))
    gov.record_step("cluster", "retry", {"same": 1})
    gov.record_step("cluster", "retry", {"same": 1})
    with pytest.raises(BudgetExceededError) as exc:
        gov.record_step("cluster", "retry", {"same": 1})
    assert exc.value.limit_name == "no_progress_window"


def test_budget_governor_enforces_token_and_dollar_caps() -> None:
    gov = BudgetGovernor(BudgetLimits(max_tokens=1000, max_dollars=0.05))
    gov.record_usage(600, 0.02)
    with pytest.raises(BudgetExceededError) as exc:
        gov.check_token_headroom(500)
    assert exc.value.limit_name == "max_tokens"

    with pytest.raises(BudgetExceededError) as exc2:
        gov.record_usage(100, 0.04)
    assert exc2.value.limit_name == "max_dollars"


def test_single_writer_lock_blocks_competing_writer_and_increments_fence(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "lock.db")
    factory = init_db(engine)
    with session_scope(factory) as session:
        lock = SingleWriterLock(session, ttl_seconds=60.0)
        tok1 = lock.acquire("workflow_config:cmp_x", "run_1", "fix_proposal")
        assert tok1 == 1
        assert lock.verify_fencing_token("workflow_config:cmp_x", tok1)

        with pytest.raises(WriterLockConflict):
            lock.acquire("workflow_config:cmp_x", "run_2", "rogue_writer")

        lock.release("workflow_config:cmp_x", "run_1", tok1)
        tok2 = lock.acquire("workflow_config:cmp_x", "run_2", "fix_proposal")
        assert tok2 == 2
        assert not lock.verify_fencing_token("workflow_config:cmp_x", tok1)


def test_checkpoint_store_persists_across_sessions(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "ckpt.db")
    factory = init_db(engine)
    with session_scope(factory) as s1:
        cp1 = CheckpointStore(s1, "run_abc")
        cp1.save("cluster:cmp_1", "cluster", "completed", "hash_v1", {"ok": True})

    with session_scope(factory) as s2:
        cp2 = CheckpointStore(s2, "run_abc")
        assert cp2.get_completed("cluster:cmp_1", "hash_v1") == {"ok": True}
        assert cp2.get_completed("cluster:cmp_1", "wrong_hash") is None
