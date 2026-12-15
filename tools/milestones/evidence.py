"""Milestone evidence packages and the on-chain proof hash.

Produces a proof JSON that contains only: the milestone title, category,
a pseudonymous talent reference, an approximate date, and for each piece of
evidence its type, issuer and SHA-256 fingerprint (or a public link). The
evidence files themselves, their file names and any personal data stay
off-chain and off IPFS.

ABOUT THE HASH: Python's standard library has no keccak-256, so the proof hash
is SHA-256 of the canonical JSON bytes (keys sorted, no spaces, UTF-8). The
on-chain ``proofHash`` field (bytes32) stores this SHA-256 value as
``0x`` + 64 hex characters. That is valid: bytes32 is any 32-byte
fingerprint, and anyone can re-check it with ``sha256sum proof.json``.
The ``proof.json`` written by this tool IS the canonical bytes, so the file's
SHA-256 equals the proofHash.
"""

from __future__ import annotations

import hashlib
import json
import os
from typing import List, Optional

from .categories import CATEGORY_KEYS, CATEGORY_LABELS, ValidationError, category_index, check_evidence
from .consent import validate_consent_record
from .privacy import ACHIEVED_ON_RE, TALENT_REF_RE, URL_OK_RE, scan_text

PROOF_SCHEMA = "talent-token/milestone-proof"
PROOF_SCHEMA_VERSION = 1
HASH_ALGORITHM = "sha256(canonical-json)"
MAX_TITLE = 80  # matches the on-chain name/title limit used by JourneyPass


def canonical_json(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def proof_hash(proof: dict) -> str:
    """bytes32 value for the on-chain proofHash field: 0x + sha256(canonical JSON)."""
    return "0x" + sha256_hex(canonical_json(proof))


def _file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_evidence_package(title: str, category: str, talent_ref: str, evidence: List[dict],
                           achieved_on: Optional[str] = None, consent: Optional[dict] = None,
                           base_dir: Optional[str] = None) -> dict:
    """Validate evidence against the category checklist and build the proof package.

    Each evidence item: {"type": ..., "issuer": ... (when required), and "file": path and/or "uri": https/ipfs link}.
    Raises ValidationError listing every problem.
    """
    problems = []
    title = str(title or "").strip()
    if not title:
        problems.append("title is required")
    elif len(title) > MAX_TITLE or '"' in title:
        problems.append(f"title must be at most {MAX_TITLE} characters with no double quotes")
    problems += [f"title: {v['message']}" for v in scan_text(title, "title")]
    try:
        cat_index = category_index(category)
    except ValidationError as e:
        problems.append(str(e))
        cat_index = None
    if not TALENT_REF_RE.match(str(talent_ref or "")):
        problems.append("talent_ref must be a pseudonymous id (letters, digits, _ or -), never a name or email")
    if achieved_on is not None and not ACHIEVED_ON_RE.match(str(achieved_on)):
        problems.append("achieved_on must be YYYY, YYYY-MM or YYYY-MM-DD")
    if consent is not None:
        cp = validate_consent_record(consent)
        if cp or consent.get("status") != "active":
            problems.append("the talent's consent is not active (withdrawn or invalid); no milestone may be published")
    if not evidence:
        problems.append("at least one evidence item is required")

    items = []
    for i, ev in enumerate(evidence or []):
        if not isinstance(ev, dict):
            problems.append(f"evidence[{i}] must be an object")
            continue
        out = {"type": str(ev.get("type", "")).strip()}
        if str(ev.get("issuer", "")).strip():
            out["issuer"] = str(ev["issuer"]).strip()
            problems += [f"evidence[{i}].issuer: {v['message']}" for v in scan_text(out["issuer"])]
        if ev.get("file"):
            path = ev["file"] if os.path.isabs(ev["file"]) or not base_dir else os.path.join(base_dir, ev["file"])
            if not os.path.isfile(path):
                problems.append(f"evidence[{i}]: file not found")
            else:
                out["sha256"] = _file_sha256(path)
                out["bytes"] = os.path.getsize(path)
        if ev.get("uri"):
            if not URL_OK_RE.match(str(ev["uri"])):
                problems.append(f"evidence[{i}].uri must start with https:// or ipfs://")
            else:
                problems += [f"evidence[{i}].uri: {v['message']}" for v in scan_text(str(ev["uri"]))]
                out["uri"] = str(ev["uri"])
        if not ev.get("file") and not ev.get("uri"):
            problems.append(f"evidence[{i}] needs a file (hashed locally) or a public https/ipfs uri")
        items.append(out)
    if cat_index is not None:
        problems += check_evidence(category, [{"type": it["type"], "issuer": it.get("issuer", "")} for it in items])
    if problems:
        raise ValidationError("evidence package rejected: " + "; ".join(problems))

    items.sort(key=lambda it: (it["type"], it.get("sha256", ""), it.get("uri", "")))
    proof = {
        "schema": PROOF_SCHEMA,
        "schema_version": PROOF_SCHEMA_VERSION,
        "talent_ref": str(talent_ref),
        "title": title,
        "category": category,
        "category_index": cat_index,
        "category_label": CATEGORY_LABELS[category],
        "evidence": items,
        "hash_algorithm": HASH_ALGORITHM,
    }
    if achieved_on:
        proof["achieved_on"] = str(achieved_on)
    digest = proof_hash(proof)
    return {
        "proof": proof,
        "proof_json_canonical": canonical_json(proof).decode("utf-8"),
        "on_chain": {
            "proofHash": digest,
            "hash_algorithm": HASH_ALGORITHM,
            "proofURI": "ipfs://<CID of proof.json after you upload it>",
            "note": "proofHash (bytes32) = SHA-256 of proof.json exactly as written. No personal data is included.",
        },
    }


def write_package(package: dict, out_dir: str) -> dict:
    """Write proof.json (canonical bytes) and package.json; returns their paths."""
    os.makedirs(out_dir, exist_ok=True)
    proof_path = os.path.join(out_dir, "proof.json")
    with open(proof_path, "wb") as f:
        f.write(canonical_json(package["proof"]))
    pkg_path = os.path.join(out_dir, "package.json")
    with open(pkg_path, "w", encoding="utf-8") as f:
        json.dump({"on_chain": package["on_chain"], "proof": package["proof"]}, f, indent=2, sort_keys=True)
        f.write("\n")
    return {"proof": proof_path, "package": pkg_path}


def verify_proof_file(path: str, expected_hash: str) -> bool:
    with open(path, "rb") as f:
        data = f.read()
    return ("0x" + sha256_hex(data)) == str(expected_hash).lower()


__all__ = ["build_evidence_package", "write_package", "verify_proof_file", "proof_hash", "canonical_json",
           "CATEGORY_KEYS"]
