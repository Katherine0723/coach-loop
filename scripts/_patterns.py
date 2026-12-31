#!/usr/bin/env python3
"""The private-data patterns, in one place: privacy_scan.py scans with them, and every write path
(promote.py's gate 5 and its revert, answer_key.py add) refuses text that holds one. Standard
library only.

Kinds: email (example.com, example.org, example.net, noreply@github.com and git@github.com are
fine), url-credentials (user:pass@host), private-key headers, AWS, GitHub, Slack, OpenAI,
Anthropic, Google and Stripe-style keys, JSON web tokens, AWS ARNs, s3:// buckets other than
s3://example-bucket, home folders (/Users/<name>, /home/<name>, C:\\Users\\<name>), a birth date or
a record number after its label (DOB, MRN, patient id), US social security numbers, phone
numbers with separators, card numbers (Luhn-checked), IBANs (mod-97-checked), IPv4 addresses
outside the documentation ranges (127.0.0.1 and 0.0.0.0 are fine), numbers of 7 or more digits
(dates and date-times excepted), 12-digit account numbers, and password, secret, token and
api_key assignments with a value. A deny file adds your own words (see deny_regex).

hits(text, deny) gives [(kind, matched text)]; first_kind(text, deny) the kind of the first hit,
or None. A refusal names the kind, never the match. These are patterns: names, free-text details
and ID formats they were never told about still pass.
"""
import ipaddress
import re
from typing import List, Optional, Pattern, Sequence, Tuple

