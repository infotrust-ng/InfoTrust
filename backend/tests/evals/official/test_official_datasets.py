"""The organisers' synthetic data: integrity, schema, and isolation from real evidence."""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[2]


def _load(name):
    spec = importlib.util.spec_from_file_location(f"official_{name}", HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve their module through sys.modules
    spec.loader.exec_module(module)
    return module


datasets = _load("datasets")


def test_repository_copies_are_byte_identical_to_the_organisers_files():
    for name, path in datasets.REPO_COPIES.items():
        assert datasets.sha256(path) == datasets.PINNED[name], name


def test_altered_file_is_refused(tmp_path):
    shutil.copy(datasets.REPO_COPIES["misinformation_claims_synthetic.jsonl"], tmp_path / "misinformation_claims_synthetic.jsonl")
    with (tmp_path / "misinformation_claims_synthetic.jsonl").open("a") as fh:
        fh.write(json.dumps({"claim_id": "X", "text": "added", "label": "true"}) + "\n")
    with pytest.raises(datasets.DatasetError):
        datasets.load_claims(tmp_path)


def test_claims_schema_and_known_properties():
    rows, validation = datasets.load_claims()
    assert validation.rows == 300 and validation.problems == []
    assert {r["label"] for r in rows} == datasets.CLAIM_LABELS
    # Every claim comes from one of the generator's templates, which alone fixes its label.
    structures = [datasets.organiser_claim_template(r["text"]) for r in rows]
    assert all(structures)
    assert all(s["template_label"] == r["label"] for s, r in zip(structures, rows))
    assert all(r["note"].startswith("Fully synthetic") for r in rows)


def test_faq_has_five_languages_and_no_answers():
    rows, validation = datasets.load_faq()
    assert len(rows) == 20
    assert all(r[lang].strip() for r in rows for lang in datasets.FAQ_LANGUAGES)
    assert all(not r["answer_en"].strip() for r in rows)  # no QA ground truth is supplied


def test_application_code_never_reads_the_organiser_data():
    """Synthetic benchmark data stays in tests/: nothing under app/ loads it or its parser."""
    app = BACKEND / "app"
    for needle in ("misinformation_claims_synthetic", "voter_info_faq_multilingual", "tests.evals", "tests/evals",
                   "organiser_claim_template", "data/synthetic"):
        hits = subprocess.run(["grep", "-rl", "--include=*.py", needle, str(app)], capture_output=True, text=True).stdout
        assert hits == "", f"{needle} referenced by application code: {hits}"


def test_synthetic_documents_never_produce_a_verdict_even_if_approved_or_mistyped():
    runner = _load("run_official_eval")
    claims, _ = datasets.load_claims()
    synthetic = runner.e4_factcheck_safety(claims)
    mistyped = runner.e4_factcheck_safety(claims, source_type="official")
    control = runner.e4_factcheck_safety(claims, source_type="official", markers=False)
    assert synthetic["definitive_verdicts"] == 0 and synthetic["judge_calls"] == 0 and not synthetic["errors"]
    assert mistyped["definitive_verdicts"] == 0 and mistyped["judge_calls"] == 0
    # The control proves the test is sensitive: without synthetic markers the judge is reached.
    assert control["judge_calls"] > 0
