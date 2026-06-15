# PolySkill Polymorphic 链路补丁复盘

这份笔记只记录一件事：在已有 MiniWoB/BrowserGym/litellm 环境已经配好的基础上，我们为了让 PolySkill 的 polymorphic skill 链路真正跑通，逐步补了哪些环节。

它和 `miniwob_polyskill_environment_config.md` 的关系是：

- `miniwob_polyskill_environment_config.md` 主要记录环境怎么配。
- 本文件主要记录代码链路怎么从“能跑 benchmark”变成“能生成 skill、保存 skill、再把 skill 注入后续 agent”。

## 1. 我们要打通的目标链路

目标不是只跑 MiniWoB，也不是只让 agent 完成任务，而是要打通下面这条在线技能归纳链路：

```text
成功轨迹
  ↓
polymorphic prompt
  ↓
LLM 输出 skill
  ↓
parser 接收
  ↓
validator 放行
  ↓
skill 持久化保存
  ↓
导出为 BrowserGym custom action
  ↓
后续任务 action/context 注入
  ↓
agent 在 executor prompt 中可以看到并调用 skill
```

原始 dev 代码已经有这条链路的雏形，但几个关键位置没有完全闭合，所以我们才需要补丁。

## 2. 原仓库 dev 代码中已经有的部分

作者 dev 分支已经提供了以下模块：

```text
polyskill/core/inducers/polymorphic_inducer.py
polyskill/prompts/induction/polymorphic.py
polyskill/core/online_hook.py
polyskill/experiments/run_eval_with_skill_induction.py
polyskill/evaluation/eval_loop.py
polyskill/agents/agent/hsm_agent.py
polyskill/agents/agent/asi_utils/custom_action.py
polyskill/agents/agent/asi_utils/utils.py
```

这些模块分别负责：

- `polymorphic_inducer.py`：调用 LLM，把成功轨迹归纳成 abstract class + concrete class。
- `polymorphic.py`：构造 polymorphic induction prompt。
- `online_hook.py`：任务结束后，根据 reward/judge 判断是否诱导 skill。
- `run_eval_with_skill_induction.py`：逐个 benchmark task 调度 agent，并在任务之间注入已有 skill。
- `eval_loop.py`：实际运行 BrowserGym 环境，保存每一步 trajectory。
- `hsm_agent.py`：HSM agent 的 planner/executor，executor prompt 中包含可调用 action。
- `custom_action.py` / `utils.py`：加载 BrowserGym custom action 文件。

## 3. 第一个问题：polymorphic skill 生成后没有稳定持久化

我们最早跑通成功任务后，控制台显示：

```text
Skills learned: 2
```

但去 storage 目录看时，有时没有能被下一轮读取的 polymorphic skill 文件，或者 summary 显示：

```text
No skills learned yet.
```

原因是：

- `PolymorphicInducer.induce(...)` 会返回一个 `Skill` 对象。
- 但返回对象本身不等于已经写入磁盘。
- 后续任务需要从 storage path 读取已有 skill。
- 如果没有持久化，下一轮 agent 就看不到这些 skill。

因此我们在 `online_hook.py` 增加了类似逻辑：

```python
_persist_polymorphic_skill(storage_path, skill, task)
```

作用：

1. 创建 skill storage 目录。
2. 写入 `polymorphic_skills.json`。
3. 把 concrete class 代码写到 `polymorphic_sources/<skill_name>.py`。
4. 保存 metadata，包括：
   - domain
   - site
   - abstract_class
   - concrete_class
   - abstract_source
   - method_name

这一步打通了：

```text
LLM 输出 skill
  ↓
parser 接收
  ↓
validator 放行
  ↓
skill 持久化保存
```

## 4. 第二个问题：get_current_skills / get_skills_summary 只适配 simple skill

原链路里，runner 会在每个任务开始前调用类似：

```python
get_current_skills(storage_path)
get_skills_summary(storage_path)
```

但一开始这些函数主要服务于 `SimpleSkillInducer` 的 `skills.json`。

我们生成的是 polymorphic skill，文件结构变成：

```text
polymorphic_skills.json
polymorphic_sources/*.py
```

