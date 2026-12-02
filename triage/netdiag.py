"""Network checks an agent can ask a customer (or a technician) to run on the home network.

Standard library only. Nothing here needs root: ping uses the system ping command, mDNS uses a
normal UDP socket, and the gateway comes from the routing table.
"""
import ipaddress
import re
import shutil
import socket
import statistics
import struct
import subprocess
import sys
import time

MDNS_GROUP, MDNS_PORT = "224.0.0.251", 5353
# Service types that smart-home and AV gear commonly announce over mDNS / DNS-SD.
SMART_HOME_SERVICES = [
    "_services._dns-sd._udp.local",
    "_airplay._tcp.local",
    "_raop._tcp.local",
    "_googlecast._tcp.local",
    "_spotify-connect._tcp.local",
    "_hap._tcp.local",
    "_matter._tcp.local",
    "_ipp._tcp.local",
    "_http._tcp.local",
]


# ---------- ping ----------

PING_SUMMARY = re.compile(r"(\d+) packets transmitted, (\d+) (?:packets )?received")
PING_RTT = re.compile(r"(?:rtt|round-trip) min/avg/max/(?:mdev|stddev) = ([\d.]+)/([\d.]+)/([\d.]+)/([\d.]+)")
PING_LINE = re.compile(r"time[=<]([\d.]+) ?ms")


def parse_ping(output):
    """Parse Linux or macOS ping output into numbers."""
    result = {"sent": 0, "received": 0, "loss_pct": 100.0, "rtts": []}
    m = PING_SUMMARY.search(output)
    if m:
        sent, received = int(m.group(1)), int(m.group(2))
        result.update(sent=sent, received=received,
                      loss_pct=round(100.0 * (sent - received) / sent, 1) if sent else 100.0)
    result["rtts"] = [float(x) for x in PING_LINE.findall(output)]
    m = PING_RTT.search(output)
    if m:
        result.update(min_ms=float(m.group(1)), avg_ms=float(m.group(2)), max_ms=float(m.group(3)))
    result["jitter_ms"] = jitter(result["rtts"])
    return result


def jitter(rtts):
    """Mean difference between consecutive round trips (how uneven the delay is)."""
    if len(rtts) < 2:
        return 0.0
    return round(statistics.mean(abs(a - b) for a, b in zip(rtts, rtts[1:])), 2)


def ping(host, count=5, timeout=2):
    if not shutil.which("ping"):
        return tcp_latency(host, 443, count=count, timeout=timeout)
    flag = "-n" if sys.platform.startswith("win") else "-c"
    cmd = ["ping", flag, str(count), host]
    if sys.platform.startswith("linux"):
        cmd[1:1] = ["-W", str(timeout)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=count * (timeout + 1) + 5)
    out = parse_ping(proc.stdout)
    out["host"] = host
    out["method"] = "icmp"
    return out


def tcp_latency(host, port=443, count=5, timeout=2):
    """Time a TCP handshake. Works where ICMP is blocked."""
    rtts, sent = [], 0
    for _ in range(count):
        sent += 1
        start = time.perf_counter()
        try:
            with socket.create_connection((host, port), timeout=timeout):
                rtts.append(round((time.perf_counter() - start) * 1000, 2))
        except OSError:
            pass
    out = {"host": host, "method": f"tcp/{port}", "sent": sent, "received": len(rtts),
           "loss_pct": round(100.0 * (sent - len(rtts)) / sent, 1), "rtts": rtts, "jitter_ms": jitter(rtts)}
    if rtts:
        out.update(min_ms=min(rtts), avg_ms=round(statistics.mean(rtts), 2), max_ms=max(rtts))
    return out


# ---------- DNS ----------

def dns_check(name, timeout=3):
    """Resolve a name with the system resolver and time it."""
    socket.setdefaulttimeout(timeout)
    start = time.perf_counter()
    try:
        infos = socket.getaddrinfo(name, None)
        addresses = sorted({i[4][0] for i in infos})
        ok, error = True, None
    except OSError as exc:
        addresses, ok, error = [], False, str(exc)
    finally:
        socket.setdefaulttimeout(None)
    return {"name": name, "ok": ok, "ms": round((time.perf_counter() - start) * 1000, 1),
            "addresses": addresses, "error": error}


# ---------- addressing and gateway ----------

def parse_proc_route(text):
    """Default gateway from /proc/net/route (Linux). Addresses there are little-endian hex."""
    for line in text.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 3 and parts[1] == "00000000":
            return parts[0], socket.inet_ntoa(struct.pack("<L", int(parts[2], 16)))
    return None, None


def default_gateway():
    try:
        with open("/proc/net/route") as f:
            return parse_proc_route(f.read())
    except OSError:
        pass
    for cmd in (["ip", "route", "show", "default"], ["route", "-n", "get", "default"]):
        if shutil.which(cmd[0]):
            out = subprocess.run(cmd, capture_output=True, text=True).stdout
            m = re.search(r"(?:via|gateway:)\s*([\d.]+)", out)
            if m:
                dev = re.search(r"(?:dev|interface:)\s*(\S+)", out)
                return (dev.group(1) if dev else None), m.group(1)
    return None, None


