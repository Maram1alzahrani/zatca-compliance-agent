"""Construct a bounded evidence packet for an optional LLM explanation."""

from __future__ import annotations

from typing import Any

from src.rag.models import RetrievalResponse


def build_grounding_context(response: RetrievalResponse) -> dict[str, Any]:
    evidence = []
    for hit in response.hits:
        rule = hit.evidence
        evidence.append(
            {
                "rank": hit.rank,
                "retrieval_score": hit.score,
                "match_method": hit.match_method,
                "rule_id": rule.rule_id,
                "family": rule.family,
                "official_message": rule.message,
                "implementation": rule.implementation,
                "implementation_note": rule.implementation_note,
                "related_terms": [{"term_id": t.term_id, "name": t.name, "ubl_path": t.ubl_path} for t in rule.related_terms],
                "sources": [
                    {"title": s.title, "version": s.version, "date": s.date, "section": s.section, "pages": s.pages, "url": s.url}
                    for s in rule.sources
                ],
            }
        )
    return {
        "schema_version": "2.0.0",
        "grounding_status": "OFFICIAL_EVIDENCE_AVAILABLE" if evidence else "NO_EVIDENCE",
        "retrieval_query": response.query,
        "retrieval_method": response.method,
        "generation_policy": {
            "may_explain_only_retrieved_rules": True,
            "must_preserve_source_urls_and_locators": True,
            "must_not_claim_full_or_official_compliance": True,
        },
        "evidence": evidence,
    }
