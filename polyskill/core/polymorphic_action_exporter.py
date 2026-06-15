"""Export persisted polymorphic skills as BrowserGym custom actions."""

from __future__ import annotations

import ast
import json
from pathlib import Path


DENYLISTED_ACTIONS = {
    # Fixed-BID/no-argument click/focus/select helpers from trajectories.
    # They overfit one DOM and pollute later eval.
    "click_ok_button",
    "click_submit",
    "close_dialog",
    "click_dialog_ok",
    "focus_textbox",
    "focus_first_input",
    "select_and_submit",
    "select_option",
}


def existing_action_names() -> set[str]:
    """Return action names already provided by PolySkill/BrowserGym."""
    try:
        from polyskill.agents.agent.asi_utils.utils import initialize_custom_action_set

        action_set = initialize_custom_action_set(None)
        return set(action_set.action_set.keys())
    except Exception:
        return set()


def parse_method_source(source: str) -> tuple[str, ast.FunctionDef] | None:
    """Extract the first method from a generated concrete class source."""
    tree = ast.parse(source)

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.FunctionDef):
                    return node.name, item

    return None


def method_to_function_source(method: ast.FunctionDef, description: str, example_value: str) -> str:
    """Convert a class method into a top-level BrowserGym custom action."""
    method = ast.fix_missing_locations(method)

    if method.args.args and method.args.args[0].arg == "self":
        method.args.args = method.args.args[1:]

    args = [arg.arg for arg in method.args.args]
    example_args = [repr(example_value) for _ in args]

    doc = f'''{description}

    Examples:
        {method.name}({", ".join(example_args)})
'''
    method.body.insert(0, ast.Expr(value=ast.Constant(value=doc.strip())))

    return ast.unparse(method)


def is_fixed_bid_no_arg_action(method: ast.FunctionDef) -> bool:
    args = [arg.arg for arg in method.args.args]
    if args and args[0] == "self":
        args = args[1:]
    if args:
        return False

    calls = [
        node
        for node in ast.walk(method)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    ]
    fixed_targets = {"click", "focus"}
    for call in calls:
        if call.func.id in fixed_targets and call.args:
            first = call.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str) and first.value.isdigit():
                return True
    return False


def export_actions(storage: Path) -> Path:
    """Export persisted polymorphic skills under *storage* to an action file."""
    skills_path = storage / "polymorphic_skills.json"
    output_path = storage / "induced_polymorphic_actions.py"

    data = json.loads(skills_path.read_text())
    builtins = existing_action_names()

    exported = []
    skipped = []

    for skill in data.get("skills", []):
        name = skill.get("name")
        description = skill.get("description", "")
        examples = skill.get("task_examples", [])
        example_value = "example"

        if examples:
            text = examples[0]
            if '"' in text:
                parts = text.split('"')
                if len(parts) >= 3:
                    example_value = parts[1]
            else:
                words = text.split()
                if len(words) >= 2:
                    example_value = words[1].strip(".,:")

        if name in builtins:
            skipped.append({"name": name, "reason": "duplicates built-in action"})
            continue
        if name in DENYLISTED_ACTIONS:
            skipped.append({"name": name, "reason": "denylisted fixed-BID or low-quality action"})
            continue

        content_file = skill.get("content_file")
        if not content_file:
            skipped.append({"name": name, "reason": "missing content_file"})
            continue

        source = Path(content_file).read_text()
        parsed = parse_method_source(source)
        if not parsed:
            skipped.append({"name": name, "reason": "could not parse concrete method"})
            continue

        _, method = parsed
        if method.name in builtins:
            skipped.append({"name": method.name, "reason": "duplicates built-in action"})
            continue
        if method.name in DENYLISTED_ACTIONS:
            skipped.append({"name": method.name, "reason": "denylisted fixed-BID or low-quality action"})
            continue
        if is_fixed_bid_no_arg_action(method):
            skipped.append({"name": method.name, "reason": "no-arg fixed-BID click/focus action"})
            continue

        exported.append(method_to_function_source(method, description, example_value))

    header = [
        "# Auto-generated from polymorphic_skills.json",
        "# This file exposes non-duplicate polymorphic skills as PolySkill custom actions.",
        f"# Exported actions: {len(exported)}",
        f"# Skipped actions: {len(skipped)}",
    ]

    if skipped:
        header.append("#")
        for item in skipped:
            header.append(f"# Skipped {item['name']}: {item['reason']}")

    output_path.write_text("\n".join(header) + "\n\n" + "\n\n".join(exported) + "\n")

    return output_path
