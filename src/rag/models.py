from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class EvidenceSource:
    source_id: str
    title: str
    version: str | None
    date: str | None
    section: str | None
    pages: str | None
    url: str


@dataclass(frozen=True, slots=True)
class RelatedTerm:
    term_id: str | None
    name: str
    ubl_path: str
    status_by_document: dict[str, str | None]
    locator: str


@dataclass(frozen=True, slots=True)
class RuleEvidence:
    chunk_id: str
    rule_id: str
    family: str
    message: str
    official_text: str
    implementation: str
    implementation_note: str | None
    sources: tuple[EvidenceSource, ...]
    related_terms: tuple[RelatedTerm, ...] = field(default_factory=tuple)
    status: str = "VERIFIED_FROM_OFFICIAL_SOURCE"
    official_severity: str | None = None
    retrieval_text: str = ""

    # Compatibility names used by the explanation layer.
    @property
    def internal_rule_id(self) -> str:
        return self.rule_id

    @property
    def meaning(self) -> str:
        return self.message

    @property
    def official_identifiers(self) -> tuple[str, ...]:
        terms = [term.term_id for term in self.related_terms if term.term_id]
        return (self.rule_id, *dict.fromkeys(terms))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class RetrievalHit:
    rank: int
    score: float
    match_method: str
    evidence: RuleEvidence

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class RetrievalResponse:
    query: str
    method: str
    verified_only: bool
    hits: tuple[RetrievalHit, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
