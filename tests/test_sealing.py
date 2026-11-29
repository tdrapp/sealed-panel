"""The sealed panel: only after the loop stops, once per run, never feeding a revision."""

from __future__ import annotations

import pytest

from conftest import BAD, FLAT, Harness
from sealed_panel.errors import EvalError
from sealed_panel.record import record_reply
from sealed_panel.report import status
from sealed_panel.steps import aggregate_round


class TestSealing:
    def test_one_shot_seal_needs_no_loop(self, h: Harness) -> None:
        h.init()
        h.full(1, "cand", FLAT, sealed=True)
        assert status(h.run)["decision"] == "SEALED"

    def test_seal_refused_while_the_loop_continues(self, h: Harness) -> None:
        h.init()
        h.full(1, "cand", {"clarity": 3, "evidence": 3})
        assert h.decision()["decision"] == "CONTINUE"
        with pytest.raises(EvalError):
            h.brief(1, "cand", sealed=True)

    def test_second_sealed_panel_on_the_same_text_refused(self, h: Harness) -> None:
        h.init()
        h.full(1, "cand", FLAT, sealed=True)
        with pytest.raises(EvalError):
            h.brief(2, "cand", sealed=True)

    def test_no_loop_round_after_a_stop(self, h: Harness) -> None:
        h.init(max_rounds=1)
        h.full(1, "cand", FLAT)
        assert h.decision()["decision"] == "CAP"
        with pytest.raises(EvalError):
            h.brief(2, "v2")

    def test_no_loop_round_after_seal(self, h: Harness) -> None:
        h.init()
        h.full(1, "cand", FLAT, sealed=True)
        with pytest.raises(EvalError):
            h.brief(1, "v2")

    def test_one_shot_cannot_be_resealed_on_a_retouched_text(self, h: Harness) -> None:
        h.init()
        h.full(1, "cand", FLAT, sealed=True)
        with pytest.raises(EvalError):
            h.brief(2, "v2", sealed=True)

    def test_loop_judge_cannot_sit_on_the_sealed_panel(self, h: Harness) -> None:
        h.init(max_rounds=1)
        h.full(1, "cand", FLAT)
        h.brief(1, "v2", sealed=True)
        with pytest.raises(EvalError):
            record_reply(h.run, 1, 1, "agent1", "{}", True)

    def test_no_new_round_after_converged(self, h: Harness) -> None:
        h.init()
        h.full(1, "cand", {"clarity": 5, "evidence": 5})
        with pytest.raises(EvalError):
            h.brief(2, "v2")

    def test_sealed_panel_carries_the_first_version_as_baseline(self, h: Harness) -> None:
        h.init(max_rounds=1)
        h.full(1, "cand", FLAT)
        h.brief(1, "v2", sealed=True)
        assert "baseline" in h.keys(1, sealed=True)["roles"]

    def test_one_agent_cannot_take_two_sealed_seats(self, h: Harness) -> None:
        h.init()
        h.brief(1, "cand", sealed=True)
        h.answer(1, {"candidate": FLAT, "control": BAD}, sealed=True, judges=1)
        with pytest.raises(EvalError):
            record_reply(h.run, 1, 2, "agent1", "{} other", True)

    def test_unaggregated_seal_blocks_a_second_seal(self, h: Harness) -> None:
        h.init()
        h.brief(1, "cand", sealed=True)  # briefed, never aggregated
        with pytest.raises(EvalError):
            h.brief(2, "v2", sealed=True)

    def test_no_seal_while_a_loop_round_is_pending(self, h: Harness) -> None:
        """A loop round briefed and not aggregated is absent from the ledger: the one-shot seal
        passed beside it, and the round could then feed a revision after the grade."""
        h.init()
        h.brief(1, "cand")
        with pytest.raises(EvalError, match="loop round 1 is briefed and not aggregated"):
            h.brief(1, "v2", sealed=True)

    def test_no_loop_round_while_the_sealed_panel_is_pending(self, h: Harness) -> None:
        h.init()
        h.brief(1, "cand", sealed=True)  # briefed, never aggregated
        with pytest.raises(EvalError, match="sealed round 1 is briefed and not aggregated"):
            h.brief(1, "v2")

    def test_no_loop_aggregate_once_a_sealed_panel_is_briefed(
        self, h: Harness, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A run briefed before the overlap was refused (0.5.0 and earlier) can hold a pending
        loop round beside its sealed panel: the loop round is never aggregated after it."""
        h.init()
        h.play(1, "cand", {"candidate": FLAT, "control": BAD})
        monkeypatch.setattr("sealed_panel.brief._refuse_overlap", lambda *_: None)
        h.full(1, "v2", FLAT, sealed=True)
        assert status(h.run)["decision"] == "SEALED"
        with pytest.raises(EvalError, match="never feeds a revision"):
            aggregate_round(h.run, 1, False)
        assert not (h.run / "feedback").exists()

    def test_sealed_panel_needs_its_measurements(self, h: Harness) -> None:
        h.init(measured=[{"id": "timing", "description": "75 s or less", "max": 75}])
        h.brief(1, "cand", sealed=True)
        h.answer(1, {"candidate": FLAT, "control": BAD}, sealed=True)
        with pytest.raises(EvalError, match="measure"):
            aggregate_round(h.run, 1, True)


class TestRunFiles:
    def test_init_refuses_a_directory_holding_other_files(self, h: Harness) -> None:
        h.run.mkdir()
        (h.run / "config.json").write_text('{"app": "precious"}')
        with pytest.raises(EvalError, match="not empty and is not a sealed-panel run"):
            h.init()
        assert (h.run / "config.json").read_text() == '{"app": "precious"}'

    def test_init_takes_a_new_or_empty_directory(self, h: Harness) -> None:
        h.run.mkdir()
        h.init()
