#!/usr/bin/env python3
"""Run MiniWoB online stages task-by-task with timeout/resume.

This supervisor is intended for unattended overnight runs. It keeps one shared
polymorphic skill directory, runs each MiniWoB task through the focused online
runner, and treats timeout/crash as a failed task before continuing.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


ROOT = Path("/home/hjy/PolySkill-WebArena-Shopping")
REPO = ROOT / "code" / "PolySkill-dev"
MINIWOB_HTML = ROOT / "code" / "miniwob-plusplus" / "miniwob" / "html"
PYTHON = Path("/home/hjy/miniconda3/envs/polyskill-dev/bin/python")


STAGES = {
    "stage_a_tail": ROOT / "results" / "miniwob_stage_a_tail_envs.txt",
    "stage_b": ROOT / "configs" / "miniwob_stage_b_online_envs.txt",
    "stage_c": ROOT / "configs" / "miniwob_stage_c_online_envs.txt",
    "stage_d": ROOT / "configs" / "miniwob_stage_d_online_envs.txt",
}


def load_envs(path: Path) -> list[str]:
    return [
        line.strip()
        for line in path.read_text().splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def write_env_file(path: Path, env_id: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(env_id + "\n", encoding="utf-8")


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def ensure_stage_a_tail() -> None:
    """Create a one-task tail file when the interrupted Stage A needs finishing."""
    full = load_envs(ROOT / "configs" / "miniwob_stage_a_online_envs.txt")
    summary_path = ROOT / "results" / "miniwob_stage_a_rerun_prompt_rule_online_deepseek_pro" / "summary.json"
    summary = read_json(summary_path, {})
    completed = int(summary.get("completed") or 0)
    remaining = full[completed:]
    tail = STAGES["stage_a_tail"]
    if remaining:
        tail.write_text("\n".join(remaining) + "\n", encoding="utf-8")
    else:
        tail.write_text("", encoding="utf-8")


def start_server(port: int) -> subprocess.Popen:
    proc = subprocess.Popen(
        [str(PYTHON), "-m", "http.server", str(port), "--bind", "127.0.0.1"],
        cwd=str(MINIWOB_HTML),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    time.sleep(1)
    return proc


def stop_process(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=10)
    except Exception:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except Exception:
            pass


def summarize_single_run(summary_path: Path, env_id: str, stage: str, index: int, elapsed: float, timeout: bool, returncode: int | None) -> dict[str, Any]:
    summary = read_json(summary_path, {})
    items = summary.get("items") or []
    if items:
        item = dict(items[-1])
    else:
        item = {
            "index": index,
            "env_id": env_id,
            "reward": 0.0,
            "success": False,
            "skills_available_before": None,
            "action_file_before": None,
            "action_file_after": None,
            "used_skill_actions": [],
            "skill_induced": None,
            "task_dir": None,
            "error": "timeout" if timeout else f"runner_returncode={returncode}",
        }
    item["stage"] = stage
    item["stage_index"] = index
    item["elapsed_seconds"] = elapsed
    item["timeout"] = timeout
    item["runner_returncode"] = returncode
    return item


def run_task(
    *,
    env_id: str,
    stage: str,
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
    task_env_file = out_root / "_env_files" / f"{stage}_{index:03d}.txt"
    write_env_file(task_env_file, env_id)
    task_out = out_root / stage / f"{index:03d}_{env_id.replace('/', '_').replace('.', '_')}"
    task_debug = debug_root / stage / f"{index:03d}_{env_id.replace('/', '_').replace('.', '_')}"
    task_out.mkdir(parents=True, exist_ok=True)
    task_debug.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["MINIWOB_URL"] = f"http://127.0.0.1:{port}/miniwob/"
    env["POLYSKILL_OSS_API_BASE"] = env.get("POLYSKILL_OSS_API_BASE") or env.get("OPENAI_BASE_URL", "")
    env["POLYSKILL_OSS_API_KEY"] = env.get("POLYSKILL_OSS_API_KEY") or env.get("OPENAI_API_KEY", "")
    env["POLYSKILL_DEBUG_LOG_DIR"] = str(task_debug)

    cmd = [
        str(PYTHON),
        "scripts/local/run_miniwob_focused_polyskill.py",
        "--mode",
        "online",
        "--env-list",
        str(task_env_file),
        "--out",
        str(task_out),
        "--skills",
        str(skills_dir),
        "--provider",
        provider,
        "--model",
        model,
        "--max-steps",
        str(max_steps),
    ]

    start = time.time()
    timeout = False
    proc = subprocess.Popen(
        cmd,
        cwd=str(REPO),
        env=env,
        stdout=(task_out / "runner.stdout.log").open("w", encoding="utf-8"),
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    try:
        returncode = proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        timeout = True
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=20)
        except Exception:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        returncode = proc.returncode

    elapsed = time.time() - start
    return summarize_single_run(task_out / "summary.json", env_id, stage, index, elapsed, timeout, returncode)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skills", default=str(ROOT / "results" / "miniwob_stage_a_rerun_prompt_rule_skills_deepseek_pro"))
    parser.add_argument("--out", default=str(ROOT / "results" / "miniwob_overnight_online_deepseek_pro"))
    parser.add_argument("--debug", default=str(ROOT / "results" / "miniwob_overnight_debug_deepseek_pro"))
    parser.add_argument("--report", default=str(ROOT / "results" / "miniwob_overnight_report_deepseek_pro.json"))
    parser.add_argument("--model", default="deepseek-v4-pro")
    parser.add_argument("--provider", default="openai-compatible")
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--max-steps", type=int, default=30)
    parser.add_argument("--task-timeout-seconds", type=int, default=int(os.environ.get("MINIWOB_TASK_TIMEOUT_SECONDS", "1200")))
    args = parser.parse_args()

    ensure_stage_a_tail()
    out_root = Path(args.out)
    debug_root = Path(args.debug)
    skills_dir = Path(args.skills)
    report_path = Path(args.report)
    out_root.mkdir(parents=True, exist_ok=True)
    debug_root.mkdir(parents=True, exist_ok=True)

    report = read_json(report_path, {"items": []})
    seen = {(item.get("stage"), item.get("stage_index"), item.get("env_id")) for item in report.get("items", [])}

    server = start_server(args.port)
    try:
        for stage, env_path in STAGES.items():
            envs = load_envs(env_path) if env_path.exists() else []
            for index, env_id in enumerate(envs):
                key = (stage, index, env_id)
                if key in seen:
                    continue
                item = run_task(
                    env_id=env_id,
                    stage=stage,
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
                seen.add(key)
                successes = sum(1 for x in report["items"] if x.get("success"))
                report.update(
                    {
                        "total_recorded": len(report["items"]),
                        "success": successes,
                        "failed": len(report["items"]) - successes,
                        "skill_reuse_tasks": sum(1 for x in report["items"] if x.get("used_skill_actions")),
                        "used_skill_actions": sorted({a for x in report["items"] for a in x.get("used_skill_actions", [])}),
                        "skills_dir": str(skills_dir),
                        "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                    }
                )
                write_json(report_path, report)
    finally:
        stop_process(server)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
