import unittest

from triage import engine, plain, privacy


class MaskTest(unittest.TestCase):
    def test_email_phone_secret(self):
        text = "Call +1 305 555 0142 or mail laura@example.com. Wi-Fi password: Palm2024! thanks"
        out = privacy.mask(text)
        self.assertNotIn("555", out)
        self.assertNotIn("laura@", out)
        self.assertNotIn("Palm2024", out)
        self.assertIn("[PHONE]", out)
        self.assertIn("[EMAIL]", out)
        self.assertIn("password: [REDACTED]", out)

    def test_codes(self):
        out = privacy.mask("Gate code is 4471 and door code: 9182, alarm code=0000")
        for code in ("4471", "9182", "0000"):
            self.assertNotIn(code, out)

    def test_lan_addresses_stay_public_ones_go(self):
        out = privacy.mask("NVR 10.0.20.5, speaker 192.168.1.43, modem 203.0.113.45, dns 8.8.8.8")
        self.assertIn("10.0.20.5", out)
        self.assertIn("192.168.1.43", out)
        self.assertNotIn("203.0.113.45", out)
        self.assertNotIn("8.8.8.8", out)

    def test_mac_keeps_vendor_prefix(self):
        self.assertEqual(privacy.mask("MAC 5C:AA:FD:12:34:56"), "MAC 5C:AA:FD:XX:XX:XX")
        self.assertEqual(privacy.mask("mac 5c-aa-fd-12-34-56"), "mac 5c-aa-fd-XX-XX-XX")

    def test_known_values_from_the_record(self):
        out = privacy.mask("Laura Mendez at 14 Harbor View Lane", {"name": "Laura Mendez", "address": "14 Harbor View Lane"})
        self.assertEqual(out, "[NAME] at [ADDRESS]")

    def test_times_and_numbers_are_not_phones(self):
        text = "restarted at 10:12, waited 3 min, signal -78, channels 5 to 8"
        self.assertEqual(privacy.mask(text), text)

    def test_leaks_detects_what_is_left(self):
        self.assertEqual(privacy.leaks("all clean, 192.168.1.1"), [])
        self.assertIn("email", privacy.leaks("a@b.com"))
        self.assertIn("public ip", privacy.leaks("8.8.4.4"))
        self.assertIn("name", privacy.leaks("hi Laura", {"name": "Laura"}))

    def test_customer_ref_is_stable_and_opaque(self):
        ref = privacy.customer_ref("ACC-77812")
        self.assertEqual(ref, privacy.customer_ref("ACC-77812"))
        self.assertNotIn("77812", ref)
        self.assertRegex(ref, r"^CUST-[0-9A-F]{8}$")


class PlainEnglishTest(unittest.TestCase):
    def test_jargon_detector(self):
        self.assertEqual(plain.jargon_in("Your DHCP pool and DNS failed"), ["dhcp", "dns"])
        self.assertEqual(plain.jargon_in("Your lights are back"), [])

    def test_every_customer_message_is_plain_and_short(self):
        for s in engine.available_systems():
            tree = engine.load_tree(s)
            for leaf in engine.leaves(tree):
                msg = tree["nodes"][leaf]["outcome"]["customer_message"]
                self.assertEqual(plain.jargon_in(msg), [], f"{s}/{leaf}")
                self.assertLessEqual(plain.reading_check(msg)["longest"], 25, f"{s}/{leaf}")

    def test_summary_says_if_a_visit_is_needed(self):
        tree = engine.load_tree("climate")
        remote = plain.customer_summary(engine.walk(tree, ["yes"]), name="Ana")
        visit = plain.customer_summary(engine.walk(tree, ["no", "no"]))
        self.assertTrue(remote.startswith("Hi Ana,"))
        self.assertIn("reply to this message", remote)
        self.assertIn("technician will visit", visit)


if __name__ == "__main__":
    unittest.main()
