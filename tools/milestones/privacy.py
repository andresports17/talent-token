"""Privacy linter for PUBLIC profile JSON (the file that goes to IPFS).

IPFS is public and permanent, so the rule is an allow-list: only whitelisted
public fields may appear, and every text value is scanned for personal data.
Rejected: email addresses, phone numbers, street addresses, dates of birth,
ID numbers (SSN, passport, licence...), exact GPS coordinates, and any field
that is not on the whitelist.

The linter is a safety net, not a guarantee: a human should still read a
profile before it is published.
"""

from __future__ import annotations

import re
from typing import Any, List

from .categories import CATEGORY_KEYS

# ---- whitelist -------------------------------------------------------------
PUBLIC_FIELDS = {
    "schema_version", "talent_ref", "display_name", "category", "level", "headline", "bio",
    "country", "image_uri", "links", "milestones", "consent_status", "visibility",
}
LINK_FIELDS = {"label", "url"}
MILESTONE_FIELDS = {"title", "category", "status", "achieved_on", "proof_hash", "proof_uri"}
LEVELS = {"local", "regional", "national", "international"}

# ---- detectors -------------------------------------------------------------
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
EMAIL_OBFUSCATED_RE = re.compile(r"\b[\w.+-]+\s*(\[at\]|\(at\)|\sat\s)\s*[\w-]+\s*(\[dot\]|\(dot\)|\sdot\s)\s*\w+", re.I)
PHONE_CANDIDATE_RE = re.compile(r"(?<![\w.])\+?\(?\d[\d\s().-]{7,}\d(?![\w])")
DATE_LIKE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$|^\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}$")
SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
ID_KEYWORD_RE = re.compile(
    r"\b(ssn|social security(?: number)?|passport(?: number| no)?|national id|id (?:no|number|#)|"
    r"driver'?s? licen[cs]e|licen[cs]e (?:no|number|#)|tax id)\b[\s:#.]*(?=[A-Z-]*\d)[A-Z0-9][A-Z0-9-]{4,}", re.I)
LONG_DIGITS_RE = re.compile(r"(?<![\w.])\d{8,}(?![\w])")
_STREET_WORDS = ("street", "st", "avenue", "ave", "road", "rd", "boulevard", "blvd", "lane", "ln", "drive", "dr",
                 "court", "ct", "way", "place", "pl", "terrace", "ter", "highway", "hwy", "circle", "cir",
                 "parkway", "pkwy", "trail", "trl")
_STREET_ALT = "|".join(sorted({w.title() for w in _STREET_WORDS} | {w.upper() for w in _STREET_WORDS}, key=len, reverse=True))
# "12 Main Street" / "400 Oak Avenue": number + capitalised words + street word.
STREET_RE = re.compile(r"\b\d{1,6}\s+(?:[NSEW]{1,2}\.?\s+)?(?:[A-Z0-9][A-Za-z0-9.'-]*\s+){1,5}?(?:" + _STREET_ALT + r")\b\.?")
PO_BOX_RE = re.compile(r"\bp\.?\s*o\.?\s*box\b|\b(?:apt|apartment|suite|unit)\s*#?\s*\d+", re.I)
STATE_ZIP_RE = re.compile(r"\b[A-Z]{2}\s+\d{5}(?:-\d{4})?\b")
DOB_TEXT_RE = re.compile(
    r"\b(born|birthday|date of birth|d\.?o\.?b\.?)\b[^.]{0,25}?(\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}|"
    r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}|\d{1,2}\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)|"
    r"\b(19|20)\d{2}\b)", re.I)
GPS_RE = re.compile(r"-?\d{1,3}\.\d{4,}\s*[,;\s]\s*-?\d{1,3}\.\d{4,}")
FORBIDDEN_KEY_RE = re.compile(
    r"(e_?mail|phone|mobile|tel(ephone)?|whatsapp|address|street|zip|postal|birth|dob|^age$|ssn|passport|"
    r"national_?id|id_?number|licen[cs]e|lat(itude)?$|^lng$|^lon(gitude)?$|gps|coord|geo|location_exact)", re.I)
URL_OK_RE = re.compile(r"^(https://|ipfs://)[^\s]+$")
PROOF_HASH_RE = re.compile(r"^0x[0-9a-f]{64}$")
TALENT_REF_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
ACHIEVED_ON_RE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")


def _v(path: str, rule: str, message: str) -> dict:
    return {"path": path, "rule": rule, "message": message}