def local_address():
    """The address the machine uses to reach the internet. connect() on UDP sends no packet."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))  # TEST-NET-1, never routed
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def address_check(address):
    """What the local address says about DHCP."""
    if not address:
        return {"address": None, "verdict": "no address: the device is not connected to any network"}
    ip = ipaddress.ip_address(address)
    if ip.is_link_local:
        return {"address": address, "verdict": "self-assigned 169.254.x.x: the device asked for an address and DHCP never answered"}
    if ip.is_loopback:
        return {"address": address, "verdict": "loopback only: no network interface is up"}
    if ip.is_private:
        return {"address": address, "verdict": "private address from the router: DHCP worked"}
    return {"address": address, "verdict": "public address on the device: check if the modem is in bridge mode without a router"}


# ---------- mDNS / DNS-SD ----------

def encode_name(name):
    out = b""
    for label in name.rstrip(".").split("."):
        raw = label.encode()
        out += bytes([len(raw)]) + raw
    return out + b"\x00"


def build_query(names, qtype=12, unicast_response=True):
    """A DNS query packet with one PTR question per name. The QU bit asks for unicast replies."""
    header = struct.pack("!HHHHHH", 0, 0, len(names), 0, 0, 0)
    qclass = 0x8001 if unicast_response else 0x0001
    body = b"".join(encode_name(n) + struct.pack("!HH", qtype, qclass) for n in names)
    return header + body


def decode_name(data, offset):
    labels, jumped, end = [], False, offset
    for _ in range(128):
        length = data[offset]
        if length == 0:
            offset += 1
            break
        if length & 0xC0 == 0xC0:
            pointer = struct.unpack("!H", data[offset:offset + 2])[0] & 0x3FFF
            if not jumped:
                end = offset + 2
            offset, jumped = pointer, True
            continue
        labels.append(data[offset + 1:offset + 1 + length].decode(errors="replace"))
        offset += 1 + length
    else:
        raise ValueError("name too long or a compression loop")
    return ".".join(labels), (end if jumped else offset)


def parse_response(data):
    """Return (record name, type, value) for answers and additionals. PTR, A, SRV and TXT."""
    _, _, qd, an, ns, ar = struct.unpack("!HHHHHH", data[:12])
    offset = 12
    for _ in range(qd):
        _, offset = decode_name(data, offset)
        offset += 4
    records = []
    for _ in range(an + ns + ar):
        name, offset = decode_name(data, offset)
        rtype, _, _, rdlen = struct.unpack("!HHIH", data[offset:offset + 10])
        offset += 10
        rdata = data[offset:offset + rdlen]
        if rtype == 12:
            value = decode_name(data, offset)[0]
        elif rtype == 1 and rdlen == 4:
            value = socket.inet_ntoa(rdata)
        elif rtype == 33:
            port = struct.unpack("!H", rdata[4:6])[0]
            value = f"{decode_name(data, offset + 6)[0]}:{port}"
        elif rtype == 16:
            value, i = [], 0
            while i < len(rdata):
                n = rdata[i]
                value.append(rdata[i + 1:i + 1 + n].decode(errors="replace"))
                i += 1 + n
            value = ";".join(value)
        else:
            value = rdata.hex()
        records.append((name, rtype, value))
        offset += rdlen
    return records


def mdns_discover(services=None, wait=3.0):
    """Ask the local network which services it announces. Returns {service type: [instances]}."""
    services = services or SMART_HOME_SERVICES
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
    sock.settimeout(0.3)
    found, responders = {}, set()
    try:
        sock.bind(("", 0))
        sock.sendto(build_query(services), (MDNS_GROUP, MDNS_PORT))
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            try:
                data, addr = sock.recvfrom(9000)
            except socket.timeout:
                continue
            responders.add(addr[0])
            try:
                records = parse_response(data)
            except (ValueError, struct.error, IndexError):
                continue
            for name, rtype, value in records:
                if rtype == 12:
                    found.setdefault(name, set()).add(value)
    except OSError as exc:
        return {"ok": False, "error": str(exc), "services": {}, "responders": 0}
    finally:
        sock.close()
    return {"ok": True, "services": {k: sorted(v) for k, v in sorted(found.items())}, "responders": len(responders)}


# ---------- verdicts ----------

def judge_ping(result, label, warn_ms):
    if result.get("received", 0) == 0:
        return f"{label}: no reply"
    notes = []
    if result["loss_pct"] > 2:
        notes.append(f"{result['loss_pct']}% loss")
    if result.get("avg_ms", 0) > warn_ms:
        notes.append(f"slow (avg {result['avg_ms']} ms, expected under {warn_ms})")
    if result.get("jitter_ms", 0) > warn_ms / 2:
        notes.append(f"uneven delay (jitter {result['jitter_ms']} ms)")
    return f"{label}: " + ("; ".join(notes) if notes else f"ok (avg {result.get('avg_ms')} ms)")


def run_all(internet_host="1.1.1.1", names=("example.com",), count=5, mdns=True):
    report = {}
    iface, gateway = default_gateway()
    report["address"] = address_check(local_address())
    report["gateway"] = {"interface": iface, "ip": gateway}
    verdicts = [report["address"]["verdict"]]
    if gateway:
        report["ping_gateway"] = ping(gateway, count)
        verdicts.append(judge_ping(report["ping_gateway"], "router", warn_ms=20))
    else:
        verdicts.append("router: no default gateway found")
    report["ping_internet"] = ping(internet_host, count)
    verdicts.append(judge_ping(report["ping_internet"], "internet", warn_ms=100))
    report["dns"] = [dns_check(n) for n in names]
    for d in report["dns"]:
        verdicts.append(f"dns {d['name']}: " + (f"ok in {d['ms']} ms" if d["ok"] else f"failed ({d['error']})"))
    if mdns:
        report["mdns"] = mdns_discover()
        m = report["mdns"]
        verdicts.append(
            f"mdns: {m['responders']} devices answered, {len(m['services'])} service types"
            if m["ok"] else f"mdns: could not query ({m['error']})"
        )
    report["verdicts"] = verdicts
    return report
