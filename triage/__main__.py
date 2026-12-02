"""Command line: python -m triage <command>."""
import argparse
import json
import pathlib
import sys

from . import engine, netdiag, plain, ticket

ROOT = pathlib.Path(__file__).resolve().parent.parent


def cmd_systems(_args):
    for system in engine.available_systems():
        tree = engine.load_tree(system)
        print(f"{system:10} {tree['title']} ({len(engine.leaves(tree))} outcomes)")


def cmd_ask(args):
    """Interactive walk for a live call."""
    tree = engine.load_tree(args.system)
    answers = []
    print(f"{tree['title']}. Type the customer's answer, or 'q' to stop.\n")
    while True:
        nxt = engine.next_question(tree, answers)
        if nxt is None:
            break
        _, node = nxt
        print(node["ask"])
        if node.get("how_to_check"):
            print(f"  how to check: {node['how_to_check']}")
        options = "/".join(node["options"])
        answer = input(f"  [{options}] > ").strip().lower()
        if answer == "q":
            return 1
        if answer in node["options"]:
            answers.append(answer)
    result = engine.walk(tree, answers)
    o = result.outcome
    print(f"\nFinding: {o['finding']}\nPlan B: {o['plan_b']}\nField: {o['field_action']}")
    print("\nAnswers for a scenario file:", json.dumps(answers))
    return 0


def cmd_ticket(args):
    scenario = json.loads(pathlib.Path(args.scenario).read_text(encoding="utf-8"))
    t = ticket.build(scenario)
    print(json.dumps(t, indent=2) if args.json else ticket.to_markdown(t))


def cmd_demo(_args):
    for path in sorted((ROOT / "scenarios").glob("*.json")):
        t = ticket.build(json.loads(path.read_text(encoding="utf-8")))
        print(f"{path.name:38} {t['system']:28} {t['severity']:7} {t['status']}")


def cmd_lint(_args):
    """Check every tree and every customer message. Exit 1 on any problem."""
    problems = 0
    for system in engine.available_systems():
        tree = engine.load_tree(system)
        for leaf in engine.leaves(tree):
            message = tree["nodes"][leaf]["outcome"]["customer_message"]
            found = plain.jargon_in(message)
            stats = plain.reading_check(message)
            if found or stats["longest"] > 25:
                problems += 1
                print(f"{system}/{leaf}: jargon {found}, longest sentence {stats['longest']} words")
    print("ok" if not problems else f"{problems} messages to rewrite")
    return 1 if problems else 0


def cmd_netcheck(args):
    report = netdiag.run_all(internet_host=args.host, names=args.names, count=args.count, mdns=not args.no_mdns)
    if args.json:
        print(json.dumps(report, indent=2))
        return
    for v in report["verdicts"]:
        print("-", v)
    for service, instances in report.get("mdns", {}).get("services", {}).items():
        print(f"  {service}: {len(instances)}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="triage", description="Smart-home triage assistant")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("systems", help="list the decision trees").set_defaults(func=cmd_systems)
    a = sub.add_parser("ask", help="walk a tree interactively during a call")
    a.add_argument("system")
    a.set_defaults(func=cmd_ask)
    t = sub.add_parser("ticket", help="build the field ticket from a scenario file")
    t.add_argument("scenario")
    t.add_argument("--json", action="store_true")
    t.set_defaults(func=cmd_ticket)
    sub.add_parser("demo", help="build a ticket for every example scenario").set_defaults(func=cmd_demo)
    sub.add_parser("lint", help="check trees and plain-English messages").set_defaults(func=cmd_lint)
    n = sub.add_parser("netcheck", help="run the network checks on this machine's network")
    n.add_argument("--host", default="1.1.1.1")
    n.add_argument("--names", nargs="+", default=["example.com", "github.com"])
    n.add_argument("--count", type=int, default=5)
    n.add_argument("--no-mdns", action="store_true")
    n.add_argument("--json", action="store_true")
    n.set_defaults(func=cmd_netcheck)
    args = p.parse_args(argv)
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