def scan_text(text: str, path: str = "text") -> List[dict]:
    """Scan one free-text value for personal data."""
    out = []
    if EMAIL_RE.search(text) or EMAIL_OBFUSCATED_RE.search(text):
        out.append(_v(path, "email", "contains an email address"))
    if SSN_RE.search(text) or ID_KEYWORD_RE.search(text):
        out.append(_v(path, "id_number", "contains an ID number"))
    for m in PHONE_CANDIDATE_RE.finditer(text):
        s = m.group(0).strip()
        digits = re.sub(r"\D", "", s)
        if DATE_LIKE_RE.match(s) or SSN_RE.fullmatch(s):
            continue
        if 10 <= len(digits) <= 15:
            out.append(_v(path, "phone", "contains a phone number"))
            break
    else:
        if LONG_DIGITS_RE.search(text):
            out.append(_v(path, "id_number", "contains a long number that may be an ID or account number"))
    if STREET_RE.search(text) or PO_BOX_RE.search(text) or STATE_ZIP_RE.search(text):
        out.append(_v(path, "street_address", "contains a street/postal address"))
    if DOB_TEXT_RE.search(text):
        out.append(_v(path, "date_of_birth", "mentions a date of birth / birth year"))
    if GPS_RE.search(text):
        out.append(_v(path, "gps", "contains exact GPS coordinates"))
    if re.search(r"\b(mailto|tel|sms):", text, re.I):
        out.append(_v(path, "contact_link", "contains a mailto:/tel:/sms: contact link"))
    return out


def _scan_all_strings(node: Any, path: str, out: List[dict]) -> None:
    if isinstance(node, str):
        out.extend(scan_text(node, path))
    elif isinstance(node, dict):
        for k, v in node.items():
            if FORBIDDEN_KEY_RE.search(str(k)):
                out.append(_v(f"{path}.{k}", "forbidden_field", f"field '{k}' holds personal data and is never published"))
            _scan_all_strings(v, f"{path}.{k}", out)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _scan_all_strings(v, f"{path}[{i}]", out)


def _check_url(url: Any, path: str, out: List[dict]) -> None:
    if not isinstance(url, str) or not URL_OK_RE.match(url):
        out.append(_v(path, "url", "links must start with https:// or ipfs://"))


def lint_public_profile(doc: Any) -> List[dict]:
    """Return a list of violations; an empty list means the profile may be published."""
    out: List[dict] = []
    if not isinstance(doc, dict):
        return [_v("$", "type", "public profile must be a JSON object")]
    for k in doc:
        if k not in PUBLIC_FIELDS:
            out.append(_v(f"$.{k}", "not_whitelisted", f"field '{k}' is not on the public whitelist"))
    if "talent_ref" not in doc or not TALENT_REF_RE.match(str(doc.get("talent_ref", ""))):
        out.append(_v("$.talent_ref", "required", "talent_ref (a pseudonymous id, letters/digits/_/-) is required"))
    if not str(doc.get("display_name", "")).strip():
        out.append(_v("$.display_name", "required", "display_name is required"))
    if doc.get("category") not in CATEGORY_KEYS:
        out.append(_v("$.category", "category", f"category must be one of {', '.join(CATEGORY_KEYS)}"))
    if "level" in doc and doc["level"] not in LEVELS:
        out.append(_v("$.level", "level", f"level must be one of {', '.join(sorted(LEVELS))}"))
    if "country" in doc and not re.fullmatch(r"[A-Z]{2}", str(doc["country"])):
        out.append(_v("$.country", "country", "country must be a 2-letter ISO code (no city or address)"))
    if "image_uri" in doc:
        _check_url(doc["image_uri"], "$.image_uri", out)
    for i, link in enumerate(doc.get("links", []) or []):
        p = f"$.links[{i}]"
        if isinstance(link, str):
            _check_url(link, p, out)
        elif isinstance(link, dict):
            for k in link:
                if k not in LINK_FIELDS:
                    out.append(_v(f"{p}.{k}", "not_whitelisted", f"link field '{k}' is not allowed"))
            _check_url(link.get("url"), f"{p}.url", out)
        else:
            out.append(_v(p, "type", "a link must be a URL string or {label, url}"))
    for i, m in enumerate(doc.get("milestones", []) or []):
        p = f"$.milestones[{i}]"
        if not isinstance(m, dict):
            out.append(_v(p, "type", "a milestone must be an object"))
            continue
        for k in m:
            if k not in MILESTONE_FIELDS:
                out.append(_v(f"{p}.{k}", "not_whitelisted", f"milestone field '{k}' is not allowed"))
        if "proof_hash" in m and not PROOF_HASH_RE.match(str(m["proof_hash"])):
            out.append(_v(f"{p}.proof_hash", "proof_hash", "proof_hash must be 0x + 64 lowercase hex characters"))
        if "proof_uri" in m:
            _check_url(m["proof_uri"], f"{p}.proof_uri", out)
        if "achieved_on" in m and not ACHIEVED_ON_RE.match(str(m["achieved_on"])):
            out.append(_v(f"{p}.achieved_on", "achieved_on", "achieved_on must be YYYY, YYYY-MM or YYYY-MM-DD"))
        if "category" in m and m["category"] not in CATEGORY_KEYS:
            out.append(_v(f"{p}.category", "category", "unknown milestone category"))
    _scan_all_strings(doc, "$", out)
    # de-duplicate (same path + rule)
    seen, uniq = set(), []
    for v in out:
        key = (v["path"], v["rule"])
        if key not in seen:
            seen.add(key)
            uniq.append(v)
    return uniq
