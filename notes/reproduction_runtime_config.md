# PolySkill MiniWoB Online Benchmark 复现运行配置

本文只说明完整 benchmark 复现依赖的三类运行条件：API、MiniWoB 环境、运行配置。代码修改说明和完整实验分析见：

- `notes/full_polyskill_reproduction_and_patch_report.md`
- `notes/polymorphic_chain_patch_review.md`
- `notes/polyskill_dev_full_code_changes.patch`

实际代码仓库位于：

```bash
/home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev
```

外层目录 `/home/hjy/PolySkill-WebArena-Shopping` 是实验工作目录，包含代码、MiniWoB、configs、results、notes 等内容。提交代码仓库时应以 `code/PolySkill-dev` 为主体。

## 1. API 配置

本实验使用 DeepSeek Pro 的 OpenAI-compatible 接口，通过 `litellm` / OpenAI-compatible provider 调用。

必须配置以下环境变量：

```bash
export POLYSKILL_OSS_API_BASE="你的 OpenAI-compatible API base url"
export POLYSKILL_OSS_API_KEY="你的 API key"
```

如果本地已有 OpenAI-compatible 变量，也可以使用：

```bash
export OPENAI_BASE_URL="你的 OpenAI-compatible API base url"
export OPENAI_API_KEY="你的 API key"
```

`scripts/local/run_miniwob_200_supervisor.py` 会自动做兼容：

```python
POLYSKILL_OSS_API_BASE = POLYSKILL_OSS_API_BASE or OPENAI_BASE_URL
POLYSKILL_OSS_API_KEY = POLYSKILL_OSS_API_KEY or OPENAI_API_KEY
```

本次 200-episode benchmark 使用的模型参数为：

```bash
--provider openai-compatible
--model deepseek-v4-pro
```

注意：

- API key 不要写入 git 仓库。
- `.env`、shell history、包含 key 的日志不要提交。
- 如果真实 LLM 调用失败，优先检查 DNS、代理、API base url、API key 和余额。
- 本地非真实 API 单元测试已经通过；真实 `test_induce_real` 依赖网络和 API，因此网络不通时会失败。

## 2. MiniWoB 环境配置

本实验使用本地 MiniWoB HTML 页面，由 Python HTTP server 提供页面。

### 2.1 如何准备 MiniWoB 代码

如果共享或克隆的仓库只包含 `code/PolySkill-dev`，那么复现者还需要额外准备 MiniWoB 代码。推荐目录结构如下：

```text
PolySkill-WebArena-Shopping/
├── code/
│   ├── PolySkill-dev/        # 本仓库，包含我们修改后的 PolySkill 代码
│   └── miniwob-plusplus/     # 额外准备的 MiniWoB 页面和注册代码
├── configs/
├── results/
└── notes/
```

也就是说，`miniwob-plusplus` 应该和 `PolySkill-dev` 同级，放在：

```bash
/home/hjy/PolySkill-WebArena-Shopping/code/miniwob-plusplus
```

如果复现者的工作目录不是 `/home/hjy/PolySkill-WebArena-Shopping`，有两种处理方式：

1. 保持相同相对结构，把 `PolySkill-dev` 和 `miniwob-plusplus` 都放在 `工作目录/code/` 下。
2. 或者修改 `scripts/local/run_miniwob_200_supervisor.py` 顶部的路径常量：

```python
ROOT = Path("/home/hjy/PolySkill-WebArena-Shopping")
REPO = ROOT / "code" / "PolySkill-dev"
MINIWOB_HTML = ROOT / "code" / "miniwob-plusplus" / "miniwob" / "html"
REGISTRATION = ROOT / "code" / "miniwob-plusplus" / "miniwob" / "registration.py"
PYTHON = Path("/home/hjy/miniconda3/envs/polyskill-dev/bin/python")
```

其中最关键的是 `MINIWOB_HTML` 和 `REGISTRATION`：

- `MINIWOB_HTML` 用来启动本地 MiniWoB 网页服务。
- `REGISTRATION` 用来读取本地注册的 MiniWoB task 列表，并生成 200 个 episode。

因此，如果只克隆 `PolySkill-dev`，但没有准备 `miniwob-plusplus`，benchmark 无法完整复现。

MiniWoB 代码位置：

```bash
/home/hjy/PolySkill-WebArena-Shopping/code/miniwob-plusplus
```

MiniWoB HTML 目录：

```bash
/home/hjy/PolySkill-WebArena-Shopping/code/miniwob-plusplus/miniwob/html
```

运行 200-episode supervisor 时，脚本会自动启动本地服务：

```bash
python -m http.server 8081 --bind 127.0.0.1
```

服务根目录是：

