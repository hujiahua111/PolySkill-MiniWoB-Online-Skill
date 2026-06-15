"""
Run a small MiniWoB benchmark subset with PolySkill's own framework.

This script intentionally does not implement a custom agent. It uses:
- polyskill.evaluation.eval_loop.run_example
- polyskill.agents HSM agent selected by name="hsm_v3_with_polyskill"
- polyskill.trajectory.load_trajectory
- polyskill.core.simple_inducer.SimpleSkillInducer

Experiment flow:
1. Run a list of real BrowserGym MiniWoB tasks.
2. Save each task trajectory into results/miniwob_polyskill_benchmark.
3. If a task succeeds, induce a skill from the successful action trajectory.
4. Save a benchmark summary and a skill library.
"""

import json
from pathlib import Path

import browsergym.miniwob  # Registers MiniWoB envs.

from polyskill.evaluation import eval_loop
from polyskill.evaluation.eval_config import AgentConfig, BenchmarkConfig
from polyskill.trajectory import load_trajectory
from polyskill.core.simple_inducer import SimpleSkillInducer


TASKS = [
    "browsergym/miniwob.click-button",
    "browsergym/miniwob.click-test",
    "browsergym/miniwob.click-link",
    "browsergym/miniwob.click-checkboxes",
    "browsergym/miniwob.click-dialog",
    "browsergym/miniwob.click-tab",
    "browsergym/miniwob.focus-text",
    "browsergym/miniwob.enter-text",
    "browsergym/miniwob.choose-list",
    "browsergym/miniwob.ascending-numbers",
]


def make_agent_config(skill_storage_path: Path) -> AgentConfig:
    return AgentConfig(
        name="hsm_v3_with_polyskill",
        model={
            "provider": "openai-compatible",
            "name": "deepseek-chat",
            "temperature": 0.0,
            "max_tokens": 256,
        },
        enable_skill_induction=True,
        skill_storage_path=str(skill_storage_path),
        auto_export_skills=True,
    )


def main():
    root = Path.home() / "PolySkill-WebArena-Shopping"
    out_root = root / "results/miniwob_polyskill_benchmark"
    skill_root = root / "results/miniwob_polyskill_skills"
    out_root.mkdir(parents=True, exist_ok=True)
    skill_root.mkdir(parents=True, exist_ok=True)

    inducer = SimpleSkillInducer(storage_path=str(skill_root))

    items = []
    success_count = 0
    skills_learned = 0

    for idx, env_id in enumerate(TASKS):
        task_dir = out_root / f"{idx:02d}_{env_id.split('/')[-1].replace('.', '_')}"
        task_dir.mkdir(parents=True, exist_ok=True)

        print("=" * 80)
        print(f"[{idx+1}/{len(TASKS)}] {env_id}")
        print("output:", task_dir)

        agent_config = make_agent_config(skill_root)
        benchmark_config = BenchmarkConfig(dataset="miniwob", max_steps=10, headless=True)

        reward = eval_loop.run_example(
            env_id,
            None,
            agent_config,
            benchmark_config,
            debug_dirs=[str(task_dir)],
            timeout=180,
        )

        traj = load_trajectory(str(task_dir))
        success = bool(traj.success) or reward > 0
        if success:
            success_count += 1

        skill_name = None
        if success:
            skill = inducer.induce_skills_from_agent_state(
                actions=traj.actions,
                task=traj.goal,
                success=True,
            )
            inducer.save_state()
            if skill is not None:
                skills_learned += 1
                skill_name = skill.name

        item = {
            "index": idx,
            "env_id": env_id,
            "goal": traj.goal,
            "reward": reward,
            "success": success,
            "steps": len(traj.steps),
            "actions": traj.actions,
            "skill_induced": skill_name,
            "output_dir": str(task_dir),
        }
        items.append(item)

        print("goal:", traj.goal)
        print("reward:", reward)
        print("success:", success)
        print("steps:", len(traj.steps))
        print("skill_induced:", skill_name)
        print("actions:")
        for i, action in enumerate(traj.actions):
            print(f"  {i}. {action}")

    summary = {
        "benchmark": "MiniWoB subset",
        "total": len(items),
        "success": success_count,
        "failed": len(items) - success_count,
        "success_rate": success_count / len(items) if items else 0.0,
        "skills_learned": skills_learned,
        "skill_storage_path": str(skill_root),
        "items": items,
    }

    summary_path = out_root / "summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 80)
    print("summary:", summary_path)
    print("success_rate:", summary["success_rate"])
    print("skills_learned:", skills_learned)


if __name__ == "__main__":
    main()
