# PolySkill MiniWoB Online Benchmark 复现运行配置

本文说明从 GitHub 克隆本仓库后，如何配置 API、MiniWoB 环境，并运行 with-skill / no-skill 200-episode benchmark。

GitHub 仓库地址：

```bash
https://github.com/hujiahua111/PolySkill-MiniWoB-Online-Skill
```

克隆后，仓库根目录就是：

```bash
PolySkill-MiniWoB-Online-Skill/
```

不要在 GitHub 仓库里寻找 `/home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev`。那是开发机器上的本地绝对路径，不是仓库结构。

## 1. 推荐目录结构

如果只克隆本仓库，还需要额外准备 `miniwob-plusplus`。推荐把它放在本仓库同级目录：

```text
workspace/
├── PolySkill-MiniWoB-Online-Skill/   # 本仓库
└── miniwob-plusplus/                 # MiniWoB 页面和注册代码
```

进入仓库：

```bash
cd workspace/PolySkill-MiniWoB-Online-Skill
```

### 1.1 准备 miniwob-plusplus

在 `workspace/` 目录下 clone MiniWoB：

```bash
cd workspace
git clone https://github.com/Farama-Foundation/miniwob-plusplus.git
```

clone 完之后目录应为：

```text
workspace/
├── PolySkill-MiniWoB-Online-Skill/
└── miniwob-plusplus/
```

本实验脚本需要用到：

```text
miniwob-plusplus/miniwob/html
miniwob-plusplus/miniwob/registration.py
```

然后进入 PolySkill 仓库，并安装 Python 依赖：

```bash
cd workspace/PolySkill-MiniWoB-Online-Skill
conda activate polyskill-dev
pip install -r requirements.txt
pip install -e .
playwright install chromium
```

确认 MiniWoB 能被 BrowserGym 注册：

```bash
python - <<'PY'
import browsergym.miniwob
print("browsergym.miniwob import ok")
PY
```

如果 `miniwob-plusplus` 不在同级目录，可以用环境变量指定：

```bash
export MINIWOB_ROOT=/path/to/miniwob-plusplus
```

脚本会自动使用：

```text
$MINIWOB_ROOT/miniwob/html
$MINIWOB_ROOT/miniwob/registration.py
```

也可以显式覆盖：

```bash
export MINIWOB_HTML=/path/to/miniwob-plusplus/miniwob/html
export MINIWOB_REGISTRATION=/path/to/miniwob-plusplus/miniwob/registration.py
```

## 2. API 配置

本实验使用 OpenAI-compatible 接口调用 DeepSeek Pro。

```bash
export POLYSKILL_OSS_API_BASE="你的 OpenAI-compatible API base url"
export POLYSKILL_OSS_API_KEY="你的 API key"
```

也兼容：

```bash
export OPENAI_BASE_URL="你的 OpenAI-compatible API base url"
export OPENAI_API_KEY="你的 API key"
```

运行时模型参数：

```bash
--provider openai-compatible
--model deepseek-v4-pro
```

不要把 API key、`.env`、含 token 的日志提交到仓库。

## 3. Python / Conda 环境

推荐使用 Python 3.10：

```bash
conda create -y -n polyskill-dev python=3.10
conda activate polyskill-dev

pip install -r requirements.txt
pip install -e .
playwright install chromium
```

快速检查：

```bash
python - <<'PY'
import browsergym.miniwob
print("browsergym.miniwob import ok")
PY
```

核心离线测试：

```bash
python -m pytest \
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

`test_induce_real` 会调用真实 LLM API，网络或 API 未配置时可能失败。

## 4. With-Skill 200-Episode Benchmark

从仓库根目录运行：

```bash
cd workspace/PolySkill-MiniWoB-Online-Skill

export POLYSKILL_OSS_API_BASE="你的 OpenAI-compatible API base url"
export POLYSKILL_OSS_API_KEY="你的 API key"
export MINIWOB_ROOT=/path/to/miniwob-plusplus
export POLYSKILL_WORKDIR="$(pwd)"

