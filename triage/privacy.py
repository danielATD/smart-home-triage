"""Mask personal data before notes leave the support call.

The field technician needs the problem, not the customer's email, Wi-Fi password or the
full MAC address of every camera. Private LAN addresses stay, because they help the diagnosis.
"""
import hashlib
import ipaddress
import re

EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(\.[\w-]+)+\b")
PHONE = re.compile(r"(?<![\w.])\+?\d[\d\s().-]{6,}\d(?![\w.])")
MAC = re.compile(r"\b([0-9A-Fa-f]{2})([:-])([0-9A-Fa-f]{2})\2([0-9A-Fa-f]{2})\2[0-9A-Fa-f]{2}\2[0-9A-Fa-f]{2}\2[0-9A-Fa-f]{2}\b")
IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
LAN_RANGES = [ipaddress.ip_network(n) for n in
              ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "127.0.0.0/8")]
SECRET = re.compile(
    r"(?i)\b(password|passcode|pass|pwd|wi-?fi key|psk|pin|door code|gate code|alarm code)\b(\s*(?:is|was|:|=)\s*)(\"[^\"]*\"|'[^']*'|\S+)"
)


def customer_ref(account_id):
    """A stable reference the field team can quote without seeing the account number."""
    return "CUST-" + hashlib.sha256(str(account_id).encode()).hexdigest()[:8].upper()


def _mask_ip(match):
    text = match.group(0)
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return text
    if any(ip in net for net in LAN_RANGES):
        return text
    return "[PUBLIC-IP]"


def mask(text, known=None):
    """Replace personal data in free text.

    known: values from the customer record (name, street address, account id) that the
    regular expressions cannot guess. Each one is replaced by its label.
    """
    if not text:
        return text
    out = text
    for label, value in sorted((known or {}).items(), key=lambda kv: -len(str(kv[1]))):
        if value:
            out = re.sub(re.escape(str(value)), f"[{label.upper()}]", out, flags=re.I)
    out = SECRET.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", out)
    out = EMAIL.sub("[EMAIL]", out)
    out = MAC.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}{m.group(2)}{m.group(4)}{m.group(2)}XX{m.group(2)}XX{m.group(2)}XX", out)
    out = IPV4.sub(_mask_ip, out)
    out = PHONE.sub(_mask_phone, out)
    return out


def _mask_phone(match):
    text = match.group(0)
    digits = re.sub(r"\D", "", text)
    if len(digits) < 7 or IPV4.fullmatch(text.strip()):
        return text
    return "[PHONE]"


def leaks(text, known=None):
    """What still looks personal after masking. Empty list means the text is clean."""
    found = []
    for label, value in (known or {}).items():
        if value and str(value).lower() in text.lower():
            found.append(label)
    if EMAIL.search(text):
        found.append("email")
    for m in IPV4.finditer(text):
        if _mask_ip(m) != m.group(0):
            found.append("public ip")
    if MAC.search(text):
        found.append("full mac")
    if SECRET.search(text) and "[REDACTED]" not in text:
        found.append("secret")
    return found
