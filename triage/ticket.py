"""Turn a finished call into a field ticket with the diagnostic story, masked for privacy."""
import datetime as dt
import json

from . import engine, plain, privacy


def _known(scenario):
    customer = scenario.get("customer", {})
    return {k: customer.get(k) for k in ("name", "address", "email", "phone")} | {
        "account": scenario.get("account_id")
    }


def build(scenario, now=None):
    tree = engine.load_tree(scenario["system"])
    result = engine.walk(tree, scenario["answers"])
    if not result.outcome:
        raise engine.TreeError("the call did not reach an outcome yet: ask the next question before writing the ticket")
    known = _known(scenario)
    o = result.outcome
    created = (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")

    story = []
    for i, step in enumerate(result.steps, 1):
        line = {"step": i, "asked": step.question, "answer": step.answer}
        if step.how_to_check:
            line["how_checked"] = step.how_to_check
        story.append(line)

    ticket = {
        "ticket": scenario.get("id", "draft"),
        "created": created,
        "customer_ref": privacy.customer_ref(scenario.get("account_id", "unknown")),
        "system": result.title,
        "severity": o["severity"],
        "status": "resolved remotely" if o["resolved_remotely"] else "needs field visit",
        "reported": privacy.mask(scenario.get("reported", ""), known),
        "diagnostic_story": story,
        "agent_notes": [privacy.mask(n, known) for n in scenario.get("notes", [])],
        "finding": o["finding"],
        "plan_b": o["plan_b"],
        "field_action": o["field_action"],
        "tools": o.get("tools", []),
        "network_evidence": scenario.get("netcheck", {}),
        "customer_message": plain.customer_summary(result, name=None),
    }
    leftover = privacy.leaks(json.dumps(ticket), known)
    if leftover:
        raise ValueError(f"personal data still in the ticket: {leftover}")
    return ticket


def to_markdown(t):
    out = [
        f"# Ticket {t['ticket']}: {t['system']}",
        "",
        f"- Customer: {t['customer_ref']}",
        f"- Created: {t['created']}",
        f"- Severity: {t['severity']}",
        f"- Status: {t['status']}",
        "",
        "## Reported by the customer",
        "",
        t["reported"] or "(nothing recorded)",
        "",
        "## Diagnostic story",
        "",
    ]
    for s in t["diagnostic_story"]:
        line = f"{s['step']}. {s['asked']} **{s['answer']}**"
        if s.get("how_checked"):
            line += f" (checked by: {s['how_checked']})"
        out.append(line)
    if t["agent_notes"]:
        out += ["", "Agent notes:", ""] + [f"- {n}" for n in t["agent_notes"]]
    out += ["", "## Finding", "", t["finding"], "", "## Plan B (what keeps the customer going today)", "", t["plan_b"]]
    out += ["", "## For the field technician", "", t["field_action"]]
    if t["tools"]:
        out += ["", "Bring: " + ", ".join(t["tools"])]
    if t["network_evidence"]:
        out += ["", "## Network evidence", "", "```", json.dumps(t["network_evidence"], indent=2), "```"]
    out += ["", "## Message sent to the customer", "", t["customer_message"], ""]
    return "\n".join(out)
