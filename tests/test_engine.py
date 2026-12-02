import copy
import unittest

from triage import engine


class TreesTest(unittest.TestCase):
    def test_all_seven_systems_load_and_validate(self):
        systems = engine.available_systems()
        self.assertEqual(systems, ["access", "audio", "cameras", "climate", "lighting", "network", "video"])
        for s in systems:
            self.assertTrue(engine.validate_tree(engine.load_tree(s)))

    def test_every_leaf_is_reachable_and_walkable(self):
        for s in engine.available_systems():
            tree = engine.load_tree(s)
            reached = set()
            for leaf, answers in engine.paths_to_leaves(tree):
                result = engine.walk(tree, answers)
                self.assertEqual(result.outcome_id, leaf)
                self.assertEqual(len(result.steps), len(answers))
                reached.add(leaf)
            self.assertEqual(reached, set(engine.leaves(tree)), s)

    def test_walk_stops_when_answers_run_out(self):
        tree = engine.load_tree("network")
        result = engine.walk(tree, ["all"])
        self.assertEqual(result.outcome, {})
        node_id, node = engine.next_question(tree, ["all"])
        self.assertEqual(node_id, "modem")
        self.assertIsNone(engine.next_question(tree, ["all", "no"]))

    def test_unknown_answer_is_rejected(self):
        with self.assertRaises(engine.TreeError):
            engine.walk(engine.load_tree("network"), ["maybe"])

    def test_unknown_system(self):
        with self.assertRaises(engine.TreeError):
            engine.load_tree("sprinklers")


class ValidationTest(unittest.TestCase):
    def setUp(self):
        self.tree = copy.deepcopy(engine.load_tree("climate"))

    def test_missing_target(self):
        self.tree["nodes"]["control"]["options"]["yes"] = "nowhere"
        with self.assertRaisesRegex(engine.TreeError, "missing node"):
            engine.validate_tree(self.tree)

    def test_loop(self):
        self.tree["nodes"]["display"]["options"]["yes"] = "control"
        with self.assertRaisesRegex(engine.TreeError, "loop|unreachable"):
            engine.validate_tree(self.tree)

    def test_unreachable(self):
        self.tree["nodes"]["orphan"] = copy.deepcopy(self.tree["nodes"]["app"])
        with self.assertRaisesRegex(engine.TreeError, "unreachable"):
            engine.validate_tree(self.tree)

    def test_incomplete_outcome(self):
        del self.tree["nodes"]["app"]["outcome"]["plan_b"]
        with self.assertRaisesRegex(engine.TreeError, "plan_b"):
            engine.validate_tree(self.tree)

    def test_bad_severity(self):
        self.tree["nodes"]["app"]["outcome"]["severity"] = "urgent"
        with self.assertRaises(engine.TreeError):
            engine.validate_tree(self.tree)


if __name__ == "__main__":
    unittest.main()