```bash
/home/hjy/PolySkill-WebArena-Shopping/code/miniwob-plusplus/miniwob/html
```

然后脚本会设置：

```bash
MINIWOB_URL=http://127.0.0.1:8081/miniwob/
```

因此复现时需要保证：

- `code/miniwob-plusplus` 存在。
- `browsergym.miniwob` 可以正常 import。
- Playwright / BrowserGym 依赖已安装。
- 本机端口 `8081` 未被占用；如果被占用，可以用 `--port` 换端口。

快速检查命令：

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev
/home/hjy/miniconda3/bin/conda run -n polyskill-dev python - <<'PY'
import browsergym.miniwob
print("browsergym.miniwob import ok")
PY
```

## 3. Conda 环境配置

本机使用的 conda 环境为：

```bash
polyskill-dev
```

Python 路径：

```bash
/home/hjy/miniconda3/envs/polyskill-dev/bin/python
```

进入代码仓库：

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev
```

推荐先跑非真实 API 的核心测试：

```bash
/home/hjy/miniconda3/bin/conda run -n polyskill-dev python -m pytest \
  tests/test_import.py \
  tests/test_entrypoints_import.py \
  tests/test_skill_induction_shim.py \
  tests/core/test_online_hook.py \
  tests/core/test_polymorphic_inducer.py \
  tests/evaluation/test_eval_loop_mock.py \
  tests/e2e/test_pipeline_smoke.py \
  tests/agents/test_hsm_agent.py \
  -q -k "not induce_real"
```

当前本机结果：

```text
21 passed, 1 skipped, 1 deselected
```

`test_induce_real` 是真实 LLM 调用测试，不适合作为离线环境的必过项。网络、DNS 或 API 未配置时会失败。

## 4. 200-episode Benchmark 运行配置

200 个 episode 的主入口：

```bash
/home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev/scripts/local/run_miniwob_200_supervisor.py
```

任务列表会写入：

```bash
/home/hjy/PolySkill-WebArena-Shopping/configs/miniwob_200_online_envs.txt
```

该文件包含 200 行 episode。生成逻辑是：

1. 先读取本地注册的所有 MiniWoB task type。
2. 每个 task type 跑一次。
3. 如果不足 200 个，则从 task list 开头按确定顺序重复补齐到 200 个。

默认输出目录：

```bash
results/miniwob_200_online_deepseek_pro
```

默认 debug prompt 目录：

```bash
results/miniwob_200_debug_deepseek_pro
```

默认 skill 目录：

```bash
results/miniwob_200_skills_deepseek_pro
```

默认 summary：

```bash
results/miniwob_200_online_deepseek_pro_summary.json
```

推荐复现命令：

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev

export POLYSKILL_OSS_API_BASE="你的 OpenAI-compatible API base url"
export POLYSKILL_OSS_API_KEY="你的 API key"
export MINIWOB_TASK_TIMEOUT_SECONDS=200

/home/hjy/miniconda3/envs/polyskill-dev/bin/python \
  scripts/local/run_miniwob_200_supervisor.py \
  --episodes 200 \
  --model deepseek-v4-pro \
  --provider openai-compatible \
  --port 8081 \
  --max-steps 30 \
  --task-timeout-seconds 200 \
  --out /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_200_online_deepseek_pro \
  --debug /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_200_debug_deepseek_pro \
  --skills /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_200_skills_deepseek_pro \
  --report /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_200_online_deepseek_pro_summary.json
```

如果想从空 skill 库重新开始，应先换一个新的 `--skills` 目录，或者清空旧目录。不要在正式复现时混用旧 skill，否则 online 结果不干净。

### 4.1 无 Skill Baseline 和对照分析

如果需要对照验证 skill 是否真正带来收益，可以用同一份 200-episode 顺序再跑一次 no-skill baseline。该 baseline 满足：

- 使用 `configs/miniwob_200_online_envs.txt` 中的同一任务顺序。
- 不加载 `induced_polymorphic_actions.py`。
- 不归纳新 skill。
- 只让原始 HSM agent 直接执行 MiniWoB 任务。

推荐命令：

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev

export POLYSKILL_OSS_API_BASE="你的 OpenAI-compatible API base url"
export POLYSKILL_OSS_API_KEY="你的 API key"
export MINIWOB_TASK_TIMEOUT_SECONDS=200

/home/hjy/miniconda3/envs/polyskill-dev/bin/python \
  scripts/local/run_miniwob_200_no_skill_supervisor.py \
  --episodes 200 \
  --model deepseek-v4-pro \
  --provider openai-compatible \
  --port 8081 \
  --max-steps 30 \
  --task-timeout-seconds 200 \
  --env-list /home/hjy/PolySkill-WebArena-Shopping/configs/miniwob_200_online_envs.txt \
  --out /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_200_no_skill_deepseek_pro \
  --debug /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_200_no_skill_debug_deepseek_pro \
  --skills /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_200_no_skill_empty_skills \
  --report /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_200_no_skill_deepseek_pro_summary.json
```

