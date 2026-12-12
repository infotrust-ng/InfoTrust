"""The private-text loader skips only when unconfigured and fails on any bad copy."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent


@pytest.fixture
def source(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("snapshot_source_under_test", HERE / "snapshot_source.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    full = {"provenance": {"note": "synthetic test pages"},
            "documents": [{"id": f"doc-{i}", "title": f"Synthetic page {i}", "text": f"Synthetic notice number {i}.",
                           "text_sha256": hashlib.sha256(f"Synthetic notice number {i}.".encode()).hexdigest()}
                          for i in range(3)]}
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(module.make_manifest(full)))
    private = tmp_path / "private.json"
    private.write_text(json.dumps(full))
    monkeypatch.setattr(module, "MANIFEST", manifest)
    monkeypatch.delenv(module.ENV, raising=False)
    return module, full, private, tmp_path


def test_manifest_holds_no_text_and_keeps_hashes(source):
    module, full, _, _ = source
    manifest = module.load_manifest()
    assert all(doc["text"] is None for doc in manifest["documents"])
    assert [d["text_sha256"] for d in manifest["documents"]] == [d["text_sha256"] for d in full["documents"]]


def test_unset_means_unavailable(source):
    module, *_ = source
    with pytest.raises(module.SnapshotTextUnavailable):
        module.load_snapshot()


def test_valid_private_copy_is_merged(source, monkeypatch):
    module, full, private, _ = source
    monkeypatch.setenv(module.ENV, str(private))
    assert [d["text"] for d in module.load_snapshot()["documents"]] == [d["text"] for d in full["documents"]]


@pytest.mark.parametrize("kind", ["missing", "directory", "not_json", "tampered", "incomplete"])
def test_configured_but_unusable_copy_fails_loudly(source, monkeypatch, kind):
    module, full, private, tmp = source
    target = {"missing": tmp / "nope.json", "directory": tmp}.get(kind, private)
    if kind == "not_json":
        private.write_text("{not json")
    elif kind == "tampered":
        full["documents"][1]["text"] += " Edited."
        private.write_text(json.dumps(full))
    elif kind == "incomplete":
        full["documents"].pop()
        private.write_text(json.dumps(full))
    monkeypatch.setenv(module.ENV, str(target))
    with pytest.raises(module.SnapshotTextInvalid):
        module.load_snapshot()


def test_make_manifest_rejects_text_that_does_not_match_its_hash(source):
    module, full, _, _ = source
    full["documents"][0]["text"] = "changed"
    with pytest.raises(ValueError):
        module.make_manifest(full)