python scripts/local/run_miniwob_200_supervisor.py \
  --episodes 200 \
  --model deepseek-v4-pro \
  --provider openai-compatible \
  --port 8081 \
  --max-steps 30 \
  --task-timeout-seconds 200 \
  --env-list results/miniwob_200_online_envs.txt \
  --out results/miniwob_200_online_deepseek_pro \
  --debug results/miniwob_200_debug_deepseek_pro \
  --skills results/miniwob_200_skills_deepseek_pro \
  --report results/miniwob_200_online_deepseek_pro_summary.json
```

这个脚本会：

- 读取本地注册的 MiniWoB task type。
- 生成 200 个 episode 顺序。
- 自动启动本地 MiniWoB HTTP server。
- 逐个任务运行 online skill induction。
- 保存每个任务的 prompt、step trace、action file snapshot 和 summary。

## 5. No-Skill Baseline

no-skill baseline 使用相同 episode 顺序，但不加载 learned skill，也不归纳新 skill。

```bash
cd workspace/PolySkill-MiniWoB-Online-Skill

export POLYSKILL_OSS_API_BASE="你的 OpenAI-compatible API base url"
export POLYSKILL_OSS_API_KEY="你的 API key"
export MINIWOB_ROOT=/path/to/miniwob-plusplus
export POLYSKILL_WORKDIR="$(pwd)"

python scripts/local/run_miniwob_200_no_skill_supervisor.py \
  --episodes 200 \
  --model deepseek-v4-pro \
  --provider openai-compatible \
  --port 8081 \
  --max-steps 30 \
  --task-timeout-seconds 200 \
  --env-list results/miniwob_200_online_envs.txt \
  --out results/miniwob_200_no_skill_deepseek_pro \
  --debug results/miniwob_200_no_skill_debug_deepseek_pro \
  --skills results/miniwob_200_no_skill_empty_skills \
  --report results/miniwob_200_no_skill_deepseek_pro_summary.json
```

注意：`--skills` 必须是空目录，不能包含 `induced_polymorphic_actions.py`。

## 6. With-Skill vs No-Skill 对照分析

```bash
cd workspace/PolySkill-MiniWoB-Online-Skill
export POLYSKILL_WORKDIR="$(pwd)"

python scripts/local/compare_miniwob_200_skill_vs_no_skill.py \
  --with-skill results/miniwob_200_online_deepseek_pro_summary.json \
  --no-skill results/miniwob_200_no_skill_deepseek_pro_summary.json \
  --out-json results/miniwob_200_skill_vs_no_skill_comparison.json \
  --out-md results/miniwob_200_skill_vs_no_skill_comparison.md
```

报告会给出：

- with-skill 成功、no-skill 失败的任务。
- no-skill 成功、with-skill 失败的任务。
- 双方都成功的任务。
- 双方都失败的任务。
- with-skill run 中确实调用 learned skill 的任务。

## 7. 每个 Episode 保存的文件

每个 episode 会生成独立目录，例如：

```text
results/miniwob_200_online_deepseek_pro/028_browsergym_miniwob_click-scroll-list/
```

关键文件：

```text
episode_manifest.json      # 单个 episode 汇总
runner.stdout.log          # 运行日志
step_trace.txt             # 每一步 action / reward / error
prompt_trace.txt           # prompt/response/action 文本摘要
prompts/*.json             # 每一步 executor prompt 原始 JSON
prompts/*.txt              # 每一步 prompt 文本版
action_file_before.py      # 任务开始前 learned action 快照
action_file_after.py       # 任务结束后 learned action 快照
```

no-skill baseline 也会保存 `prompt_trace.txt`、`prompts/*.json`、`prompts/*.txt` 和 `step_trace.txt`，便于逐步对照分析。

## 8. 常见问题

### 为什么文档里不再写 `/home/hjy/...`？

因为那是开发机器上的本地路径。GitHub 使用者克隆后只会看到仓库根目录：

```text
PolySkill-MiniWoB-Online-Skill/
```

复现时应从仓库根目录运行命令，并通过 `MINIWOB_ROOT` 指定 MiniWoB 代码位置。

### 如果端口 8081 被占用怎么办？

换一个端口：

```bash
--port 8090
```

### 如果 MiniWoB 不在同级目录怎么办？

设置：

```bash
export MINIWOB_ROOT=/absolute/path/to/miniwob-plusplus
```

### 如果要指定 Python 解释器怎么办？

默认使用当前运行脚本的 Python。必要时可以设置：

```bash
export POLYSKILL_PYTHON=/path/to/python
```
