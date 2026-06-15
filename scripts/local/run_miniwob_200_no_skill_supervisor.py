#!/usr/bin/env python3
"""Run the 200-episode MiniWoB baseline without learned skills.

This script uses the same episode order as run_miniwob_200_supervisor.py, but
invokes the focused runner in eval mode with an empty skill directory. That
means no induced action file is loaded and no new skills are induced.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

from run_miniwob_200_supervisor import (
    PYTHON,
    REPO,
    ROOT,
    build_episodes,
    copy_prompt_logs,
    load_inner_item,
    read_json,
    start_server,
    stop_process,
    write_env_file,
    write_json,
    write_step_trace,
)


def load_episode_order(path: Path, total: int) -> list[str]:
    if path.exists():
        envs = [
            line.strip()
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        if len(envs) >= total:
            return envs[:total]

    episodes = build_episodes(total)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(episodes) + "\n", encoding="utf-8")
    return episodes


def run_episode(
    *,
    env_id: str,
    index: int,
    out_root: Path,
    debug_root: Path,
    skills_dir: Path,
    model: str,
    provider: str,
    port: int,
    max_steps: int,
    timeout_s: int,
) -> dict[str, Any]:
    safe_env = env_id.replace("/", "_").replace(".", "_")
    episode_dir = out_root / f"{index:03d}_{safe_env}"
    debug_dir = debug_root / f"{index:03d}_{safe_env}"
    episode_dir.mkdir(parents=True, exist_ok=True)
    debug_dir.mkdir(parents=True, exist_ok=True)

    env_file = out_root / "_env_files" / f"{index:03d}_{safe_env}.txt"
    write_env_file(env_file, env_id)

    env = os.environ.copy()
    env["MINIWOB_URL"] = f"http://127.0.0.1:{port}/miniwob/"
    env["POLYSKILL_OSS_API_BASE"] = env.get("POLYSKILL_OSS_API_BASE") or env.get("OPENAI_BASE_URL", "")
    env["POLYSKILL_OSS_API_KEY"] = env.get("POLYSKILL_OSS_API_KEY") or env.get("OPENAI_API_KEY", "")
    env["POLYSKILL_DEBUG_LOG_DIR"] = str(debug_dir)

    cmd = [
        str(PYTHON),
        "scripts/local/run_miniwob_focused_polyskill.py",
        "--mode",
        "eval",
        "--env-list",
        str(env_file),
        "--out",
        str(episode_dir),
        "--skills",
        str(skills_dir),
        "--provider",
        provider,
        "--model",
        model,
        "--max-steps",
        str(max_steps),
    ]

    stdout_path = episode_dir / "runner.stdout.log"
    start = time.time()
    timeout = False
    with stdout_path.open("w", encoding="utf-8") as stdout:
        proc = subprocess.Popen(
            cmd,
            cwd=str(REPO),
            env=env,
            stdout=stdout,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            returncode = proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timeout = True
            try:
                os.killpg(proc.pid, 15)
                proc.wait(timeout=20)
            except Exception:
                os.killpg(proc.pid, 9)
                proc.wait()
            returncode = proc.returncode
    elapsed = time.time() - start

    item = load_inner_item(episode_dir / "summary.json", env_id, index, elapsed, timeout, returncode)
    task_dir = Path(item["task_dir"]) if item.get("task_dir") else None
    prompt_files = copy_prompt_logs(debug_dir, episode_dir)
    step_trace = write_step_trace(task_dir, episode_dir / "step_trace.txt")

    item.update(
        {
            "episode_index": index,
            "episode_dir": str(episode_dir),
            "debug_dir": str(debug_dir),
            "runner_stdout": str(stdout_path),
            "action_file_before_snapshot": None,
            "action_file_after_snapshot": None,
            "prompt_files": prompt_files,
            "step_trace": step_trace,
            "baseline_mode": "no_skill_no_induction",
        }
    )
    write_json(episode_dir / "episode_manifest.json", item)
    return item


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episodes", type=int, default=200)
    parser.add_argument("--out", default=str(ROOT / "results" / "miniwob_200_no_skill_deepseek_pro"))
    parser.add_argument("--debug", default=str(ROOT / "results" / "miniwob_200_no_skill_debug_deepseek_pro"))
    parser.add_argument("--skills", default=str(ROOT / "results" / "miniwob_200_no_skill_empty_skills"))
    parser.add_argument("--report", default=str(ROOT / "results" / "miniwob_200_no_skill_deepseek_pro_summary.json"))
    parser.add_argument("--env-list", default=str(ROOT / "configs" / "miniwob_200_online_envs.txt"))
    parser.add_argument("--model", default="deepseek-v4-pro")
    parser.add_argument("--provider", default="openai-compatible")
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--max-steps", type=int, default=30)
    parser.add_argument("--task-timeout-seconds", type=int, default=int(os.environ.get("MINIWOB_TASK_TIMEOUT_SECONDS", "1200")))
    args = parser.parse_args()

    out_root = Path(args.out)
    debug_root = Path(args.debug)
    skills_dir = Path(args.skills)
    report_path = Path(args.report)
    env_list_path = Path(args.env_list)
    out_root.mkdir(parents=True, exist_ok=True)
    debug_root.mkdir(parents=True, exist_ok=True)
    skills_dir.mkdir(parents=True, exist_ok=True)

    action_file = skills_dir / "induced_polymorphic_actions.py"
    if action_file.exists():
        raise RuntimeError(f"No-skill baseline requires an empty skill directory, but found {action_file}")

    episodes = load_episode_order(env_list_path, args.episodes)
    report = read_json(report_path, {"items": []})
    seen = {int(item.get("episode_index")) for item in report.get("items", []) if item.get("episode_index") is not None}

    server = start_server(args.port)
    try:
        for index, env_id in enumerate(episodes):
            if index in seen:
                continue
            item = run_episode(
                env_id=env_id,
                index=index,
                out_root=out_root,
                debug_root=debug_root,
                skills_dir=skills_dir,
                model=args.model,
                provider=args.provider,
                port=args.port,
                max_steps=args.max_steps,
                timeout_s=args.task_timeout_seconds,
            )
            report.setdefault("items", []).append(item)
            successes = sum(1 for x in report["items"] if x.get("success"))
            report.update(
                {
                    "planned_episodes": args.episodes,
                    "completed": len(report["items"]),
                    "success": successes,
                    "failed": len(report["items"]) - successes,
                    "skill_reuse_tasks": 0,
                    "used_skill_actions": [],
                    "baseline_mode": "no_skill_no_induction",
                    "env_list": str(env_list_path),
                    "skills_dir": str(skills_dir),
                    "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                }
            )
            write_json(report_path, report)
            print(json.dumps({k: report[k] for k in ["completed", "success", "failed"]}, ensure_ascii=False))
    finally:
        stop_process(server)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
