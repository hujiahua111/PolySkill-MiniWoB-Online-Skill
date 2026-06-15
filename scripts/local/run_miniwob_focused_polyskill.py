import argparse
import ast
import json
import os
from pathlib import Path

import browsergym.miniwob  # noqa: F401
from polyskill.evaluation.eval_config import AgentConfig, BenchmarkConfig, ModelConfig
from polyskill.evaluation.eval_loop import run_example
from polyskill.core.online_hook import get_current_skills, get_skill_inducer
from polyskill.core.polymorphic_action_exporter import export_actions


def load_env_ids(path: Path) -> list[str]:
    return [
        line.strip()
        for line in path.read_text().splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def build_agent_config(
    model: str,
    provider: str,
    base_url: str | None,
    action_file: str | None,
    *,
    enable_skill_induction: bool,
    skill_storage_path: str,
) -> AgentConfig:
    model_cfg = ModelConfig(
        provider=provider,
        name=model,
        temperature=0.0,
        max_tokens=512,
    )

    cfg = AgentConfig(
        name="hsm_v3",
        model=model_cfg,
        action_file_path=action_file,
        enable_skill_induction=enable_skill_induction,
        skill_storage_path=skill_storage_path,
    )

    return cfg


def find_summary(task_dir: Path) -> dict:
    summary_path = task_dir / "summary_info.json"
    if not summary_path.exists():
        return {}
    return json.loads(summary_path.read_text())


def find_trajectory(task_dir: Path) -> str | None:
    candidates = sorted(task_dir.glob("step_*.pkl.gz"))
    if candidates:
        return str(task_dir)
    return None


def refresh_action_file(skills_dir: Path, explicit_action_file: str | None) -> str | None:
    """Return the action file that should be loaded for the next task."""
    if explicit_action_file:
        return explicit_action_file
    candidate = skills_dir / "induced_polymorphic_actions.py"
    if candidate.exists():
        return str(candidate)
    return None


def exported_action_names(action_file: str | None) -> set[str]:
    """Return custom action names defined by an action file."""
    if not action_file or not Path(action_file).exists():
        return set()
    try:
        from polyskill.agents.agent.asi_utils.utils import load_actions_from_file

        return {fn.__name__ for fn in load_actions_from_file(action_file)}
    except Exception:
        return set()


def action_call_names(task_dir: Path) -> list[str]:
    """Extract top-level action call names from a saved trajectory."""
    try:
        from polyskill.trajectory import load_trajectory
    except Exception:
        return []

    names = []
    try:
        trajectory = load_trajectory(str(task_dir))
    except Exception:
        return names

    for action in getattr(trajectory, "actions", []) or []:
        try:
            tree = ast.parse(action)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                names.append(node.func.id)
    return names


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-list", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--skills", required=True)
    parser.add_argument("--mode", choices=["online", "eval"], default=None)
    parser.add_argument("--round", choices=["round1", "round2"], default=None)
    parser.add_argument("--provider", default="openai-compatible")
    parser.add_argument("--model", default="deepseek-chat")
    parser.add_argument("--base-url", default=os.environ.get("POLYSKILL_OSS_API_BASE"))
    parser.add_argument("--max-steps", type=int, default=50)
    parser.add_argument("--action-file", default=None)
    args = parser.parse_args()

    if args.base_url:
        os.environ["POLYSKILL_OSS_API_BASE"] = args.base_url

    if args.mode is None:
        if args.round == "round2":
            args.mode = "eval"
        else:
            args.mode = "online"
    if args.round is None:
        args.round = "round1" if args.mode == "online" else "round2"

    env_ids = load_env_ids(Path(args.env_list))
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    skills_dir = Path(args.skills)
    skills_dir.mkdir(parents=True, exist_ok=True)

    explicit_action_file = args.action_file
    args.action_file = refresh_action_file(skills_dir, explicit_action_file)

    skill_config = {
        "enabled": args.mode == "online",
        "judge_method": "reward",
        "judge_model": {
            "provider": args.provider,
            "name": args.model,
            "temperature": 0.0,
            "max_tokens": 2048,
        },
        "use_polymorphism": True,
        "storage_path": str(skills_dir),
        "score_threshold": 3,
        "use_reward_signal": True,
        "domain": "miniwob",
        "site": "miniwob",
    }

    agent_config = build_agent_config(
        args.model,
        args.provider,
        args.base_url,
        args.action_file,
        enable_skill_induction=args.mode == "online",
        skill_storage_path=str(skills_dir),
    )
    agent_config.skill_induction_config = skill_config

    benchmark_config = BenchmarkConfig(
        dataset="miniwob",
        max_steps=args.max_steps,
        headless=True,
        reset_env=False,
    )

    items = []
    success_count = 0
    induced_count = 0

    print(f"mode: {args.mode}")
    print(f"round_compat: {args.round}")
    print(f"provider: {args.provider}")
    print(f"model: {args.model}")
    print(f"envs: {len(env_ids)}")
    print(f"out: {out_dir}")
    print(f"skills: {skills_dir}")
    print(f"action_file: {args.action_file}")
    print(f"skills_before: {len(get_current_skills(str(skills_dir)))}")

    for index, env_id in enumerate(env_ids):
        task_dir = out_dir / f"{index:03d}_{env_id.replace('/', '_').replace('.', '_')}"
        task_dir.mkdir(parents=True, exist_ok=True)

        args.action_file = refresh_action_file(skills_dir, explicit_action_file)
        agent_config.action_file_path = args.action_file
        action_file_before = args.action_file

        current_skills = get_current_skills(str(skills_dir))
        agent_config.skill_induction_config["current_skills"] = current_skills

        print("=" * 80)
        print(f"[{index+1}/{len(env_ids)}] {env_id}")
        print(f"skills_available_before: {len(current_skills)}")
        print(f"action_file_before: {action_file_before}")

        reward = 0.0
        error = None

        try:
            reward = run_example(
                env_id,
                None,
                agent_config,
                benchmark_config,
                [str(task_dir)],
            )
        except Exception as exc:
            error = repr(exc)
            print("error:", error)

        summary = find_summary(task_dir)
        goal = summary.get("goal", env_id)
        success = bool(reward and reward > 0)
        if success:
            success_count += 1

        skill_name = None
        trajectory_path = find_trajectory(task_dir)
        action_names_before = exported_action_names(action_file_before)
        used_skill_actions = sorted(set(action_call_names(task_dir)) & action_names_before)

        if args.mode == "online" and trajectory_path and success:
            # MiniWoB has a reliable environment reward, so for this focused
            # experiment we skip screenshot-based WebJudge and induce directly
            # from successful trajectories.
            try:
                from polyskill.core.online_hook import (
                    load_trajectory_data,
                    _induce_polymorphic_skill,
                    _persist_polymorphic_skill,
                )

                trajectory_data = load_trajectory_data(trajectory_path)
                inducer = get_skill_inducer(
                    storage_path=str(skills_dir),
                    min_actions=skill_config.get("min_actions", 2),
                    max_actions=skill_config.get("max_actions", 8),
                    use_polymorphism=True,
                    judge_model=skill_config["judge_model"],
                )
                skill = _induce_polymorphic_skill(inducer, trajectory_data, goal, skill_config)
                if skill is not None:
                    _persist_polymorphic_skill(str(skills_dir), skill, goal)
                    exported_path = export_actions(skills_dir)
                    args.action_file = str(exported_path)
                    agent_config.action_file_path = args.action_file
                    skill_name = getattr(skill, "name", None)
                    induced_count += 1
                    print(f"skill_exported_to: {exported_path}")
            except Exception as exc:
                print("skill induction error:", repr(exc))

        item = {
            "index": index,
            "env_id": env_id,
            "goal": goal,
            "reward": float(reward or 0.0),
            "success": success,
            "skills_available_before": len(current_skills),
            "action_file_before": action_file_before,
            "action_file_after": args.action_file,
            "used_skill_actions": used_skill_actions,
            "skill_induced": skill_name,
            "task_dir": str(task_dir),
            "error": error,
        }
        items.append(item)

        summary_out = {
            "mode": args.mode,
            "round": args.round,
            "total": len(env_ids),
            "completed": len(items),
            "success": success_count,
            "failed": len(items) - success_count,
            "success_rate_so_far": success_count / len(items),
            "skills_induced": induced_count,
            "skills_now": len(get_current_skills(str(skills_dir))),
            "items": items,
        }
        (out_dir / "summary.json").write_text(json.dumps(summary_out, ensure_ascii=False, indent=2))

        print("success:", success)
        print("reward:", reward)
        print("skill_induced:", skill_name)
        print("skills_now:", summary_out["skills_now"])

    print("=" * 80)
    print("DONE")
    print(json.dumps(summary_out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
