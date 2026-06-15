"""Run a single BrowserGym example and write a clean, self-contained trajectory.

The rollout uses only public BrowserGym: a gymnasium env created from a
``browsergym/...`` id, driven by an agent built via :func:`polyskill.agents.make_agent`.
Each step is pickled to ``step_{i}.pkl.gz`` and a final ``summary_info.json`` is always
written, so the downstream judge always has a trajectory to read -- even on failure.
"""
from __future__ import annotations

import gzip
import ast
import json
import logging
import os
import pickle
import re
import time
from typing import Any, Dict, List, Optional

import gymnasium as gym  # module global so tests can monkeypatch eval_loop.gym.make

from .eval_config import AgentConfig, BenchmarkConfig

# Lazy/optional: agents live in Phase 6. Bound as a module global so this module
# imports today and tests can monkeypatch ``eval_loop.make_agent``.
try:
    from polyskill.agents import make_agent  # type: ignore
except ImportError:  # pragma: no cover - exercised once agents land
    make_agent = None  # type: ignore

logger = logging.getLogger(__name__)


def _extract_goal(obs: dict) -> str:
    """Extract a plain-text goal from an observation dict.

    Prefers the legacy ``goal`` string; otherwise flattens the openai-style
    ``goal_object`` (a list/tuple of message dicts) into text.
    """
    goal = obs.get("goal")
    if goal:
        return goal if isinstance(goal, str) else str(goal)
    parts: List[str] = []
    for msg in obs.get("goal_object") or []:
        if isinstance(msg, dict):
            text = msg.get("text")
            if text:
                parts.append(str(text))
        elif msg:
            parts.append(str(msg))
    return "\n".join(parts)


def _extract_axtree(obs: dict) -> str:
    """Extract the accessibility tree text used by the agent, if available."""
    txt = obs.get("axtree_txt")
    if txt:
        return str(txt)
    axtree_object = obs.get("axtree_object")
    if axtree_object is not None:
        try:
            from browsergym.utils.obs import flatten_axtree_to_str

            return flatten_axtree_to_str(axtree_object)
        except Exception:  # noqa: BLE001 - trajectory logging is best-effort
            return str(axtree_object)
    return ""


_AXTREE_BID_FIRST_RE = re.compile(
    r"^\s*\[(?P<bid>[^\]]+)\]\s+(?P<role>[A-Za-z][\w-]*)(?:\s+'(?P<name>[^']*)')?(?P<rest>.*)$"
)
_AXTREE_BID_LAST_RE = re.compile(
    r"^\s*(?P<role>[A-Za-z][\w-]*)(?:\s+'(?P<name>[^']*)')?.*?\[(?P<bid>[^\]]+)\]\s*$"
)
_AXTREE_STATIC_TEXT_RE = re.compile(r"^\s*StaticText\s+'(?P<text>[^']+)'.*$")


def _parse_bid_semantics(axtree: str) -> Dict[str, Dict[str, str]]:
    """Parse BrowserGym accessibility-tree lines into ``bid -> semantics``."""
    bid_map: Dict[str, Dict[str, str]] = {}
    recent_text_by_depth: Dict[int, str] = {}
    recent_leaf_text = ""
    for line in (axtree or "").splitlines():
        depth = len(line) - len(line.lstrip("\t "))
        static_match = _AXTREE_STATIC_TEXT_RE.match(line)
        if static_match:
            recent_leaf_text = static_match.group("text").strip()
            recent_text_by_depth[depth] = recent_leaf_text
            continue

        match = _AXTREE_BID_FIRST_RE.match(line) or _AXTREE_BID_LAST_RE.match(line)
        if not match:
            continue
        bid = match.group("bid").strip()
        role = (match.group("role") or "").strip()
        name = (match.group("name") or "").strip()
        context = ""
        for parent_depth in range(depth - 1, -1, -1):
            if recent_text_by_depth.get(parent_depth):
                context = recent_text_by_depth[parent_depth]
                break
        if not context and recent_leaf_text:
            context = recent_leaf_text
        raw = line.strip()
        bid_map[bid] = {
            "role": role,
            "name": name,
            "text": name or context,
            "context": context,
            "raw": raw,
        }
    return bid_map


def _extract_action_bids(action: str) -> List[str]:
    """Return string BID arguments used by common BrowserGym action calls."""
    bid_actions = {"click", "fill", "hover", "select_option", "focus", "dblclick", "clear"}
    bids: List[str] = []
    try:
        tree = ast.parse(action)
    except SyntaxError:
        return bids
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        if node.func.id not in bid_actions or not node.args:
            continue
        first = node.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            bids.append(first.value)
    return bids


