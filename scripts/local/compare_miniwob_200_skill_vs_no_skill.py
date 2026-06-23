#!/usr/bin/env python3
"""Compare MiniWoB 200-episode with-skill and no-skill summaries."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("POLYSKILL_WORKDIR", Path.cwd())).resolve()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def item_key(item: dict[str, Any]) -> int:
    value = item.get("episode_index", item.get("index"))
    if value is None:
        raise ValueError(f"Summary item has no episode index: {item}")
    return int(value)


def index_items(summary: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {item_key(item): item for item in summary.get("items", [])}


def short_error(item: dict[str, Any]) -> str:
    error = item.get("error")
    if not error:
        if item.get("timeout"):
            return "timeout"
        return ""
    return str(error).replace("\n", " ")[:160]


def row(index: int, no_skill: dict[str, Any], with_skill: dict[str, Any]) -> dict[str, Any]:
    return {
        "episode_index": index,
        "env_id": with_skill.get("env_id") or no_skill.get("env_id"),
        "no_skill_success": bool(no_skill.get("success")),
        "with_skill_success": bool(with_skill.get("success")),
        "no_skill_reward": float(no_skill.get("reward") or 0.0),
        "with_skill_reward": float(with_skill.get("reward") or 0.0),
        "with_skill_used_actions": with_skill.get("used_skill_actions") or [],
        "with_skill_skills_available_before": with_skill.get("skills_available_before"),
        "with_skill_induced": with_skill.get("skill_induced"),
        "no_skill_error": short_error(no_skill),
        "with_skill_error": short_error(with_skill),
        "no_skill_episode_dir": no_skill.get("episode_dir"),
        "with_skill_episode_dir": with_skill.get("episode_dir"),
        "no_skill_step_trace": no_skill.get("step_trace"),
        "with_skill_step_trace": with_skill.get("step_trace"),
    }


def markdown_table(title: str, rows: list[dict[str, Any]]) -> list[str]:
    lines = [f"## {title}", ""]
    if not rows:
        lines.extend(["None.", ""])
        return lines

    lines.extend(
        [
            "| index | env_id | no_skill | with_skill | used_skill_actions | no_skill_error | with_skill_error |",
            "|---:|---|---:|---:|---|---|---|",
        ]
    )
    for item in rows:
        used = ", ".join(item["with_skill_used_actions"])
        lines.append(
            "| {episode_index} | {env_id} | {no_skill_success} ({no_skill_reward:g}) | "
            "{with_skill_success} ({with_skill_reward:g}) | {used} | {no_skill_error} | {with_skill_error} |".format(
                used=used,
                **item,
            )
        )
    lines.append("")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--with-skill",
        default=str(ROOT / "results" / "miniwob_200_online_deepseek_pro_summary.json"),
    )
    parser.add_argument(
        "--no-skill",
        default=str(ROOT / "results" / "miniwob_200_no_skill_deepseek_pro_summary.json"),
    )
    parser.add_argument(
        "--out-json",
        default=str(ROOT / "results" / "miniwob_200_skill_vs_no_skill_comparison.json"),
    )
    parser.add_argument(
        "--out-md",
        default=str(ROOT / "results" / "miniwob_200_skill_vs_no_skill_comparison.md"),
    )
    args = parser.parse_args()

    with_summary = read_json(Path(args.with_skill))
    no_summary = read_json(Path(args.no_skill))
    with_items = index_items(with_summary)
    no_items = index_items(no_summary)
    common = sorted(set(with_items) & set(no_items))

    rows = [row(index, no_items[index], with_items[index]) for index in common]
    skill_success_no_skill_fail = [x for x in rows if x["with_skill_success"] and not x["no_skill_success"]]
    skill_fail_no_skill_success = [x for x in rows if not x["with_skill_success"] and x["no_skill_success"]]
    both_success = [x for x in rows if x["with_skill_success"] and x["no_skill_success"]]
    both_fail = [x for x in rows if not x["with_skill_success"] and not x["no_skill_success"]]
    changed_with_explicit_skill_use = [
        x
        for x in skill_success_no_skill_fail + skill_fail_no_skill_success
        if x["with_skill_used_actions"]
    ]

    comparison = {
        "with_skill_summary": str(Path(args.with_skill)),
        "no_skill_summary": str(Path(args.no_skill)),
        "common_episodes": len(common),
        "with_skill_success": sum(1 for x in rows if x["with_skill_success"]),
        "no_skill_success": sum(1 for x in rows if x["no_skill_success"]),
        "skill_success_no_skill_fail_count": len(skill_success_no_skill_fail),
        "skill_fail_no_skill_success_count": len(skill_fail_no_skill_success),
        "both_success_count": len(both_success),
        "both_fail_count": len(both_fail),
        "changed_with_explicit_skill_use_count": len(changed_with_explicit_skill_use),
        "skill_success_no_skill_fail": skill_success_no_skill_fail,
        "skill_fail_no_skill_success": skill_fail_no_skill_success,
        "both_success": both_success,
        "both_fail": both_fail,
        "changed_with_explicit_skill_use": changed_with_explicit_skill_use,
    }

    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(comparison, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# MiniWoB 200 Skill vs No-Skill Comparison",
        "",
        f"- with_skill_summary: `{comparison['with_skill_summary']}`",
        f"- no_skill_summary: `{comparison['no_skill_summary']}`",
        f"- common_episodes: {comparison['common_episodes']}",
        f"- with_skill_success: {comparison['with_skill_success']}",
        f"- no_skill_success: {comparison['no_skill_success']}",
        f"- skill_success_no_skill_fail: {comparison['skill_success_no_skill_fail_count']}",
        f"- skill_fail_no_skill_success: {comparison['skill_fail_no_skill_success_count']}",
        f"- changed_with_explicit_skill_use: {comparison['changed_with_explicit_skill_use_count']}",
        "",
    ]
    lines.extend(markdown_table("With Skill Succeeded, No Skill Failed", skill_success_no_skill_fail))
    lines.extend(markdown_table("No Skill Succeeded, With Skill Failed", skill_fail_no_skill_success))
    lines.extend(markdown_table("Changed Outcomes With Explicit Skill Calls", changed_with_explicit_skill_use))

    out_md = Path(args.out_md)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(lines), encoding="utf-8")

    print(json.dumps({k: comparison[k] for k in (
        "common_episodes",
        "with_skill_success",
        "no_skill_success",
        "skill_success_no_skill_fail_count",
        "skill_fail_no_skill_success_count",
        "changed_with_explicit_skill_use_count",
    )}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
