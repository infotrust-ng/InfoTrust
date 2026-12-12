"""Load and validate the AI4Elections organisers' synthetic data pack, unmodified.

Source: ``data/synthetic/`` of https://github.com/Rise-Networks-AI-Labs/-AI4Elections-Hackathon at
commit ``47ea94a`` (identical in the InfoTrust submission fork). Licence per the organisers' README:
synthetic data CC BY 4.0, (c) Rise Networks. **All rows are fictional**; nothing here is election
information, and none of it may enter the evidence corpus or be shown as a real claim or result.

Two files are used by InfoTrust's Track 1 evaluation (copies kept byte-identical in this repository):
- ``misinformation_claims_synthetic.jsonl`` (``tests/evals/track1/official/``);
- ``voter_info_faq_multilingual.csv`` (``tests/evals/official/data/``).
The other six files serve Tracks 2-5 and are only inventoried (checksums, row counts).
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVALS = HERE.parent
UPSTREAM = "Rise-Networks-AI-Labs/-AI4Elections-Hackathon@47ea94a0323539124674811ed6ada21f1d6faf81"

# Full SHA-256 of every file in the organisers' data/synthetic at 47ea94a.
PINNED = {
    "DATA_DICTIONARY.md": "3c23671ba6390df47f60606c3632c426ae4ccb74385e9909be54a3e1cefafb51",
    "accessibility_barriers_survey_synthetic.csv": "ab69df6ed0e05c3c3b93e5a44d0307965165e255fb2495c0e5745f2545caf77a",
    "anomaly_labels_HELD_OUT.csv": "acefc1b42d2fcf63c990fce66535eb8127be4033408719730e7dd79dd17fd1e5",
    "incident_reports_synthetic.csv": "d2baf87302781853c5646dfbafcdcf9a3f580bb034d6dd0c04366b7a9dd0c878",
    "logistics_deliveries_synthetic.csv": "85bc694ac294d3bedc1e0ae424b306f435b2ffa67cc041030abc86481ca36370",
    "misinformation_claims_synthetic.jsonl": "dfa28c6b779bc1d5b53cd55ed9d495e59cd895e945c119b5fb485403ead9881e",
    "polling_units_synthetic.csv": "048f894f7fcb7b5adf96683b15dc96d83a64748e557426494951cec9de199195",
    "results_synthetic.csv": "7890642a9dfefdcd50a0ca82cf28aa413896f92fa90c28d29939e59a08785a66",
    "voter_info_faq_multilingual.csv": "53db6b7655999446945b45aa42f0645f9302040ba78564d1cd06c6f70046a183",
}
REPO_COPIES = {
    "misinformation_claims_synthetic.jsonl": EVALS / "track1" / "official" / "misinformation_claims_synthetic.jsonl",
    "voter_info_faq_multilingual.csv": HERE / "data" / "voter_info_faq_multilingual.csv",
}
# Track mapping from the organisers' DATA_DICTIONARY.md; ``infotrust_use`` is this team's decision.
INVENTORY = {
    "misinformation_claims_synthetic.jsonl": {"tracks": [1], "infotrust_use": "triage, duplicate matching, fact-check safety"},
    "voter_info_faq_multilingual.csv": {"tracks": [3], "infotrust_use": "cross-lingual question matching (no answers supplied)"},
    "incident_reports_synthetic.csv": {"tracks": [5, 4], "infotrust_use": "not used (incident reporting is outside InfoTrust)"},
    "results_synthetic.csv": {"tracks": [2, 4], "infotrust_use": "not used (results analytics; must never be shown as results)"},
    "anomaly_labels_HELD_OUT.csv": {"tracks": [2], "infotrust_use": "not used (Track 2 answer key)"},
    "polling_units_synthetic.csv": {"tracks": [2, 3, 5], "infotrust_use": "not used"},
    "logistics_deliveries_synthetic.csv": {"tracks": [2, 5], "infotrust_use": "not used"},
    "accessibility_barriers_survey_synthetic.csv": {"tracks": [3, 4], "infotrust_use": "not used"},
}

CLAIM_LABELS = {"true", "false", "misleading", "unverifiable"}
CLAIM_LANGUAGES = {"en", "pcm"}
CHANNELS = {"whatsapp", "sms", "x_post", "facebook", "tiktok_caption"}
FAQ_LANGUAGES = ("en", "pcm_draft", "ha", "yo", "ig")


class DatasetError(ValueError):
    """An organiser file is missing, altered or malformed."""


@dataclass
class Validation:
    file: str
    sha256: str
    pinned: bool
    rows: int
    problems: list[str] = field(default_factory=list)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def resolve(name: str, data_dir: Path | None = None) -> Path:
    path = (data_dir / name) if data_dir else REPO_COPIES.get(name)
    if path is None or not path.is_file():
        raise DatasetError(f"{name}: not found ({path}); pass --data-dir pointing at the fork's data/synthetic")
    return path


def verify(name: str, data_dir: Path | None = None) -> Path:
    path = resolve(name, data_dir)
    digest = sha256(path)
    if digest != PINNED[name]:
        raise DatasetError(f"{name}: SHA-256 {digest} differs from the organisers' file {PINNED[name]}")
    return path


def load_claims(data_dir: Path | None = None) -> tuple[list[dict], Validation]:
    path = verify("misinformation_claims_synthetic.jsonl", data_dir)
    rows, problems, seen = [], [], set()
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"line {n}: invalid JSON ({exc.msg})")
            continue
        missing = {"claim_id", "text", "label", "language", "channel", "synthetic_media_attached", "spread_score"} - set(row)
        if missing:
            problems.append(f"{row.get('claim_id', n)}: missing {sorted(missing)}")
            continue
        if row["claim_id"] in seen:
            problems.append(f"{row['claim_id']}: duplicate id")
        seen.add(row["claim_id"])
        if row["label"] not in CLAIM_LABELS:
            problems.append(f"{row['claim_id']}: unknown label {row['label']!r}")
        if row["language"] not in CLAIM_LANGUAGES:
            problems.append(f"{row['claim_id']}: unknown language {row['language']!r}")
        if row["channel"] not in CHANNELS:
            problems.append(f"{row['claim_id']}: unknown channel {row['channel']!r}")
        if not isinstance(row["spread_score"], int) or not 1 <= row["spread_score"] <= 100:
            problems.append(f"{row['claim_id']}: spread_score out of range")
        if not str(row["text"]).strip():
            problems.append(f"{row['claim_id']}: empty text")
        rows.append(row)
    return rows, Validation("misinformation_claims_synthetic.jsonl", sha256(path), True, len(rows), problems)


def load_faq(data_dir: Path | None = None) -> tuple[list[dict], Validation]:
    path = verify("voter_info_faq_multilingual.csv", data_dir)
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    problems = []
    for row in rows:
        for lang in FAQ_LANGUAGES:
            if not (row.get(lang) or "").strip():
                problems.append(f"{row['faq_id']}: empty {lang}")
        if not (row.get("answer_en") or "").strip():
            problems.append(f"{row['faq_id']}: answer_en empty (organiser placeholder; no QA ground truth)")
    return rows, Validation("voter_info_faq_multilingual.csv", sha256(path), True, len(rows), problems)


def inventory(data_dir: Path) -> list[dict]:
    """Checksums and row counts of every organiser file in ``data_dir`` (the fork's data/synthetic)."""
    out = []
    for name, digest in PINNED.items():
        path = data_dir / name
        if not path.is_file():
            out.append({"file": name, "present": False})
            continue
        actual = sha256(path)
        text = path.read_text(encoding="utf-8")
        rows = sum(1 for line in text.splitlines() if line.strip())
        if name.endswith(".csv"):
            rows -= 1  # header
        out.append({"file": name, "present": True, "sha256": actual, "matches_upstream": actual == digest,
                    "rows": rows if not name.endswith(".md") else None, **INVENTORY.get(name, {})})
    return out


# --------------------------------------------------------------------------- claim structure
# The organisers' generator (tools/generate_synthetic_data.py) builds every claim from one of
# nine templates and a place slot. These patterns recover that structure so duplicate / not-
# duplicate relations can be DERIVED for the matching evaluation. They are evaluation-side only
# and must never be imported by application code.
_PLACE = r"(?P<place>[A-Z][A-Za-z ]+? LGA-\d+)"
_SUBJECT = (r"(?P<subject>the polling unit in " + _PLACE + r"|the voter register in " + _PLACE.replace("place", "p2")
            + r"|ballot papers in " + _PLACE.replace("place", "p3") + r"|results collation in "
            + _PLACE.replace("place", "p4") + r"|the new voting app)")
TEMPLATES = [
    ("F1", "false", r"BREAKING: " + _SUBJECT + r" has been cancelled, stay at home\."),
    ("F2", "false", r"Voting has been moved to next week in " + _PLACE + r", share to warn others\."),
    ("F3", "false", r"Anyone who posts a photo of their ballot gets a cash reward\."),
    ("M1", "misleading", r"Turnout was low in " + _PLACE + r", this proves the whole process is rigged\."),
    ("M2", "misleading", r"One delayed delivery in " + _PLACE + r" means the entire election is compromised\."),
    ("T1", "true", r"Materials for " + _PLACE + r" arrived two hours late according to the observer group\."),
    ("T2", "true", r"Polling unit in " + _PLACE + r" opened on schedule, per the observer checklist\."),
    ("U1", "unverifiable", r"My cousin says " + _SUBJECT + r" has a problem, nobody knows what\."),
    ("U2", "unverifiable", r"I heard something is wrong with " + _SUBJECT + r"\."),
]
_COMPILED = [(tid, label, re.compile(r"^" + pattern + r"$")) for tid, label, pattern in TEMPLATES]


def organiser_claim_template(text: str) -> dict | None:
    """Template id, label implied by the template, subject kind and place; None if no template fits."""
    for tid, label, pattern in _COMPILED:
        m = pattern.match(text)
        if not m:
            continue
        groups = {k: v for k, v in m.groupdict().items() if v}
        place = next((groups[k] for k in ("place", "p2", "p3", "p4") if k in groups), None)
        subject = groups.get("subject", "")
        kind = next((k for k in ("polling unit", "voter register", "ballot papers", "results collation",
                                 "new voting app") if k in subject), None)
        return {"template": tid, "template_label": label, "subject": kind, "place": place}
    return None
