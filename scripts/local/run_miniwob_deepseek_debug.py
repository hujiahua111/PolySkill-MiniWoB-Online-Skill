"""
Run one real MiniWoB episode through PolySkill-dev with a DeepSeek
OpenAI-compatible API.

What this script does:
1. Registers BrowserGym MiniWoB environments.
2. Runs PolySkill eval_loop.run_example on one MiniWoB task.
3. Uses provider="openai-compatible" and model name "deepseek-chat".
4. Saves trajectory files into a stable results directory.
5. Relies on POLYSKILL_DEBUG_LOG_DIR to save prompts, raw model responses,
   parsed actions, and executor fallback reasons.
"""

from pathlib import Path

from polyskill.evaluation import eval_loop
from polyskill.evaluation.eval_config import AgentConfig, BenchmarkConfig
from polyskill.trajectory import load_trajectory

import browsergym.miniwob  # Registers MiniWoB tasks with Gymnasium.


def main():
    out_dir = Path.home() / "PolySkill-WebArena-Shopping/results/miniwob_deepseek_debug"
    out_dir.mkdir(parents=True, exist_ok=True)

    env_id = "browsergym/miniwob.ascending-numbers"

    agent_config = AgentConfig(
        name="hsm_v3",
        model={
            "provider": "openai-compatible",
            "name": "deepseek-chat",
            "temperature": 0.0,
            "max_tokens": 256,
        },
    )

    benchmark_config = BenchmarkConfig(
        dataset="miniwob",
        max_steps=10,
        headless=True,
    )

    reward = eval_loop.run_example(
        env_id,
        None,
        agent_config,
        benchmark_config,
        debug_dirs=[str(out_dir)],
        timeout=180,
    )

    traj = load_trajectory(str(out_dir))

    print("env_id:", env_id)
    print("output_dir:", out_dir)
    print("reward:", reward)
    print("goal:", traj.goal)
    print("success:", traj.success)
    print("steps:", len(traj.steps))
    print("actions:")
    for i, action in enumerate(traj.actions):
        print(f"{i}. {action}")


if __name__ == "__main__":
    main()
