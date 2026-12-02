import socket
import struct
import threading
import unittest

from triage import netdiag

LINUX_PING = """PING 192.168.1.1 (192.168.1.1) 56(84) bytes of data.
64 bytes from 192.168.1.1: icmp_seq=1 ttl=64 time=2.10 ms
64 bytes from 192.168.1.1: icmp_seq=2 ttl=64 time=8.30 ms
64 bytes from 192.168.1.1: icmp_seq=4 ttl=64 time=2.50 ms

--- 192.168.1.1 ping statistics ---
4 packets transmitted, 3 received, 25% packet loss, time 3004ms
rtt min/avg/max/mdev = 2.100/4.300/8.300/2.830 ms
"""

MAC_PING = """PING 1.1.1.1 (1.1.1.1): 56 data bytes
64 bytes from 1.1.1.1: icmp_seq=0 ttl=57 time=21.512 ms
64 bytes from 1.1.1.1: icmp_seq=1 ttl=57 time=19.880 ms

--- 1.1.1.1 ping statistics ---
2 packets transmitted, 2 packets received, 0.0% packet loss
round-trip min/avg/max/stddev = 19.880/20.696/21.512/0.816 ms
"""

PROC_ROUTE = """Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT
wlan0\t00000000\t0101A8C0\t0003\t0\t0\t600\t00000000\t0\t0\t0
wlan0\t0001A8C0\t00000000\t0001\t0\t0\t600\t00FFFFFF\t0\t0\t0
"""


class PingParseTest(unittest.TestCase):
    def test_linux(self):
        r = netdiag.parse_ping(LINUX_PING)
        self.assertEqual((r["sent"], r["received"], r["loss_pct"]), (4, 3, 25.0))
        self.assertEqual(r["avg_ms"], 4.3)
        self.assertEqual(r["rtts"], [2.1, 8.3, 2.5])
        self.assertEqual(r["jitter_ms"], 6.0)

    def test_macos(self):
        r = netdiag.parse_ping(MAC_PING)
        self.assertEqual((r["sent"], r["received"], r["loss_pct"]), (2, 2, 0.0))
        self.assertEqual(r["max_ms"], 21.512)

    def test_no_reply(self):
        r = netdiag.parse_ping("")
        self.assertEqual(r["loss_pct"], 100.0)
        self.assertEqual(netdiag.judge_ping(r, "router", 20), "router: no reply")

    def test_judge(self):
        r = netdiag.parse_ping(LINUX_PING)
        verdict = netdiag.judge_ping(r, "router", warn_ms=5)
        self.assertIn("25.0% loss", verdict)
        self.assertIn("uneven delay", verdict)


class AddressTest(unittest.TestCase):
    def test_proc_route(self):
        self.assertEqual(netdiag.parse_proc_route(PROC_ROUTE), ("wlan0", "192.168.1.1"))
        self.assertEqual(netdiag.parse_proc_route("header\n"), (None, None))

    def test_address_verdicts(self):
        self.assertIn("DHCP never answered", netdiag.address_check("169.254.10.2")["verdict"])
        self.assertIn("DHCP worked", netdiag.address_check("192.168.1.50")["verdict"])
        self.assertIn("not connected", netdiag.address_check(None)["verdict"])
        self.assertIn("bridge mode", netdiag.address_check("8.8.8.8")["verdict"])


class MdnsTest(unittest.TestCase):
    def test_query_packet(self):
        pkt = netdiag.build_query(["_hap._tcp.local"])
        self.assertEqual(struct.unpack("!HHHHHH", pkt[:12]), (0, 0, 1, 0, 0, 0))
        name, off = netdiag.decode_name(pkt, 12)
        self.assertEqual(name, "_hap._tcp.local")
        self.assertEqual(struct.unpack("!HH", pkt[off:off + 4]), (12, 0x8001))

    def test_parse_response_with_compression(self):
        q = netdiag.encode_name("_airplay._tcp.local")
        header = struct.pack("!HHHHHH", 0, 0x8400, 0, 3, 0, 0)
        # PTR: name at offset 12, rdata = "Living Room" + pointer to offset 12
        ptr_rdata = bytes([11]) + b"Living Room" + b"\xc0\x0c"
        ptr = q + struct.pack("!HHIH", 12, 1, 120, len(ptr_rdata)) + ptr_rdata
        inst_off = 12 + len(q) + 10
        a_rec = b"\xc0" + bytes([inst_off]) + struct.pack("!HHIH", 1, 1, 120, 4) + socket.inet_aton("192.168.1.43")
        txt_rdata = bytes([5]) + b"model" + bytes([3]) + b"x=1"
        txt = b"\xc0" + bytes([inst_off]) + struct.pack("!HHIH", 16, 1, 120, len(txt_rdata)) + txt_rdata
        records = netdiag.parse_response(header + ptr + a_rec + txt)
        self.assertEqual(records[0], ("_airplay._tcp.local", 12, "Living Room._airplay._tcp.local"))
        self.assertEqual(records[1], ("Living Room._airplay._tcp.local", 1, "192.168.1.43"))
        self.assertEqual(records[2][2], "model;x=1")

    def test_compression_loop_is_rejected(self):
        data = struct.pack("!HHHHHH", 0, 0, 0, 0, 0, 0) + b"\xc0\x0c"
        with self.assertRaises(ValueError):
            netdiag.decode_name(data, 12)


class LiveLocalTest(unittest.TestCase):
    """Real sockets, only on this machine: no internet needed."""

    def test_tcp_latency_against_a_local_server(self):
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(5)
        port = server.getsockname()[1]

        def accept():
            for _ in range(3):
                conn, _ = server.accept()
                conn.close()

        t = threading.Thread(target=accept, daemon=True)
        t.start()
        r = netdiag.tcp_latency("127.0.0.1", port, count=3)
        server.close()
        self.assertEqual(r["received"], 3)
        self.assertEqual(r["loss_pct"], 0.0)

    def test_tcp_latency_closed_port(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        r = netdiag.tcp_latency("127.0.0.1", port, count=2, timeout=0.5)
        self.assertEqual(r["loss_pct"], 100.0)

    def test_dns_localhost(self):
        r = netdiag.dns_check("localhost")
        self.assertTrue(r["ok"])
        self.assertTrue(any(a in ("127.0.0.1", "::1") for a in r["addresses"]))

    def test_dns_failure_is_reported_not_raised(self):
        r = netdiag.dns_check("does-not-exist.invalid")
        self.assertFalse(r["ok"])
        self.assertTrue(r["error"])


if __name__ == "__main__":
    unittest.main()
