"""Deterministic, RNG-injectable dice rolling utilities for Gamma World 1e."""

from __future__ import annotations

import random
import re
from dataclasses import dataclass

_FIXED_HP_RE = re.compile(r"^\s*(\d+)\s*(?:hit\s*points?|hp)\b", re.IGNORECASE)
_DICE_RE = re.compile(
    r"^\s*(\d*)\s*d\s*(\d+|%)(?:\s*([+-])\s*(\d+))?\s*$",
    re.IGNORECASE,
)
_RANGE_RE = re.compile(r"^\s*(\d+)\s*[-–]\s*(\d+)\s*$")
_INT_RE = re.compile(r"^\s*(\d+)\s*$")
_PAREN_NOTE_RE = re.compile(r"\s*\([^)]*\)\s*")


@dataclass(frozen=True)
class DiceRoll:
    """Result of evaluating a dice or range expression."""

    expression: str
    total: int
    rolls: tuple[int, ...]
    modifier: int = 0
    detail: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "expression": self.expression,
            "total": self.total,
            "rolls": list(self.rolls),
            "modifier": self.modifier,
            "detail": self.detail,
        }


def _resolve_rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.Random()


def roll_individual(
    count: int,
    sides: int,
    rng: random.Random | None = None,
) -> list[int]:
    """Roll ``count`` dice with ``sides`` faces and return each individual die result."""
    if count < 1:
        raise ValueError(f"Dice count must be at least 1, got {count}")
    if sides < 1:
        raise ValueError(f"Dice sides must be at least 1, got {sides}")
    if count > 1000:
        raise ValueError(f"Dice count {count} exceeds maximum of 1000")
    generator = _resolve_rng(rng)
    return [generator.randint(1, sides) for _ in range(count)]


def roll_dice(
    count: int,
    sides: int,
    rng: random.Random | None = None,
) -> int:
    """Roll ``count`` dice with ``sides`` faces and return the sum."""
    return sum(roll_individual(count, sides, rng=rng))


def parse_and_roll(
    expr: str,
    rng: random.Random | None = None,
) -> DiceRoll:
    """Parse and roll a Gamma World dice, range, or fixed-value expression.

    Supported formats:
    - Fixed Hit Points: ``"50 Hit Points"``, ``"40 HP"``
    - Standard dice notation: ``"2d6"``, ``"3d6+2"``, ``"1d20-1"``, ``"d6"``, ``"d%"``
    - Inclusive numeric range: ``"1-6"``, ``"3-18"``, ``"1-100"``
    - Plain integer: ``"10"``, ``"1"``
    - Expressions with parenthetical notes: ``"1 (2-12 in wild herds)"``, ``"10 (plus antennae)"``
    """
    if not isinstance(expr, str) or not expr.strip():
        raise ValueError("Dice expression must be a non-empty string")

    raw = expr.strip()
    generator = _resolve_rng(rng)

    # 1. Fixed Hit Points (e.g. "50 Hit Points")
    fixed_hp = _FIXED_HP_RE.match(raw)
    if fixed_hp:
        value = int(fixed_hp.group(1))
        return DiceRoll(
            expression=raw,
            total=value,
            rolls=(value,),
            modifier=0,
            detail=f"{value} fixed Hit Points",
        )

    # Strip trailing/embedded parenthetical notes for primary evaluation
    primary = _PAREN_NOTE_RE.sub(" ", raw).strip()

    # 2. Standard NdS[+/-M] dice expression
    dice_match = _DICE_RE.match(primary)
    if dice_match:
        count_str, sides_str, sign, mod_str = dice_match.groups()
        count = int(count_str) if count_str else 1
        sides = 100 if sides_str == "%" else int(sides_str)
        modifier = 0
        if sign and mod_str:
            modifier = int(mod_str) if sign == "+" else -int(mod_str)
        rolls = roll_individual(count, sides, rng=generator)
        total = sum(rolls) + modifier
        rolls_str = ", ".join(str(r) for r in rolls)
        mod_part = f" {sign} {mod_str}" if sign and mod_str else ""
        detail = f"{count}d{sides}{mod_part} [{rolls_str}] = {total}"
        return DiceRoll(
            expression=raw,
            total=total,
            rolls=tuple(rolls),
            modifier=modifier,
            detail=detail,
        )

    # 3. Inclusive range A-B (e.g. "1-6", "3-18", "1-100")
    range_match = _RANGE_RE.match(primary)
    if range_match:
        low = int(range_match.group(1))
        high = int(range_match.group(2))
        if low > high:
            low, high = high, low
        value = generator.randint(low, high)
        return DiceRoll(
            expression=raw,
            total=value,
            rolls=(value,),
            modifier=0,
            detail=f"range {low}-{high} -> {value}",
        )

    # 4. Plain integer (e.g. "10", "1")
    int_match = _INT_RE.match(primary)
    if int_match:
        value = int(int_match.group(1))
        return DiceRoll(
            expression=raw,
            total=value,
            rolls=(value,),
            modifier=0,
            detail=f"fixed {value}",
        )

    raise ValueError(f"Unsupported dice expression: {expr!r}")
