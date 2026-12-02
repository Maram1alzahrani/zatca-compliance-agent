"""Official-evidence retrieval for grounding explanations."""

from src.rag.context import build_grounding_context
from src.rag.models import EvidenceSource, RelatedTerm, RetrievalHit, RetrievalResponse, RuleEvidence
from src.rag.retriever import RetrievalError, VerifiedRuleRetriever, build_corpus, trusted_zatca_url

__all__ = [
    "EvidenceSource",
    "RelatedTerm",
    "RetrievalError",
    "RetrievalHit",
    "RetrievalResponse",
    "RuleEvidence",
    "VerifiedRuleRetriever",
    "build_corpus",
    "build_grounding_context",
    "trusted_zatca_url",
]
