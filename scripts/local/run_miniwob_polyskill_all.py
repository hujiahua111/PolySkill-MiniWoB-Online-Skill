"""
Run all registered MiniWoB tasks with PolySkill's own skill-induction agent.

这段脚本做什么：
1. 使用 browsergym.miniwob 注册全部 MiniWoB benchmark；
2. 使用 PolySkill dev 分支里的 hsm_v3_with_polyskill agent；
3. 复用已有 skill_storage_path，不删除之前学到的 skill；
4. 每个任务执行后保存 trajectory；
5. 如果任务成功，用 PolySkill SimpleSkillInducer 从轨迹中总结 skill；
6. 最后保存 full summary，方便后面写报告和失败案例分析。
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

# 这里故意不删除 SKILL_DIR，因为这次实验要验证：
# 前面已经学到的 skill 是否能在后续任务中被继续读取和复用。
OUT_DIR.mkdir(parents=True, exist_ok=True)
SKILL_DIR.mkdir(parents=True, exist_ok=True)


def make_agent_config() -> AgentConfig:
    """
    创建 PolySkill 自己的 skill-induction agent 配置。

    hsm_v3_with_polyskill 是 dev 分支里接入 skill induction 的 agent。
    model 走 openai-compatible provider，实际 base_url/key 从环境变量读取：
    POLYSKILL_OSS_API_BASE
    POLYSKILL_OSS_API_KEY
    """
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
    """
    从 gym registry 里读取全部 MiniWoB 任务。
    这样不用手写 125 个任务名。
    """
    env_ids = sorted(
        env_id
        for env_id in gym.envs.registry.keys()
        if env_id.startswith("browsergym/miniwob.")
    )
    return env_ids


def safe_load_trajectory(task_dir: Path):
    """
    尝试读取 PolySkill 保存的 trajectory。
    如果某个任务中途失败或文件格式异常，不让整个全量实验崩掉。
    """
    try:
        return load_trajectory(str(task_dir))
    except Exception as exc:
        print(f"  Could not load trajectory: {exc}")
        return None


def main() -> None:
    if not os.environ.get("MINIWOB_URL"):
        raise RuntimeError("MINIWOB_URL is not set. Example: export MINIWOB_URL=http://localhost:8080/miniwob/")

    if not os.environ.get("POLYSKILL_OSS_API_KEY"):
        raise RuntimeError("POLYSKILL_OSS_API_KEY is not set. Please export your DeepSeek key.")

    env_ids = collect_miniwob_envs()
    print(f"registered MiniWoB tasks: {len(env_ids)}")
    print(f"output dir: {OUT_DIR}")
    print(f"skill dir: {SKILL_DIR}")

    agent_config = make_agent_config()
    benchmark_config = BenchmarkConfig(
        dataset="miniwob",
        max_steps=10,
        headless=True,
    )

    inducer = SimpleSkillInducer(storage_path=str(SKILL_DIR))
    items = []

    for index, env_id in enumerate(env_ids):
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

        # 每跑完一个任务就保存一次 summary，避免中途断电/卡死后结果丢失。
        success_count = sum(1 for x in items if x["success"])
        current_summary = {
            "benchmark": "MiniWoB all registered tasks",
            "total_registered": len(env_ids),
            "completed": len(items),
            "success": success_count,
            "failed": len(items) - success_count,
            "success_rate_so_far": success_count / len(items) if items else 0.0,
            "skill_storage_path": str(SKILL_DIR),
            "items": items,
        }
        (OUT_DIR / "summary.json").write_text(
            json.dumps(current_summary, ensure_ascii=False, indent=2)
        )

    final_success = sum(1 for x in items if x["success"])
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
        "total": len(items),
        "success": final_success,
        "failed": len(items) - final_success,
        "success_rate": final_success / len(items) if items else 0.0,
        "skills_learned": skills_learned,
        "skill_storage_path": str(SKILL_DIR),
        "items": items,
    }

    summary_path = OUT_DIR / "summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2))

    print("=" * 80)
    print(f"summary: {summary_path}")
    print(f"success_rate: {summary['success_rate']}")
    print(f"skills_learned: {skills_learned}")


if __name__ == "__main__":
    main()
