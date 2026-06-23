#!/usr/bin/env python3
"""Run a 200-episode MiniWoB online benchmark with per-episode artifacts.

The 200 episodes are generated as:
1. all locally registered MiniWoB task types once;
2. deterministic repeats from the beginning of that list until 200 episodes.

Each episode is executed through run_miniwob_focused_polyskill.py with a shared
online skill directory, so skills induced by earlier episodes can be loaded by
later episodes. The supervisor saves prompt logs, action-file snapshots, and a
plain-text step trace for every episode.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


REPO = Path(os.environ.get("POLYSKILL_REPO", Path(__file__).resolve().parents[2])).resolve()
ROOT = Path(os.environ.get("POLYSKILL_WORKDIR", REPO.parent)).resolve()
MINIWOB_ROOT = Path(os.environ.get("MINIWOB_ROOT", ROOT / "miniwob-plusplus")).resolve()
MINIWOB_HTML = Path(os.environ.get("MINIWOB_HTML", MINIWOB_ROOT / "miniwob" / "html")).resolve()
REGISTRATION = Path(os.environ.get("MINIWOB_REGISTRATION", MINIWOB_ROOT / "miniwob" / "registration.py")).resolve()
PYTHON = Path(os.environ.get("POLYSKILL_PYTHON", sys.executable)).resolve()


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


def registered_miniwob_envs() -> list[str]:
    text = REGISTRATION.read_text(encoding="utf-8")
    ids = re.findall(r'id="miniwob/([^"]+)-v1"', text)
    return [f"browsergym/miniwob.{name}" for name in ids]


def build_episodes(total: int) -> list[str]:
    envs = registered_miniwob_envs()
    if not envs:
        raise RuntimeError(f"No MiniWoB envs found in {REGISTRATION}")
    episodes = list(envs)
    i = 0
    while len(episodes) < total:
        episodes.append(envs[i % len(envs)])
        i += 1
    return episodes[:total]


def write_env_file(path: Path, env_id: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(env_id + "\n", encoding="utf-8")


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


def copy_if_exists(src: Path, dst: Path) -> str | None:
    if not src.exists():
        return None
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return str(dst)


def load_inner_item(summary_path: Path, env_id: str, index: int, elapsed: float, timeout: bool, returncode: int | None) -> dict[str, Any]:
    summary = read_json(summary_path, {})
    items = summary.get("items") or []
    if items:
        item = dict(items[-1])
    else:
        item = {
            "index": index,
            "env_id": env_id,
            "goal": env_id,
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
    item["elapsed_seconds"] = elapsed
    item["timeout"] = timeout
    item["runner_returncode"] = returncode
    return item


def write_step_trace(task_dir: Path | None, output_path: Path) -> str | None:
    if task_dir is None or not task_dir.exists():
        output_path.write_text("No trajectory directory was saved for this episode.\n", encoding="utf-8")
        return str(output_path)
    try:
        from polyskill.trajectory import load_trajectory

        trajectory = load_trajectory(str(task_dir))
    except Exception as exc:
        output_path.write_text(f"Could not load trajectory: {exc!r}\n", encoding="utf-8")
        return str(output_path)

    lines = []
    for step in getattr(trajectory, "steps", []) or []:
        try:
            step_index = int(step.get("step"))
        except Exception:
            step_index = len(lines)
        reward = step.get("reward")
        action = str(step.get("action")).replace("\n", "\\n")
        lines.append(f"step {step_index:02d}: reward={reward} action={action}")
        obs = step.get("obs") or {}
        err = obs.get("last_action_error") if isinstance(obs, dict) else None
        if err:
            lines.append(f"         last_action_error={str(err).replace(chr(10), ' ')[:500]}")
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(output_path)


def copy_prompt_logs(debug_dir: Path, episode_dir: Path) -> list[str]:
    prompt_dir = episode_dir / "prompts"
    prompt_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    trace_lines = []
    for src in sorted(debug_dir.glob("executor_debug_*.json")):
        dst = prompt_dir / src.name
        shutil.copy2(src, dst)
        copied.append(str(dst))
        try:
            payload = json.loads(src.read_text(encoding="utf-8"))
        except Exception as exc:
            trace_lines.append(f"## {src.name}\nCould not read prompt log: {exc!r}\n")
            continue

        txt_dst = prompt_dir / f"{src.stem}.txt"
        prompt = str(payload.get("prompt") or "")
        response = str(payload.get("response") or "")
        final_action = str(payload.get("final_action") or payload.get("extracted_action") or "")
        last_action_error = str(payload.get("last_action_error") or "")
        txt = [
            f"source: {src.name}",
            f"kind: {payload.get('kind', '')}",
            f"goal: {payload.get('goal', '')}",
            f"subtask: {payload.get('subtask', '')}",
            f"final_action: {final_action}",
            f"last_action_error: {last_action_error}",
            "",
            "=== response ===",
            response,
            "",
            "=== prompt ===",
            prompt,
            "",
        ]
        txt_dst.write_text("\n".join(txt), encoding="utf-8")
        copied.append(str(txt_dst))

        trace_lines.extend(
            [
                f"## {src.name}",
                f"goal: {payload.get('goal', '')}",
                f"subtask: {payload.get('subtask', '')}",
                f"final_action: {final_action}",
                f"last_action_error: {last_action_error}",
                f"response: {response.replace(chr(10), ' ')[:1000]}",
                "",
            ]
        )
    if trace_lines:
        trace_path = episode_dir / "prompt_trace.txt"
        trace_path.write_text("\n".join(trace_lines), encoding="utf-8")
        copied.append(str(trace_path))
    return copied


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

    action_file = skills_dir / "induced_polymorphic_actions.py"
    action_before_snapshot = copy_if_exists(action_file, episode_dir / "action_file_before.py")

    env = os.environ.copy()
    env["MINIWOB_URL"] = f"http://127.0.0.1:{port}/miniwob/"
    env["POLYSKILL_OSS_API_BASE"] = env.get("POLYSKILL_OSS_API_BASE") or env.get("OPENAI_BASE_URL", "")
    env["POLYSKILL_OSS_API_KEY"] = env.get("POLYSKILL_OSS_API_KEY") or env.get("OPENAI_API_KEY", "")
    env["POLYSKILL_DEBUG_LOG_DIR"] = str(debug_dir)

    cmd = [
        str(PYTHON),
        "scripts/local/run_miniwob_focused_polyskill.py",
        "--mode",
        "online",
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
    proc = subprocess.Popen(
        cmd,
        cwd=str(REPO),
        env=env,
        stdout=stdout_path.open("w", encoding="utf-8"),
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

    item = load_inner_item(episode_dir / "summary.json", env_id, index, elapsed, timeout, returncode)
    action_after_snapshot = copy_if_exists(action_file, episode_dir / "action_file_after.py")
    prompt_files = copy_prompt_logs(debug_dir, episode_dir)
    task_dir = Path(item["task_dir"]) if item.get("task_dir") else None
    step_trace = write_step_trace(task_dir, episode_dir / "step_trace.txt")

    item.update(
        {
            "episode_index": index,
            "episode_dir": str(episode_dir),
            "debug_dir": str(debug_dir),
            "runner_stdout": str(stdout_path),
            "action_file_before_snapshot": action_before_snapshot,
            "action_file_after_snapshot": action_after_snapshot,
            "prompt_files": prompt_files,
            "step_trace": step_trace,
        }
    )
    write_json(episode_dir / "episode_manifest.json", item)
    return item


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episodes", type=int, default=200)
    parser.add_argument("--out", default=str(ROOT / "results" / "miniwob_200_online_deepseek_pro"))
    parser.add_argument("--debug", default=str(ROOT / "results" / "miniwob_200_debug_deepseek_pro"))
    parser.add_argument("--skills", default=str(ROOT / "results" / "miniwob_200_skills_deepseek_pro"))
    parser.add_argument("--report", default=str(ROOT / "results" / "miniwob_200_online_deepseek_pro_summary.json"))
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

    episodes = build_episodes(args.episodes)
    env_list_path.parent.mkdir(parents=True, exist_ok=True)
    env_list_path.write_text("\n".join(episodes) + "\n", encoding="utf-8")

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
                    "skill_reuse_tasks": sum(1 for x in report["items"] if x.get("used_skill_actions")),
                    "used_skill_actions": sorted({a for x in report["items"] for a in x.get("used_skill_actions", [])}),
                    "registered_unique_task_types": len(registered_miniwob_envs()),
                    "env_list": str(env_list_path),
                    "skills_dir": str(skills_dir),
                    "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                }
            )
            write_json(report_path, report)
            print(json.dumps({k: report[k] for k in ["completed", "success", "failed", "skill_reuse_tasks"]}, ensure_ascii=False))
    finally:
        stop_process(server)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
