import contextlib
import io
import unittest

from triage.__main__ import main


class CliTest(unittest.TestCase):
    def run_cli(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = main(list(args))
        return code, buf.getvalue()

    def test_lint_passes(self):
        self.assertEqual(self.run_cli("lint"), (0, "ok\n"))

    def test_demo_lists_every_scenario(self):
        code, out = self.run_cli("demo")
        self.assertEqual(code, 0)
        self.assertEqual(len(out.strip().splitlines()), 6)

    def test_systems(self):
        code, out = self.run_cli("systems")
        self.assertIn("Network and Wi-Fi", out)


if __name__ == "__main__":
    unittest.main()
