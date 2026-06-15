"""
Resume all-MiniWoB PolySkill run from the existing summary.json.

这段脚本做什么：
1. 读取已经跑过的 summary.json；
2. 找到已经完成的任务 index；
3. 从下一个 MiniWoB 任务继续跑；
4. 继续复用同一个 skill library；
5. 每完成一个任务就更新 summary.json，避免中断后丢失结果。
"""

import json
import os
import traceback
from pathlib import Path

import browsergym.miniwob  # noqa: F401, registers MiniWoB envs
import gymnasium as gym

from polyskill.evaluation import eval_loop
from polyskill.evaluation.eval_config import AgentConfig, BenchmarkConfig
from polyskill.trajectory import load_trajectory
from polyskill.core.simple_inducer import SimpleSkillInducer


ROOT = Path.home() / "PolySkill-WebArena-Shopping"
OUT_DIR = ROOT / "results" / "miniwob_polyskill_all"
SKILL_DIR = ROOT / "results" / "miniwob_polyskill_skills"
SUMMARY_PATH = OUT_DIR / "summary.json"


def make_agent_config() -> AgentConfig:
    return AgentConfig(
        name="hsm_v3_with_polyskill",
        model={
            "provider": "openai-compatible",
            "name": "deepseek-chat",
            "temperature": 0.0,
            "max_tokens": 256,
        },
        enable_skill_induction=True,
        skill_storage_path=str(SKILL_DIR),
        auto_export_skills=True,
    )


def collect_miniwob_envs() -> list[str]:
    return sorted(
        env_id
        for env_id in gym.envs.registry.keys()
        if env_id.startswith("browsergym/miniwob.")
    )


def load_existing_items() -> list[dict]:
    if not SUMMARY_PATH.exists():
        return []
    data = json.loads(SUMMARY_PATH.read_text())
    return data.get("items", [])


def safe_load_trajectory(task_dir: Path):
    try:
        return load_trajectory(str(task_dir))
    except Exception as exc:
        print(f"  Could not load trajectory: {exc}")
        return None


def save_summary(env_ids: list[str], items: list[dict]) -> None:
    success_count = sum(1 for x in items if x.get("success"))
    skills_path = SKILL_DIR / "skills.json"
    skills_learned = None
    if skills_path.exists():
        try:
            skills_data = json.loads(skills_path.read_text())
            skills_learned = len(skills_data.get("skills", []))
        except Exception:
            skills_learned = None

    summary = {
        "benchmark": "MiniWoB all registered tasks",
        "total_registered": len(env_ids),
        "completed": len(items),
        "success": success_count,
        "failed": len(items) - success_count,
        "success_rate_so_far": success_count / len(items) if items else 0.0,
        "skills_learned": skills_learned,
        "skill_storage_path": str(SKILL_DIR),
        "items": items,
    }
    SUMMARY_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2))


MAX_COMPLETED = 100


def main() -> None:
    if not os.environ.get("MINIWOB_URL"):
        raise RuntimeError("MINIWOB_URL is not set.")
    if not os.environ.get("POLYSKILL_OSS_API_KEY"):
        raise RuntimeError("POLYSKILL_OSS_API_KEY is not set.")

    env_ids = collect_miniwob_envs()
    existing_items = load_existing_items()
    completed_indices = {item["index"] for item in existing_items}

    print(f"registered MiniWoB tasks: {len(env_ids)}")
    print(f"already completed: {len(existing_items)}")
    print(f"resume output dir: {OUT_DIR}")
    print(f"skill dir: {SKILL_DIR}")

    agent_config = make_agent_config()
    benchmark_config = BenchmarkConfig(dataset="miniwob", max_steps=10, headless=True)
    inducer = SimpleSkillInducer(storage_path=str(SKILL_DIR))

    items = existing_items

    for index, env_id in enumerate(env_ids):
        if len(items) >= MAX_COMPLETED:
            print(f"Reached MAX_COMPLETED={MAX_COMPLETED}; stopping.")
            break
        if index in completed_indices:
            continue

        safe_name = env_id.replace("/", "_").replace(".", "_")
        task_dir = OUT_DIR / f"{index:03d}_{safe_name}"
        task_dir.mkdir(parents=True, exist_ok=True)

        print("=" * 80)
        print(f"[{index + 1}/{len(env_ids)}] {env_id}")
        print(f"task_dir: {task_dir}")

        item = {
            "index": index,
            "env_id": env_id,
            "success": False,
            "reward": 0.0,
            "steps": None,
            "goal": None,
            "actions": [],
            "skill_induced": None,
            "output_dir": str(task_dir),
            "error": None,
        }

        try:
            reward = eval_loop.run_example(
                env_id,
                None,
                agent_config,
                benchmark_config,
                debug_dirs=[str(task_dir)],
                timeout=180,
            )
            item["reward"] = float(reward or 0.0)

            trajectory = safe_load_trajectory(task_dir)
            if trajectory is not None:
                item["goal"] = getattr(trajectory, "goal", None)
                item["steps"] = len(getattr(trajectory, "actions", []) or [])
                item["actions"] = list(getattr(trajectory, "actions", []) or [])
                item["success"] = bool(getattr(trajectory, "success", False)) or item["reward"] > 0

                if item["success"]:
                    skill = inducer.induce_skills_from_agent_state(
                        actions=item["actions"],
                        task=item["goal"] or env_id,
                        success=True,
                    )
                    if skill is not None:
                        item["skill_induced"] = getattr(skill, "name", None)
                        inducer.save_state()
                        print(f"  skill induced: {item['skill_induced']}")

            print(f"  reward: {item['reward']}")
            print(f"  success: {item['success']}")
            print(f"  steps: {item['steps']}")
            print(f"  actions: {item['actions'][:5]}")

        except Exception as exc:
            item["error"] = repr(exc)
            print(f"  ERROR: {exc}")
            traceback.print_exc()

        items.append(item)
        items.sort(key=lambda x: x["index"])
        save_summary(env_ids, items)

    save_summary(env_ids, items)
    print("=" * 80)
    print(f"summary: {SUMMARY_PATH}")


if __name__ == "__main__":
    main()
