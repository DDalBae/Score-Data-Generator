"""Typed selection for the explicit common metric rhythm context."""
from __future__ import annotations
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class RationalTupletNode:
    kind: str
    base: int | None = field(default=None, metadata={"omit_none": True})
    dots: int | None = field(default=None, metadata={"omit_none": True})
    rest: bool | None = field(default=None, metadata={"omit_none": True})
    ratio: tuple[int, int] | None = field(default=None, metadata={"omit_none": True})
    children: tuple[RationalTupletNode, ...] | None = field(default=None, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class MetricRhythmWindow:
    voice_id: str
    measure_index: int
    onset: tuple[int, int]
    kind: str
    ratio: tuple[int, int]
    span: tuple[int, int]
    pattern: str
    inner_ratio: tuple[int, int] | None = field(default=None, metadata={"omit_none": True})
    inner_slot: int | None = field(default=None, metadata={"omit_none": True})
    children: tuple[RationalTupletNode, ...] | None = field(default=None, metadata={"omit_none": True})
    boundary: str | None = field(default=None, metadata={"omit_none": True})
    beam: str | None = field(default=None, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class MetricSlur:
    voice_id: str
    measure_index: int
    group: int | None = field(default=None, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class MetricRhythmPolicy:
    policy_id: str
    variation_seed: int
    windows: tuple[MetricRhythmWindow, ...]
    slurs: tuple[MetricSlur, ...] | None = field(default=None, metadata={"omit_none": True})
    context: str | None = field(default=None, metadata={"omit_none": True})
