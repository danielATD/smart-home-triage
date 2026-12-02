import datetime as dt
import json
import pathlib
import unittest

from triage import engine, privacy, ticket

SCENARIOS = sorted((pathlib.Path(__file__).resolve().parent.parent / "scenarios").glob("*.json"))
FIXED = dt.datetime(2026, 12, 1, 15, 0, tzinfo=dt.timezone.utc)


class TicketTest(unittest.TestCase):
    def test_there_are_example_scenarios(self):
        self.assertGreaterEqual(len(SCENARIOS), 6)

    def test_every_scenario_builds_a_clean_ticket(self):
        for path in SCENARIOS:
            scenario = json.loads(path.read_text())
            t = ticket.build(scenario, now=FIXED)
            blob = json.dumps(t)
            for value in scenario["customer"].values():
                self.assertNotIn(value, blob, f"{path.name}: {value}")
            self.assertNotIn(scenario["account_id"], blob)
            self.assertEqual(len(t["diagnostic_story"]), len(scenario["answers"]))
            self.assertIn(t["status"], ("resolved remotely", "needs field visit"))
            self.assertEqual(t["created"], "2026-12-01 15:00 UTC")

    def test_markdown_has_the_sections_a_technician_reads(self):
        scenario = json.loads(SCENARIOS[0].read_text())
        md = ticket.to_markdown(ticket.build(scenario, now=FIXED))
        for heading in ("## Diagnostic story", "## Finding", "## Plan B", "## For the field technician",
                        "## Message sent to the customer"):
            self.assertIn(heading, md)
        self.assertIn("[REDACTED]", md)
        self.assertIn("[PUBLIC-IP]", md)

    def test_incomplete_call_cannot_become_a_ticket(self):
        scenario = json.loads(SCENARIOS[0].read_text())
        scenario["answers"] = scenario["answers"][:1]
        with self.assertRaises(engine.TreeError):
            ticket.build(scenario)

    def test_leak_guard(self):
        scenario = json.loads(SCENARIOS[0].read_text())
        scenario["notes"].append("owner wrote from someone@example.com")
        t = ticket.build(scenario)  # masked, so it builds
        self.assertFalse(privacy.leaks(json.dumps(t)))


if __name__ == "__main__":
    unittest.main()
