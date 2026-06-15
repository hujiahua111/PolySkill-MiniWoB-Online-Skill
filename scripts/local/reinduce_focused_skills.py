import argparse
import json
from pathlib import Path

from polyskill.core.online_hook import (
    get_current_skills,
    get_skill_inducer,
    load_trajectory_data,
    _induce_polymorphic_skill,
    _persist_polymorphic_skill,
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--summary", required=True)
    parser.add_argument("--skills", required=True)
    parser.add_argument("--model", default="openai/deepseek-chat")
    args = parser.parse_args()

    summary_path = Path(args.summary)
    skills_dir = Path(args.skills)
    skills_dir.mkdir(parents=True, exist_ok=True)

    summary = json.loads(summary_path.read_text())

    skill_config = {
        "enabled": True,
        "judge_method": "reward_direct",
        "judge_model": {
            "provider": "litellm",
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

    inducer = get_skill_inducer(
        storage_path=str(skills_dir),
        min_actions=2,
        max_actions=8,
        use_polymorphism=True,
        judge_model=skill_config["judge_model"],
    )

    saved = 0

    for item in summary["items"]:
        if not item["success"]:
            continue

        task_dir = Path(item["task_dir"])
        if not list(task_dir.glob("step_*.pkl.gz")):
            print("skip no trajectory:", item["env_id"])
            continue

        print("=" * 80)
        print("re-inducing:", item["env_id"])
        print("goal:", item["goal"])

        trajectory_data = load_trajectory_data(str(task_dir))
        skill = _induce_polymorphic_skill(
            inducer,
            trajectory_data,
            item["goal"],
            skill_config,
        )

        if skill is not None:
            _persist_polymorphic_skill(str(skills_dir), skill, item["goal"])
            print("saved:", skill.name)
            saved += 1
        else:
            print("no skill")

    print("=" * 80)
    print("saved skills:", saved)
    print("current persisted skills:", len(get_current_skills(str(skills_dir))))


if __name__ == "__main__":
    main()
