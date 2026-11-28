"""The rules of a judge seat: calibration, what a seat may take, the void cap, its lock."""

from __future__ import annotations

import contextlib
import statistics
from collections.abc import Iterator
from pathlib import Path

from .errors import EvalError
from .model import Attempt, FrozenSpec, Seat, no_item
from .settings import Config
from .store import locked

# Void attempts allowed per judge slot and round. A void never fills a seat, so voids have
# their own cap and do not count toward max_replacements.
MAX_VOIDS = 3


def _verified(result: Attempt, role: str) -> bool:
    """Whether the judge's item of this role holds at least one score whose quote was found."""
    return bool(result["items"].get(role, no_item()).get("scores"))


def calibrate(result: Attempt, meta: Seat, spec: FrozenSpec) -> None:
    """Discard a judge whose control is too high or whose known-good is too low, or that has no
    verified score on either: the thresholds read the raw scores, so that a quote not found never
    hides a score, but only from an item the judge was shown to have read."""
    ctrl = result["items"].get("control", no_item()).get("raw_scores", {})
    if not _verified(result, "control"):
        result["ok"] = False
        result["errors"].append("the control has no verified score")
    else:
        mean_ctrl = statistics.mean(ctrl.values())
        result["control_mean"] = round(mean_ctrl, 2)
        if mean_ctrl > spec["control_max"]:
            result["ok"] = False
            result["errors"].append(
                f"control scored {mean_ctrl:.2f} > {spec['control_max']}: this judge does "
                "not discriminate; brief a replacement on the same brief file"
            )
    good = result["items"].get("known_good", no_item()).get("raw_scores", {})
    has_good = "known_good" in meta["key"].values()
    if result["ok"] and has_good and not _verified(result, "known_good"):
        result["ok"] = False
        result["errors"].append("the known-good has no verified score: its quotes were not found")
    if (
        result["ok"]
        and has_good
        and (not good or statistics.mean(good.values()) < spec["good_min"])
    ):
        result["ok"] = False
        result["errors"].append(
            f"known-good scored below {spec['good_min']}: this judge is too harsh or the "
            "rubric does not fit; brief a replacement"
        )


def require_candidate(result: Attempt, dim_ids: list[str]) -> None:
    """Discard a judge with no verified candidate score on a dimension: a seat it filled would
    count for nothing there, and two such seats on one dimension leave the panel short with no
    seat left to replace.

    Args:
        result: The judge's checked reply.
        dim_ids: The dimensions its persona is scored on.
    """
    scores = result["items"].get("candidate", no_item()).get("scores", {})
    missing = [did for did in dim_ids if did not in scores]
    if missing:
        result["ok"] = False
        result["errors"].append(
            f"the candidate has no verified score on {', '.join(missing)}: its quote was not "
            "found; brief a replacement on the same brief file"
        )


def check_void_cap(judge: int, prior: list[Attempt]) -> None:
    """Refuse a further void on a slot that already has MAX_VOIDS of them."""
    voids = [r for r in prior if r.get("void")]
    if len(voids) >= MAX_VOIDS:
        raise EvalError(
            f"judge {judge} already has {len(voids)} voided attempts: find why its agents stop "
            "before voiding more"
        )


def check_seat(judge: int, prior: list[Attempt], source: str, cfg: Config) -> None:
    """Refuse a reply the slot cannot take: a second valid one, a pasted one where the brief
    may have been seen, or one past the replacement cap."""
    if any(r["ok"] for r in prior):
        raise EvalError(
            f"judge {judge} already has a valid reply in this round: "
            "a second one would be a re-roll"
        )
    if source == "output" and any(r.get("void") and r.get("replied") for r in prior):
        raise EvalError(
            f"judge {judge} already had a reply voided (brief not verbatim): its next reply must "
            "come from a transcript holding the pasted brief, never pasted by hand"
        )
    real = [r for r in prior if not r.get("void")]
    if len(real) > cfg.max_replacements:
        raise EvalError(
            f"judge {judge} was rejected {len(real)} times: stop and fix the brief or the rubric"
        )


@contextlib.contextmanager
def seat_lock(rdir: Path, judge: int) -> Iterator[None]:
    """Hold a seat of a round (an flock on `seat_j<J>.lock` beside its brief) while the block
    runs: every call that records an attempt on the seat holds it from the seat check to the
    stored attempt, so two calls never both pass the check. Raises SeatTaken when another call
    holds it.

    Args:
        rdir: The round directory.
        judge: The judge slot.
    """
    busy = f"seat {judge} is held by another call (a judge running or a reply being recorded)"
    with locked(rdir / f"seat_j{judge}.lock", busy):
        yield
