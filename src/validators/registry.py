"""Rule registry: every implementation is bound to one official rule ID."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from src.validators.context import InvoiceContext
from src.validators.result import Coverage


RuleFn = Callable[[InvoiceContext], list[str]]
Applies = Callable[[InvoiceContext], bool]


@dataclass(frozen=True, slots=True)
class RuleImplementation:
    rule_id: str
    check: RuleFn
    applies: Applies
    coverage: Coverage
    note: str | None


REGISTRY: dict[str, RuleImplementation] = {}


def always(_: InvoiceContext) -> bool:
    return True


def rule(
    rule_id: str,
    *,
    applies: Applies = always,
    coverage: Coverage = Coverage.FULL,
    note: str | None = None,
) -> Callable[[RuleFn], RuleFn]:
    def decorator(fn: RuleFn) -> RuleFn:
        if rule_id in REGISTRY:
            raise ValueError(f"Duplicate rule implementation: {rule_id}")
        REGISTRY[rule_id] = RuleImplementation(rule_id, fn, applies, coverage, note)
        return fn

    return decorator