def _build_action_bid_semantics(action: str, bid_map: Dict[str, Dict[str, str]]) -> Dict[str, Dict[str, str]]:
    """Attach semantics only for BIDs actually used by this step's action."""
    return {bid: bid_map[bid] for bid in _extract_action_bids(action) if bid in bid_map}


def run_example(
    env_id: str,
    task_kwargs: Optional[dict],
    agent_config: AgentConfig,
    benchmark_config: BenchmarkConfig,
    debug_dirs: Optional[List[str]] = None,
    timeout: int = 600,
    seed: Optional[int] = None,
) -> float:
    """Roll out one episode of ``env_id`` and return the cumulative reward.

    Always writes ``summary_info.json`` (and one ``step_*.pkl.gz`` per step) into the
    output directory. On any error the episode ends gracefully with ``cum_reward=0.0``
    and the error recorded in the summary, so the caller always gets a trajectory.
    """
    out_dir = (debug_dirs or ["./results"])[0]
    os.makedirs(out_dir, exist_ok=True)

    cum_reward = 0.0
    n_steps = 0
    goal = ""
    error: Optional[str] = None
    env = None

    try:
        if make_agent is None:
            raise ImportError(
                "polyskill.agents.make_agent is unavailable; agents are added in a later phase."
            )
        agent = make_agent(agent_config)

        make_kwargs = {
            "action_mapping": agent.action_set.to_python_code,
            "max_episode_steps": benchmark_config.max_steps,
            "headless": benchmark_config.headless,
            "disable_env_checker": True,
        }
        if task_kwargs:
            make_kwargs["task_kwargs"] = task_kwargs
        env = gym.make(env_id, **make_kwargs)

        obs, info = env.reset(seed=seed)

        # Reset the agent so the hierarchical planner has its state (goal +
        # screenshot/axtree) before the first get_action(). Without this the
        # planner reads unset attributes, raises, and silently no-ops, so the
        # executor only ever sees the full goal. A reset failure must not abort
        # the episode, but it is expected to succeed.
        initial_goal = _extract_goal(obs)
        if hasattr(agent, "reset"):
            try:
                agent.reset(goal=initial_goal, screenshot=obs.get("screenshot"))
            except Exception:  # noqa: BLE001 - a reset failure should not end the run
                logger.exception("agent.reset failed for %s; continuing.", env_id)

        start = time.time()
        for i in range(benchmark_config.max_steps):
            if time.time() - start > timeout:
                logger.warning("Wall-clock timeout (%ss) reached on %s.", timeout, env_id)
                break

            goal = _extract_goal(obs)
            screenshot = obs.get("screenshot")
            err = obs.get("last_action_error", "")
            axtree = _extract_axtree(obs)
            bid_semantics = _parse_bid_semantics(axtree)

            action, agent_info = agent.get_action(obs)
            action_bid_semantics = _build_action_bid_semantics(action, bid_semantics)

            step = {
                "step": i,
                "action": action,
                "reward": 0.0,
                "obs": {
                    "goal": goal,
                    "screenshot": screenshot,
                    "last_action_error": err,
                    "axtree_txt": axtree,
                    "bid_semantics": bid_semantics,
                    "action_bid_semantics": action_bid_semantics,
                },
            }
            with gzip.open(os.path.join(out_dir, f"step_{i}.pkl.gz"), "wb") as f:
                pickle.dump(step, f)
            n_steps = i + 1

            obs, reward, terminated, truncated, info = env.step(action)
            cum_reward += float(reward or 0)
            if terminated or truncated:
                break

    except Exception as e:  # noqa: BLE001 - always produce a trajectory for the judge
        error = repr(e)
        cum_reward = 0.0
        logger.exception("run_example failed for %s", env_id)

    finally:
        summary = {"cum_reward": cum_reward, "n_steps": n_steps, "goal": goal}
        if error is not None:
            summary["error"] = error
        try:
            with open(os.path.join(out_dir, "summary_info.json"), "w") as f:
                json.dump(summary, f)
        except Exception:  # pragma: no cover - defensive
            logger.exception("Failed to write summary_info.json for %s", env_id)
        if env is not None:
            try:
                env.close()
            except Exception:  # pragma: no cover - defensive
                logger.warning("Failed to close env for %s", env_id)

    return cum_reward
