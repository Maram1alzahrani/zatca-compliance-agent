"""Evidence retrieval over the official catalog.

The corpus is built in memory from kb/catalog/*.json, which the catalog loader
binds by SHA-256 to the ZATCA source files. Exact rule-ID lookup is the primary
path (validators already return official IDs); BM25 lexical search with an
Arabic-to-English query glossary supports exploratory questions.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

import yaml

from src.rag.models import EvidenceSource, RelatedTerm, RetrievalHit, RetrievalResponse, RuleEvidence
from src.validators.catalog import data_dictionary, documents, official_rules, sdk_severity, security_requirements, xsd_source
from src.validators.coverage import NOT_IMPLEMENTED
from src.validators.engine import XSD_RULE_ID
from src.validators.registry import REGISTRY


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_GLOSSARY = ROOT / "kb" / "catalog" / "arabic_query_glossary.yaml"
TOKEN_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*|[؀-ۿ]+", re.IGNORECASE)
ARABIC_DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭ]")


class RetrievalError(ValueError):
    """Raised when retrieval inputs or catalog artefacts violate their contract."""


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = ARABIC_DIACRITICS.sub("", text)
    return text.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه"}))


def _tokens(text: str) -> list[str]:
    return TOKEN_PATTERN.findall(_normalize(text))


def trusted_zatca_url(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (host == "zatca.gov.sa" or host.endswith(".zatca.gov.sa"))


def _implementation(rule_id: str) -> tuple[str, str | None]:
    if rule_id in REGISTRY:
        impl = REGISTRY[rule_id]
        return f"IMPLEMENTED_{impl.coverage.value}", impl.note
    if rule_id in NOT_IMPLEMENTED:
        item = NOT_IMPLEMENTED[rule_id]
        return f"NOT_IMPLEMENTED_{item['status']}", item["reason"]
    return "NOT_IMPLEMENTED", None


def build_corpus() -> dict[str, RuleEvidence]:
    docs = documents()
    xml_doc = docs["SRC-XML-1.2"]
    dd_doc = docs["SRC-DD-2023-05-19"]
    terms_by_rule: dict[str, list[dict]] = {}
    for term in data_dictionary():
        for rule_id in term["en16931_rules"] + term["ksa_rules"]:
            terms_by_rule.setdefault(rule_id, []).append(term)

    corpus: dict[str, RuleEvidence] = {}
    for rule_id, rule in official_rules().items():
        terms = terms_by_rule.get(rule_id, [])
        related = tuple(
            RelatedTerm(t["term_id"], t["name"], t["ubl_path"], t["ksa_status"], t["source_locator"]) for t in terms
        )
        sources = [
            EvidenceSource("SRC-XML-1.2", xml_doc["title"], xml_doc["version"], xml_doc["date"], rule["section"], str(rule["pdf_page"]), xml_doc["url"])
        ]
        if terms:
            rows = ", ".join(str(t["row"]) for t in terms[:12])
            sources.append(
                EvidenceSource("SRC-DD-2023-05-19", dd_doc["title"], dd_doc["version"], dd_doc["date"], f"Data dictionary rows {rows}", None, dd_doc["url"])
            )
        implementation, note = _implementation(rule_id)
        text = "\n".join(
            [
                f"{rule_id} ({rule['family']})",
                rule["message"],
                rule["official_text"],
                " ".join(f"{t['term_id'] or ''} {t['name']}" for t in terms),
            ]
        )
        corpus[rule_id] = RuleEvidence(
            chunk_id=f"rule::{rule_id}",
            rule_id=rule_id,
            family=rule["family"],
            message=rule["message"],
            official_text=rule["official_text"],
            implementation=implementation,
            implementation_note=note,
            sources=tuple(sources),
            related_terms=related,
            official_severity=sdk_severity(rule_id),
            retrieval_text=text,
        )
    sec_doc = docs["SRC-SEC-1.2"]
    for rule_id, rule in security_requirements().items():
        implementation, note = _implementation(rule_id)
        corpus[rule_id] = RuleEvidence(
            chunk_id=f"rule::{rule_id}",
            rule_id=rule_id,
            family=rule["family"],
            message=rule["message"],
            official_text=rule["quote"],
            implementation=implementation,
            implementation_note=note,
            sources=(EvidenceSource("SRC-SEC-1.2", sec_doc["title"], sec_doc["version"], sec_doc["date"], rule["section"], str(rule["pdf_page"]), sec_doc["url"]),),
            retrieval_text=f"{rule_id} {rule['family']} cryptographic stamp signature QR code XAdES\n{rule['message']}\n{rule['quote']}",
        )
    xsd = xsd_source()
    corpus[XSD_RULE_ID] = RuleEvidence(
        chunk_id=f"rule::{XSD_RULE_ID}",
        rule_id=XSD_RULE_ID,
        family="XSD",
        message="The invoice must be well-formed XML that is valid against the UBL 2.1 Invoice schema.",
        official_text="The XML schemas used are: UBL Invoice 2.1 (main schema) with the target namespace urn:oasis:names:specification:ubl:schema:xsd:Invoice-2 and the OASIS UBL 2.1 common schemas.",
        implementation="IMPLEMENTED_FULL",
        implementation_note="Validated with the OASIS UBL 2.1 XSD set stored in resources/ubl21 (checksums in its README).",
        sources=(EvidenceSource(xsd.source_id, xsd.title, xsd.version, xml_doc["date"], xsd.section, str(xsd.pdf_page), xsd.url),),
        retrieval_text="UBL 2.1 XSD schema validation well-formed XML element order",
    )
    for evidence in corpus.values():
        for source in evidence.sources:
            if not trusted_zatca_url(source.url):
                raise RetrievalError(f"Untrusted source URL for {evidence.rule_id}: {source.url}")
    return corpus


class VerifiedRuleRetriever:
    def __init__(self, glossary_path: Path = DEFAULT_GLOSSARY) -> None:
        self._rules = build_corpus()
        glossary = yaml.safe_load(glossary_path.read_text(encoding="utf-8"))
        if glossary.get("authority") != "INTERNAL_QUERY_EXPANSION_ONLY":
            raise RetrievalError("The Arabic glossary must be marked as internal query expansion only.")
        self._glossary = {_normalize(key): value for key, value in glossary["terms"].items()}
        self._documents = {rule_id: _tokens(e.retrieval_text + " " + " ".join([rule_id] * 4)) for rule_id, e in self._rules.items()}
        self._document_frequency = Counter(token for tokens in self._documents.values() for token in set(tokens))
        self._average_length = sum(map(len, self._documents.values())) / len(self._documents)

    @property
    def rule_ids(self) -> tuple[str, ...]:
        return tuple(self._rules)

    def evidence(self, rule_id: str) -> RuleEvidence | None:
        return self._rules.get(rule_id.strip().upper())

    def retrieve_rule(self, rule_id: str) -> RetrievalResponse:
        evidence = self.evidence(rule_id)
        hits = () if evidence is None else (RetrievalHit(1, 1.0, "exact_rule_id", evidence),)
        return RetrievalResponse(rule_id, "exact_rule_id", True, hits)

    def expand_query(self, query: str) -> list[str]:
        tokens = _tokens(query)
        normalized = _normalize(query)
        for phrase, expansion in self._glossary.items():
            if phrase in normalized:
                tokens.extend(_tokens(expansion))
        return tokens

    def search(self, query: str, top_k: int = 5) -> RetrievalResponse:
        if not query or not query.strip():
            raise RetrievalError("Search query must not be empty.")
        if not 1 <= top_k <= 50:
            raise RetrievalError("top_k must be between 1 and 50.")
        direct = re.findall(r"\bBR-[A-Z0-9-]+\b", query.upper())
        query_counts = Counter(self.expand_query(query))
        scored: list[tuple[float, str]] = []
        total = len(self._documents)
        for rule_id, tokens in self._documents.items():
            frequencies = Counter(tokens)
            score = 0.0
            for token, query_frequency in query_counts.items():
                frequency = frequencies.get(token, 0)
                if not frequency:
                    continue
                df = self._document_frequency[token]
                idf = math.log(1 + (total - df + 0.5) / (df + 0.5))
                denominator = frequency + 1.5 * (1 - 0.75 + 0.75 * len(tokens) / self._average_length)
                score += idf * (frequency * 2.5 / denominator) * query_frequency
            if rule_id in direct:
                score += 100.0
            if score > 0:
                scored.append((score, rule_id))
        scored.sort(key=lambda item: (-item[0], item[1]))
        hits = tuple(
            RetrievalHit(rank, round(score, 6), "bm25_lexical", self._rules[rule_id])
            for rank, (score, rule_id) in enumerate(scored[:top_k], start=1)
        )
        return RetrievalResponse(query, "bm25_lexical", True, hits)
