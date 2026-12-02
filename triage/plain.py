"""Keep customer messages in plain English: no acronyms or network jargon."""
import re

JARGON = {
    "dhcp": "the router hands out addresses",
    "dns": "the internet's address book",
    "ip address": "the device's address on your network",
    "ssid": "your Wi-Fi name",
    "subnet": "part of your network",
    "vlan": "a separate section of your network",
    "mdns": "the way devices find each other",
    "multicast": "the way devices find each other",
    "hdmi-cec": "the setting that lets the TV and the box control each other",
    "cec": "the setting that lets the TV and the box control each other",
    "hdcp": "the copy protection check between the TV and the box",
    "edid": "the TV telling the box what picture it supports",
    "poe": "the cable that carries power and data",
    "nvr": "the camera recorder",
    "firmware": "the device's built-in software",
    "latency": "delay",
    "packet loss": "parts of the signal getting lost",
    "bandwidth": "speed",
    "zigbee": "the wireless link of the device",
    "z-wave": "the wireless link of the device",
    "rssi": "signal strength",
    "isp": "your internet provider",
    "reboot": "restart",
    "power cycle": "turn off and on",
}


def jargon_in(text):
    lowered = text.lower()
    return sorted(term for term in JARGON if re.search(r"(?<![\w-])" + re.escape(term) + r"(?![\w-])", lowered))


def reading_check(text):
    """Simple numbers to keep the message short: words per sentence and the longest sentence."""
    sentences = [s for s in re.split(r"[.!?]+\s*", text) if s.strip()]
    words = [len(s.split()) for s in sentences]
    return {
        "sentences": len(sentences),
        "avg_words": round(sum(words) / len(words), 1) if words else 0,
        "longest": max(words) if words else 0,
    }


def customer_summary(result, name=None):
    """The message the customer gets after the call."""
    greeting = f"Hi {name}," if name else "Hi,"
    o = result.outcome
    lines = [greeting, "", o["customer_message"]]
    if o["resolved_remotely"]:
        lines += ["", "If it happens again, reply to this message and we will pick it up from here."]
    else:
        lines += ["", "A technician will visit to finish the repair. They already have the notes from today, "
                      "so you will not need to explain it again."]
    return "\n".join(lines)
