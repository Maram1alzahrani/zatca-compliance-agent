"""Generate the synthetic benchmark, run the engine, and score it.

Dataset (data/synthetic/v2):
  * clean/    every scenario x seeds; expected: no rule fails (false-positive probe)
  * mutated/  every rule-targeted mutation x seeds; expected: the target rule fails
  * chains/   ordered sequences whose PIH links to the previous invoice hash
Labels live in data/ground_truth/v2/labels.jsonl, apart from the XML inputs.

This is an in-family test: the generator, the mutations and the engine were
written from the same documents by the same author. It shows that each rule
fires when its condition is broken and stays silent on conforming documents;
it does not show agreement with the official ZATCA SDK. Use
scripts/run_external_sdk_benchmark.py for that.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from src.corrections import DERIVABLE_RULES, CorrectionEngine
from src.datasets.builder import build_invoice, chain, to_bytes
from src.datasets.mutations import MUTATIONS, build_mutated
from src.datasets.scenarios import SCENARIOS
from src.security import INITIAL_PIH, invoice_hash, matches_previous
from src.parsers import NS, parse_invoice
from src.validators import CheckStatus, implemented_rule_ids, validate_invoice


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "synthetic" / "v2"
LABELS = ROOT / "data" / "ground_truth" / "v2" / "labels.jsonl"
RESULTS = ROOT / "evaluation" / "results"
VALIDATION_DATE = date(2026, 11, 29)


def generate(seeds: int = 3) -> list[dict]:
    if DATA.exists():
        shutil.rmtree(DATA)
    for sub in ("clean", "mutated", "chains"):
        (DATA / sub).mkdir(parents=True)
    labels = []
    for name, factory in SCENARIOS.items():
        for seed in range(seeds):
            path = DATA / "clean" / f"{name}__{seed}.xml"
            path.write_bytes(to_bytes(build_invoice(factory(seed))))
            labels.append({"file": str(path.relative_to(ROOT)), "kind": "clean", "scenario": name, "seed": seed, "expected_failures": []})
    for mutation in MUTATIONS:
        for seed in range(seeds):
            path = DATA / "mutated" / f"{mutation.mutation_id}__{seed}.xml"
            path.write_bytes(to_bytes(build_mutated(mutation, seed)))
            labels.append(
                {
                    "file": str(path.relative_to(ROOT)),
                    "kind": "mutated",
                    "scenario": mutation.scenario,
                    "seed": seed,
                    "mutation_id": mutation.mutation_id,
                    "target_rule": mutation.target,
                    "description": mutation.description,
                    "derivable": mutation.target in DERIVABLE_RULES,
                }
            )
    sequence = [SCENARIOS[name](i) for i, name in enumerate(["standard_invoice", "simplified_invoice", "standard_credit_note", "with_document_allowance_and_charge", "simplified_summary"])]
    for index, root in enumerate(chain(sequence), start=1):
        path = DATA / "chains" / f"chain_a_{index:02d}.xml"
        path.write_bytes(to_bytes(root))
    LABELS.parent.mkdir(parents=True, exist_ok=True)
    LABELS.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in labels), encoding="utf-8")
    manifest = {
        "generator": "src/datasets (builder, scenarios, mutations)",
        "seeds": seeds,
        "files": {
            str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(DATA.rglob("*.xml"))
        },
    }
    (DATA / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return labels


def verify_chain(paths: list[Path]) -> dict:
    results = []
    previous_root = None
    for path in paths:
        root = parse_invoice(path).document.getroot()
        pih = root.xpath("cac:AdditionalDocumentReference[cbc:ID='PIH']/cac:Attachment/cbc:EmbeddedDocumentBinaryObject/text()", namespaces=NS)
        pih = pih[0].strip() if pih else ""
        ok = pih == INITIAL_PIH if previous_root is None else matches_previous(pih, previous_root)
        results.append({"file": path.name, "linked": ok, "hash": invoice_hash(root)})
        previous_root = root
    return {"invoices": len(results), "all_linked": all(r["linked"] for r in results), "links": results}


def evaluate(labels: list[dict]) -> dict:
    engine = CorrectionEngine()
    rule_hits: dict[str, Counter] = defaultdict(Counter)
    clean_false_positives: Counter = Counter()
    clean_total = clean_pass = 0
    mutated_total = target_detected = 0
    extra_failures: Counter = Counter()
    correction = Counter()
    misses = []
    with tempfile.TemporaryDirectory() as tmp:
        for item in labels:
            path = ROOT / item["file"]
            report = validate_invoice(path, validation_date=VALIDATION_DATE)
            failed = {c.rule_id for c in report.checks if c.status is CheckStatus.FAIL}
            not_run = {c.rule_id for c in report.checks if c.status is CheckStatus.NOT_RUN}
            if item["kind"] == "clean":
                clean_total += 1
                clean_pass += report.selected_checks_pass
                for rule_id in failed | not_run:
                    clean_false_positives[rule_id] += 1
                continue
            mutated_total += 1
            target = item["target_rule"]
            detected = target in failed
            target_detected += detected
            rule_hits[target]["cases"] += 1
            rule_hits[target]["detected"] += detected
            if not detected:
                misses.append({"file": item["file"], "target": target})
            for rule_id in failed - {target}:
                extra_failures[rule_id] += 1
            proposal = engine.propose(path, report)
            if item["derivable"]:
                correction["derivable_cases"] += 1
                if proposal.eligible:
                    correction["proposed"] += 1
                    output = Path(tmp) / (path.stem + ".corrected.xml")
                    before = hashlib.sha256(path.read_bytes()).hexdigest()
                    engine.apply(path, proposal, output)
                    after = validate_invoice(output, validation_date=VALIDATION_DATE)
                    correction["revalidated_clean"] += after.selected_checks_pass
                    correction["original_unchanged"] += hashlib.sha256(path.read_bytes()).hexdigest() == before
            else:
                correction["non_derivable_cases"] += 1
                correction["non_derivable_blocked"] += not proposal.eligible

    implemented = implemented_rule_ids()
    untested = sorted(set(implemented) - set(rule_hits))
    official_tested = len(set(implemented) & set(rule_hits))
    return {
        "validation_date": VALIDATION_DATE.isoformat(),
        "implemented_rules": len(implemented),
        "rules_with_negative_tests": official_tested,
        "xsd_negative_tests": "UBL-2.1-XSD" in rule_hits,
        "rules_without_negative_tests": untested,
        "clean_documents": {"total": clean_total, "passed": clean_pass, "false_positive_rules": dict(clean_false_positives)},
        "mutated_documents": {
            "total": mutated_total,
            "target_detected": target_detected,
            "target_recall": round(target_detected / mutated_total, 4) if mutated_total else 0.0,
            "misses": misses,
            "co_failing_rules_top": extra_failures.most_common(15),
        },
        "per_rule": {rule_id: dict(counter) for rule_id, counter in sorted(rule_hits.items())},
        "corrections": dict(correction),
    }


def run(seeds: int = 3) -> dict:
    labels = generate(seeds)
    result = evaluate(labels)
    result["hash_chain"] = verify_chain(sorted((DATA / "chains").glob("*.xml")))
    result["dataset_labels"] = str(LABELS.relative_to(ROOT))
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "evaluation_v2.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (RESULTS / "evaluation_v2.md").write_text(render_markdown(result), encoding="utf-8")
    return result


def render_markdown(result: dict) -> str:
    clean = result["clean_documents"]
    mutated = result["mutated_documents"]
    corr = result["corrections"]
    chain_result = result["hash_chain"]
    lines = [
        "# Evaluation v2 (synthetic, in-family)",
        "",
        f"Validation date: {result['validation_date']}",
        "",
        "| Measure | Result |",
        "| --- | --- |",
        f"| Implemented rules (section 13 + Security Features Standard) | {result['implemented_rules']} of 191 |",
        f"| Rules with at least one negative test | {result['rules_with_negative_tests']} |",
        f"| Conforming documents passing every rule | {clean['passed']} / {clean['total']} |",
        f"| Mutations whose target rule fired | {mutated['target_detected']} / {mutated['total']} ({mutated['target_recall']:.2%}) |",
        f"| Derivable mutations corrected and re-validated clean | {corr.get('revalidated_clean', 0)} / {corr.get('derivable_cases', 0)} |",
        f"| Non-derivable mutations correctly refused auto-correction | {corr.get('non_derivable_blocked', 0)} / {corr.get('non_derivable_cases', 0)} |",
        f"| Originals unchanged after correction | {corr.get('original_unchanged', 0)} / {corr.get('proposed', 0)} |",
        f"| Hash chain (PIH links to previous invoice) | {'all linked' if chain_result['all_linked'] else 'BROKEN'} over {chain_result['invoices']} invoices |",
        "",
        "## How to read this",
        "",
        "The generator, mutations and engine were all written from the same ZATCA documents, so these numbers show that each rule fires when its condition is broken and stays silent on conforming documents. They do not show agreement with the official ZATCA SDK; run `scripts/run_external_sdk_benchmark.py` on SDK samples for that.",
        "",
        "Rules that most often fail together with a target (expected consequences, such as totals after a line amount changes):",
        "",
    ]
    lines += [f"- {rule_id}: {count}" for rule_id, count in mutated["co_failing_rules_top"]]
    lines.append("")
    return "\n".join(lines)
