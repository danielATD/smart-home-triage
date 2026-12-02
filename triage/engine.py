"""Load decision trees and walk them with the answers a customer gives on the call."""
import json
import pathlib
from dataclasses import dataclass, field

TREES_DIR = pathlib.Path(__file__).resolve().parent / "trees"
OUTCOME_FIELDS = ("finding", "severity", "resolved_remotely", "plan_b", "field_action", "customer_message")
SEVERITIES = ("low", "medium", "high")


class TreeError(ValueError):
    pass


@dataclass
class Step:
    node: str
    question: str
    answer: str
    how_to_check: str = ""


@dataclass
class Result:
    system: str
    title: str
    steps: list = field(default_factory=list)
    outcome: dict = field(default_factory=dict)
    outcome_id: str = ""


def available_systems():
    return sorted(p.stem for p in TREES_DIR.glob("*.json"))


def load_tree(system):
    path = TREES_DIR / f"{system}.json"
    if not path.exists():
        raise TreeError(f"unknown system '{system}'. Available: {', '.join(available_systems())}")
    tree = json.loads(path.read_text(encoding="utf-8"))
    validate_tree(tree)
    return tree


def validate_tree(tree):
    """Every link points to a node, every node is reachable, no loops, every outcome is complete."""
    nodes = tree.get("nodes", {})
    start = tree.get("start")
    if start not in nodes:
        raise TreeError(f"{tree.get('system')}: start node '{start}' does not exist")
    for node_id, node in nodes.items():
        if "outcome" in node:
            missing = [f for f in OUTCOME_FIELDS if f not in node["outcome"]]
            if missing:
                raise TreeError(f"{tree['system']}/{node_id}: outcome is missing {missing}")
            if node["outcome"]["severity"] not in SEVERITIES:
                raise TreeError(f"{tree['system']}/{node_id}: bad severity")
        elif "ask" in node:
            if len(node.get("options", {})) < 2:
                raise TreeError(f"{tree['system']}/{node_id}: a question needs at least two options")
            for answer, target in node["options"].items():
                if target not in nodes:
                    raise TreeError(f"{tree['system']}/{node_id}: '{answer}' points to missing node '{target}'")
        else:
            raise TreeError(f"{tree['system']}/{node_id}: node is neither a question nor an outcome")

    seen, stack = set(), set()

    def visit(node_id):
        if node_id in stack:
            raise TreeError(f"{tree['system']}: loop through '{node_id}'")
        if node_id in seen:
            return
        stack.add(node_id)
        seen.add(node_id)
        for target in nodes[node_id].get("options", {}).values():
            visit(target)
        stack.discard(node_id)

    visit(start)
    unreachable = set(nodes) - seen
    if unreachable:
        raise TreeError(f"{tree['system']}: unreachable nodes {sorted(unreachable)}")
    return True


def walk(tree, answers):
    """Follow the tree with a list of answers. Stops at an outcome, or when answers run out."""
    nodes = tree["nodes"]
    result = Result(system=tree["system"], title=tree["title"])
    current = tree["start"]
    pending = list(answers)
    while "ask" in nodes[current]:
        node = nodes[current]
        if not pending:
            return result  # incomplete: the agent still has to ask this question
        answer = str(pending.pop(0)).strip().lower()
        if answer not in node["options"]:
            raise TreeError(f"'{answer}' is not an option for '{node['ask']}'. Options: {list(node['options'])}")
        result.steps.append(Step(current, node["ask"], answer, node.get("how_to_check", "")))
        current = node["options"][answer]
    result.outcome = nodes[current]["outcome"]
    result.outcome_id = current
    return result


def next_question(tree, answers):
    """The node the agent should ask next, or None when the walk reached an outcome."""
    result = walk(tree, answers)
    if result.outcome:
        return None
    current = result.steps[-1].node if result.steps else tree["start"]
    if result.steps:
        current = tree["nodes"][current]["options"][result.steps[-1].answer]
    return current, tree["nodes"][current]


def leaves(tree):
    return [n for n, node in tree["nodes"].items() if "outcome" in node]


def paths_to_leaves(tree):
    """Every answer sequence that reaches an outcome. Used by the tests to cover every leaf."""
    nodes, found = tree["nodes"], []

    def go(node_id, answers):
        node = nodes[node_id]
        if "outcome" in node:
            found.append((node_id, answers))
            return
        for answer, target in node["options"].items():
            go(target, answers + [answer])

    go(tree["start"], [])
    return found