注意：`--skills` 必须指向一个没有 `induced_polymorphic_actions.py` 的空目录。如果该目录里已有 learned action 文件，脚本会直接报错，避免误把 skill baseline 跑成 with-skill run。

baseline 跑完后，用下面命令生成对照分析：

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev

/home/hjy/miniconda3/envs/polyskill-dev/bin/python \
  scripts/local/compare_miniwob_200_skill_vs_no_skill.py \
  --with-skill /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_200_online_deepseek_pro_summary.json \
  --no-skill /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_200_no_skill_deepseek_pro_summary.json \
  --out-json /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_200_skill_vs_no_skill_comparison.json \
  --out-md /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_200_skill_vs_no_skill_comparison.md
```

对照报告会给出四类结果：

- `with_skill_success && no_skill_fail`：有 skill 成功、无 skill 失败，说明 skill run 可能带来收益。
- `with_skill_fail && no_skill_success`：无 skill 成功、有 skill 失败，说明 skill run 可能引入负迁移或提示干扰。
- `both_success`：两者都成功。
- `both_fail`：两者都失败。

报告还会单独列出 `changed_with_explicit_skill_use`，也就是结果发生变化且 with-skill run 中确实调用了 learned skill 的任务。这一类最适合做论文/报告里的具体案例分析。

## 5. 每个任务会保存什么

每个 episode 会生成独立目录，例如：

```bash
results/miniwob_200_online_deepseek_pro/053_browsergym_miniwob_email-inbox-forward
```

其中关键文件包括：

```text
episode_manifest.json      # 单个 episode 的汇总信息
runner.stdout.log          # 该 episode 的运行 stdout
step_trace.txt             # 每一步执行的 action、reward、last_action_error
action_file_before.py      # 该任务开始前可用的 induced action 快照
action_file_after.py       # 该任务结束后 action 文件快照
prompts/*.json             # 每一步 executor prompt / response / final_action
```

用于判断 skill 是否被复用的字段在 summary / episode_manifest 中：

```json
"used_skill_actions": ["click_button"]
```

用于判断该任务之前是否已有 skill：

```json
"skills_available_before": 12
```

用于判断该任务是否新归纳出 skill：

```json
"skill_induced": "select_checkboxes_and_submit"
```

用于判断 action file 是否被在线注入：

```json
"action_file_before": ".../induced_polymorphic_actions.py"
"action_file_after": ".../induced_polymorphic_actions.py"
```

## 6. Online Skill 运行逻辑

本实验不是先完整跑一轮再跑第二轮，而是 single-pass online：

```text
Task i 执行
  -> 如果成功，保存轨迹
  -> 从成功轨迹归纳 skill
  -> 导出 induced_polymorphic_actions.py
  -> Task i+1 创建 agent 时加载该 action file
  -> executor prompt 中出现新增 skill
  -> LLM 可以选择调用该 skill
```

关键导出文件：

```bash
results/miniwob_200_skills_deepseek_pro/induced_polymorphic_actions.py
```

该文件里的 learned skill 本质上是 Python action 函数。它不是浏览器原生动作，而是对 BrowserGym primitive action 的组合，例如：

```python
def click_button(button_text: str) -> None:
    click_located(role='button', name_contains=button_text)
```

其中 `click_located(...)` 会先根据当前 accessibility tree / semantic snapshot 找到当前页面的 BrowserGym bid，再调用底层 primitive：

```python
click(bid)
```

因此 learned skill 能和 BrowserGym/browser 交互，是因为最终仍然落到 BrowserGym 已支持的 `click`、`fill`、`select_option` 等 primitive action。

## 7. 提交仓库前检查

共享或提交仓库前，建议在 `code/PolySkill-dev` 中检查：

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev
git status --short
rg -n "sk-|api_key|OPENAI_API_KEY|POLYSKILL_OSS_API_KEY|DEEPSEEK_API_KEY|Authorization" .
```

不要提交：

- API key。
- `.env`。
- 巨大的完整 `results/` 目录，除非接收者明确要求共享完整实验产物。
- 包含私密 token 的 shell 输出或日志。

应该提交：

- `polyskill/` 下修改后的源码。
- `scripts/local/` 下用于 MiniWoB online benchmark 的脚本。
- `examples/configs/` 下新增配置。
- `tests/` 下新增或修改的测试。
- 必要的 `notes/` 复现文档和代码修改说明。