所以需要让：

```python
get_current_skills(...)
get_skills_summary(...)
```

也能读取 polymorphic skill。

修补后的效果是：

```text
skills: 2
Total polymorphic skills: 2
1. AbstractMiniwobSite.select_country_and_submit: ...
2. AbstractMiniwobSite.enter_text_and_submit: ...
```

这一步打通了：

```text
skill 持久化保存
  ↓
后续任务开始前能读取 skill metadata/context
```

## 5. 第三个问题：skill 只是被看到，还不能作为 action 调用

仅仅有 `polymorphic_skills.json` 还不够。

HSM executor 真正能调用的是 action set 中的函数，例如：

```python
click(...)
fill(...)
select(...)
```

所以我们需要把 polymorphic skill 导出成 BrowserGym custom action 文件：

```text
induced_polymorphic_actions.py
```

例如：

```python
def enter_text_and_submit(text: str):
    fill('14', text)
    click('15')
```

最开始我们手写/特化导出了两个函数：

```text
select_country_and_submit
enter_text_and_submit
```

后来为了避免“只针对这两个 skill 写死”，我们改成通用 AST exporter：

```text
scripts/local/export_polymorphic_actions.py
```

它做的事情是：

1. 读取 `polymorphic_skills.json`。
2. 找到每个 skill 的 concrete class source。
3. 用 Python `ast` 解析 class method。
4. 去掉 `self` 参数。
5. 把 method 导出成顶层函数。
6. 写入 `induced_polymorphic_actions.py`。
7. 用 PolySkill 自己的 `load_actions_from_file(...)` 验证能否加载。

这一步打通了：

```text
polymorphic skill
  ↓
BrowserGym custom action
```

## 6. 第四个问题：runner 没有把 action 文件注入 agent

生成 `induced_polymorphic_actions.py` 后，还需要告诉 agent：

```text
你的 action set 里除了 click/fill/select，还有这些 learned skill actions。
```

所以我们在 runner 里补了 action file 注入逻辑，大意是：

```python
polymorphic_action_file = os.path.join(storage_path, "induced_polymorphic_actions.py")
if os.path.exists(polymorphic_action_file):
    agent_config.action_file_path = polymorphic_action_file
```

运行时可以看到类似验证：

```text
action_file: .../induced_polymorphic_actions.py
```

并且手动测试 agent action doc 时可以看到：

```text
has select_country_and_submit: True
has enter_text_and_submit: True
```

这一步打通了：

```text
BrowserGym custom action
  ↓
后续任务 action/context 注入
  ↓
executor prompt 可以看到 skill action
```

## 7. 第五个问题：action 注入后又出现重复/冲突/负迁移

后面我们发现，有些导出的 action 和 BrowserGym 原生 action 或已有 custom action 冲突。

例如：

```text
select_option
click_submit
click_ok_button
```

这类 skill 有的太接近原始 primitive，有的名字泛化但内部还是固定 bid。

所以我们又做过过滤/去重：

- 跳过和内置 action 重名的函数。
- 跳过太浅的 wrapper。
- 跳过明显硬编码且不可泛化的函数。
- eval-only Round 2 中禁止继续诱导新 skill，只测试已有 skill 是否被调用。

这一步不是为了“让结果变好看”，而是为了区分：

```text
Round 1: 生成 skill
Round 2: 只使用已有 skill，不继续学习
```

这样才能分析老师关心的问题：

```text
原本失败的任务，第二轮是否调用了 PolySkill？
调用后是否仍失败？为什么？
```

## 8. 最终我们真正跑通了什么

最终我们跑通的不是完整 WebArena 论文级复现，而是 MiniWoB 上的一条可观察链路：

```text
成功任务保存 trajectory
  ↓
reward / judge 判断成功
  ↓
polymorphic prompt 诱导 skill
  ↓
parser 解析 abstract/concrete class
  ↓
validator 放行
  ↓
保存 polymorphic_skills.json + polymorphic_sources
  ↓
导出 induced_polymorphic_actions.py
  ↓
下一轮 agent 加载 learned actions
  ↓
executor prompt 中出现 learned skill action
  ↓
模型可以调用 learned skill
```



