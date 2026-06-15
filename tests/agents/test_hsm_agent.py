import types

from polyskill.agents.agent import hsm_agent


def test_hsm_get_action_stubbed(monkeypatch):
    # stub FoundationModel.generate everywhere it's used
    from polyskill.model import fm

    monkeypatch.setattr(
        fm.FoundationModel,
        "generate",
        lambda self, **kw: "<action>click('5')</action>",
    )
    agent = hsm_agent.HsmV3ASIAgent(
        model_configs={"main": {"provider": "openai", "name": "gpt-4.1"}},
        actions="custom",
        action_file_path=None,
    )
    agent.reset(goal="click the button", html=None, screenshot=None)
    obs = {
        "goal": "click the button",
        "axtree_txt": "button 'OK' [5]",
        "screenshot": None,
        "last_action_error": "",
    }
    action, info = agent.get_action(obs)
    assert isinstance(action, str) and isinstance(info, dict)
    assert hasattr(agent, "action_set") and hasattr(agent.action_set, "to_python_code")


def test_hsm_executor_degrades_to_noop(monkeypatch):
    from polyskill.model import fm

    # Model returns garbage with no <action> tag -> extract returns it; but if
    # the model raises, the executor must degrade to noop().
    def _boom(self, **kw):
        raise RuntimeError("model down")

    monkeypatch.setattr(fm.FoundationModel, "generate", _boom)
    agent = hsm_agent.HsmV3ASIAgent(
        model_configs={"main": {"provider": "openai", "name": "gpt-4.1"}},
        action_file_path=None,
    )
    obs = {"goal": "do something", "axtree_txt": "x", "last_action_error": ""}
    action, info = agent.get_action(obs)
    assert action == "noop()"
    assert isinstance(info, dict)


def test_planner_runs_without_explicit_reset(monkeypatch):
    """Bug C regression: the planner must NOT silently no-op.

    With NO call to ``reset()`` first, ``get_action`` must lazily self-init the
    agent and the planner must actually produce a subtask (non-None) rather than
    being swallowed by a try/except. The stubbed model returns both a backtick-
    delimited plan (consumed by the planner's ``_parse_output``) and an
    ``<action>`` payload (consumed by the executor).
    """
    from polyskill.model import fm

    response = (
        "Here is my plan, step by step.\n"
        "```open the search box and type the query```\n"
        "<action>click('5')</action>"
    )
    monkeypatch.setattr(fm.FoundationModel, "generate", lambda self, **kw: response)

    agent = hsm_agent.HsmV3ASIAgent(
        model_configs={"main": {"provider": "openai", "name": "gpt-4.1"}},
        action_file_path=None,
    )
    # Deliberately do NOT call agent.reset(...).
    assert agent._did_reset is False

    obs = {
        "goal": "search for a switch game and open it",
        "axtree_txt": "textbox 'Search' [3]\nbutton 'OK' [5]",
        "screenshot": None,
        "last_action_error": "",
    }
    action, info = agent.get_action(obs)  # must not raise

    assert agent._did_reset is True
    # The planner ran and produced a concrete subtask (the regression we lock in).
    assert info.get("subtask") is not None
    assert "search box" in info["subtask"]
    assert isinstance(action, str) and action


def test_semantic_location_actions_are_available():
    agent = hsm_agent.HsmV3ASIAgent(
        model_configs={"main": {"provider": "openai", "name": "gpt-4.1"}},
        action_file_path=None,
    )

    doc = agent.action_set.describe(with_long_description=True, with_examples=True)
    assert "locate_element(" in doc
    assert "locate_elements(" in doc
    assert "fill_located(" in doc
    assert "click_located(" in doc
    assert "select_option_located(" in doc


def test_semantic_location_helpers_are_in_executable_action_code():
    agent = hsm_agent.HsmV3ASIAgent(
        model_configs={"main": {"provider": "openai", "name": "gpt-4.1"}},
        action_file_path=None,
    )

    code = agent.action_set.to_python_code("click_located(role='button', name_contains='Submit')")

    assert "_BROWSERGYM_BID_ATTR =" in code
    assert "def _normalize_role(" in code
    assert "def _semantic_bid_candidates_from_dom(" in code
    assert "def locate_element(" in code
    assert "def click_located(" in code


def test_executor_prompt_uses_guarded_skill_selection_rule(monkeypatch):
    from polyskill.model import fm

    prompts = []

    def _capture(self, **kw):
        prompts.append(kw.get("prompt", ""))
        return "<action>noop()</action>"

    monkeypatch.setattr(fm.FoundationModel, "generate", _capture)
    agent = hsm_agent.HsmV3ASIAgent(
        model_configs={"main": {"provider": "openai", "name": "gpt-4.1"}},
        action_file_path=None,
    )

    obs = {
        "goal": "enter text and submit",
        "axtree_txt": "textbox 'Name' [3]\nbutton 'Submit' [4]",
        "last_action_error": "",
    }
    agent.executor.act(subtask="enter text", obs=obs, goal=obs["goal"])

    executor_prompt = prompts[-1]
    assert "Learned skill actions are reusable shortcuts, not mandatory choices." in executor_prompt
    assert "matches the current subtask" in executor_prompt
    assert "signature arguments can be" in executor_prompt
    assert "current page contains the" in executor_prompt
    assert "Otherwise use primitive BrowserGym actions" in executor_prompt