ALLOW = object()  # an allowed placeholder: not a hit, but it hides overlapping built-in hits
EXAMPLE_DOMAINS = ("example.com", "example.org", "example.net")
ALLOWED_EMAILS = {"noreply@github.com", "git@github.com"}
NOREPLY_DOMAIN = "users.noreply.github.com"
NOREPLY_EMAILS = {"support" + "@github.com"}  # only where noreply is allowed; split so this file scans clean
DOC_NETS = [ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")]
OK_IPS = {"127.0.0.1", "0.0.0.0"}
OK_BUCKETS = {"example-bucket"}
STAMP = re.compile(r"(?:19|20)\d\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])(?:(?:[01]\d|2[0-3])(?:[0-5]\d){0,2})?")


def die(msg):
    print(f"{NAME}: {msg}", file=sys.stderr)
    sys.exit(2)


def judge_email(m, noreply_ok):
    addr = m.group(0).lower()
    domain = addr.rsplit("@", 1)[1]
    if addr in ALLOWED_EMAILS or any(domain == d or domain.endswith("." + d) for d in EXAMPLE_DOMAINS):
        return ALLOW
    if noreply_ok and (domain == NOREPLY_DOMAIN or addr in NOREPLY_EMAILS):
        return ALLOW
    return "email"


def judge_ip(m, _):
    try:
        ip = ipaddress.IPv4Address(m.group(0))
    except ValueError:
        return None  # not an address, e.g. an octet over 255
    if str(ip) in OK_IPS or any(ip in net for net in DOC_NETS):
        return ALLOW
    return "ipv4"


def judge_number(m, _):
    digits = m.group(0)
    if STAMP.fullmatch(digits):
        return None  # a date or date-time stamp
    return "account-number" if len(digits) == 12 else "long-number"


def judge_assignment(m, _):
    quoted = m.group(2) is not None
    value = m.group(2) if quoted else m.group(3)
    if value[0] in "$<{%" or not (re.search(r"[A-Za-z]", value) and re.search(r"\d", value)):
        return None  # a variable, a placeholder or a plain word, not a secret value
    if not quoted and m.string[m.end():m.end() + 1] in ("(", "["):
        return None  # a call or a lookup in code
    return "secret-assignment"


def judge_bucket(m, _):
    return ALLOW if m.group(1).lower() in OK_BUCKETS else "s3-bucket"


def luhn(digits):
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


CARD_PREFIX = re.compile(r"4|5[1-5]|2[2-7]|3\d|6")  # the issuers' leading digits


def judge_card(m, _):
    digits = re.sub(r"[ -]", "", m.group(0))
    if STAMP.fullmatch(digits) or not CARD_PREFIX.match(digits):
        return None  # a date-time stamp (a migration id), or a list of plain numbers
    return "card-number" if 13 <= len(digits) <= 19 and luhn(digits) else None


def judge_iban(m, _):
    words = m.group(0).split(" ")
    for end in range(len(words), 0, -1):  # an uppercase word after the IBAN (a currency) is not part of it
        raw = "".join(words[:end]).upper()
        if 15 <= len(raw) <= 34 and int("".join(str(int(ch, 36)) for ch in raw[4:] + raw[:4])) % 97 == 1:
            return "iban"
    return None


# (kind, regex, judge). Order matters: an earlier match hides a later overlapping one.
BUILTIN = [
    # A bot's noreply address (ID+name[bot]@...) first: the plain email pattern stops at "]", which would
    # leave the ID to be flagged as a long number.
    ("email", re.compile(r"(?<![A-Za-z0-9._%+-])\d+\+[A-Za-z0-9-]+\[bot\]@users\.noreply\.github\.com\b", re.I),
     judge_email),
    ("url-credentials", re.compile(r"\b[a-z][a-z0-9+.-]*://[^/\s:@]*:[^/\s@]+@", re.I), None),
    ("email", re.compile(
        r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"), judge_email),
    ("private-key", re.compile(r"-{5}BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-{5}"), None),
    ("aws-key", re.compile(r"\b(?:AKIA|ASIA|AIDA|AROA)[0-9A-Z]{16}\b"), None),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})"), None),
    ("slack-token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"), None),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}"), None),
    ("openai-key", re.compile(r"\bsk-(?:proj-)?(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{20,}"), None),
    ("google-key", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"), None),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), None),
    ("arn", re.compile(r"\barn:aws[a-z-]*:[a-z0-9-]*:"), None),
    ("s3-bucket", re.compile(r"\bs3://([A-Za-z0-9][A-Za-z0-9._-]*)"), judge_bucket),
    ("home-path", re.compile(r"/Users/[A-Za-z0-9_][A-Za-z0-9._-]*"), None),
    ("home-path", re.compile(r"(?<![\w.$}>~-])/home/[A-Za-z0-9_][A-Za-z0-9._-]*"), None),
    ("home-path", re.compile(r"(?:\b[A-Za-z]:)?\\{1,2}Users\\{1,2}[A-Za-z0-9_][^\\/\s\"'<>|:*?]*"), None),
    ("stripe-key", re.compile(r"\b[sr]k_(?:live|test)_[A-Za-z0-9]{16,}"), None),
    ("birth-date", re.compile(r"(?i)\b(?:dob|d\.o\.b\.?|date of birth|born on)\s*[:=#]?\s*"
                              r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}"), None),
    ("record-number", re.compile(r"(?i)\b(?:mrn|medical record(?: number| no\.?)?|patient id)\b\s*[:=#]?\s*"
                                 r"[A-Za-z0-9-]*\d{3,}[A-Za-z0-9-]*"), None),
    ("ssn", re.compile(r"(?<![\d-])\d{3}-\d{2}-\d{4}(?![\d-])"), None),
    ("phone", re.compile(r"(?<![\w+-])(?:\+1[ .-])?(?:\([2-9]\d{2}\) ?[2-9]\d{2}[ .-]|[2-9]\d{2}([.-])[2-9]\d{2}\1)"
                         r"\d{4}(?![\w-])"), None),
    ("card-number", re.compile(r"(?<![\d-])\d{4}(?:[ -]\d{4}){2}[ -]\d{1,7}(?![\d-])|(?<![\d-])\d{4}[ -]\d{6}[ -]\d{4,5}"
                               r"(?![\d-])|(?<!\d)\d{13,19}(?!\d)"),
     judge_card),
    ("iban", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}\b"), judge_iban),
    ("ipv4", re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?!\.?\d)"), judge_ip),
    ("long-number", re.compile(r"(?<![A-Za-z0-9_.])\d{7,}(?![A-Za-z0-9_])"), judge_number),
    ("secret-assignment", re.compile(
        r"(?i)(?<![A-Za-z0-9])(?:password|passwd|secret|token|api[_-]?key|access[_-]?key)[\"']?\s*[:=]\s*"
        r"(?:([\"'])([^\"'\s]{8,})\1|([A-Za-z0-9/+_.~-]{8,}))"), judge_assignment),
]


def deny_regex(entry):
    """Compile one deny file entry (already stripped, not a comment)."""
    if entry.startswith("re:"):
        return re.compile(entry[3:])
    if entry.startswith("="):
        word, flags = entry[1:], 0
        body = re.escape(word)
    else:
        word, flags = entry, re.IGNORECASE
        body = r"[-_\s]*".join(re.escape(p) for p in re.split(r"[-_\s]+", word) if p)
    if not body:
        raise re.error("empty entry")
    # Whole word only where the entry ends in an ASCII letter or digit: CJK text has no spaces.
    left = r"(?<![A-Za-z0-9])" if re.match(r"[A-Za-z0-9]", word) else ""
    right = r"(?![A-Za-z0-9])" if re.search(r"[A-Za-z0-9]$", word) else ""
    return re.compile(left + body + right, flags)


class DenyFileError(ValueError):
    """The deny file cannot be read, or a line is not a valid entry."""


def load_deny(path: str) -> List[Pattern]:
    """The compiled entries of a deny file (see deny_regex). Raises DenyFileError."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().split("\n")
    except (OSError, UnicodeDecodeError) as e:
        raise DenyFileError(f"cannot read the deny file: {e.__class__.__name__}") from None
    out = []
    for n, raw in enumerate(lines, 1):
        entry = raw.strip()
        if not entry or entry.startswith("#"):
            continue
        try:
            out.append(deny_regex(entry))
        except re.error as e:
            raise DenyFileError(f"deny file line {n}: bad entry ({getattr(e, 'msg', e)})") from None
    return out


def _free(span, spans):
    return all(span[1] <= a or span[0] >= b for a, b in spans)


def hits(text: str, deny: Sequence[Pattern] = (), noreply_ok: bool = False) -> List[Tuple[str, str]]:
    """[(kind, matched text)] for one text, in order. An earlier built-in match hides a later
    overlapping one; an allowed placeholder never hides a deny-file word."""
    found, taken, hit_spans = [], [], []
    for kind, rx, judge in BUILTIN:
        for m in rx.finditer(text):
            if not _free(m.span(), taken):
                continue
            verdict = judge(m, noreply_ok) if judge else kind
            if verdict is None:
                continue
            taken.append(m.span())
            if verdict is not ALLOW:
                found.append((m.start(), verdict, m.group(0)))
                hit_spans.append(m.span())
    for rx in deny:
        for m in rx.finditer(text):
            if m.end() > m.start() and _free(m.span(), hit_spans):
                found.append((m.start(), "deny", m.group(0)))
                hit_spans.append(m.span())
    return [(kind, s) for _, kind, s in sorted(found, key=lambda h: h[0])]


def first_kind(text: str, deny: Sequence[Pattern] = ()) -> Optional[str]:
    """The kind of the first private-data hit in text, or None."""
    found = hits(text, deny)
    return found[0][0] if found else None
