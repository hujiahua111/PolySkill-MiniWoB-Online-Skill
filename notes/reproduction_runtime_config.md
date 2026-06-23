# PolySkill MiniWoB Online Benchmark 复现运行配置

本文说明如何从 GitHub 克隆代码，并复现 MiniWoB with-skill / no-skill 200-episode benchmark。

## 1. 克隆代码和 MiniWoB

从一个空工作目录开始：

```bash
mkdir -p workspace
cd workspace

git clone https://github.com/hujiahua111/PolySkill-MiniWoB-Online-Skill.git
git clone https://github.com/Farama-Foundation/miniwob-plusplus.git
```

完成后目录结构应为：

```text
workspace/
├── PolySkill-MiniWoB-Online-Skill/
└── miniwob-plusplus/
```

进入 PolySkill 仓库：

```bash
cd PolySkill-MiniWoB-Online-Skill
```

设置 MiniWoB 路径：

```bash
export MINIWOB_ROOT="$(pwd)/../miniwob-plusplus"
```

脚本会使用以下文件：

```text
$MINIWOB_ROOT/miniwob/html
$MINIWOB_ROOT/miniwob/registration.py
```

MiniWoB 运行环境由三部分组成：

1. `miniwob-plusplus/`：提供 MiniWoB HTML 页面和 `registration.py` 任务注册文件。
2. `browsergym-miniwob`：Python 包，负责把 MiniWoB task 注册成 `browsergym/miniwob.*` 环境。
3. `playwright chromium`：浏览器运行环境，负责打开本地 MiniWoB 页面并执行动作。

后面的环境安装步骤会安装 `browsergym-miniwob` 和 Playwright Chromium。

## 2. 创建 Python 环境

推荐使用 Python 3.10：

```bash
conda create -y -n polyskill-dev python=3.10
conda activate polyskill-dev

pip install -r requirements.txt
pip install -e .
playwright install chromium
```

检查 BrowserGym MiniWoB 是否可导入：

```bash
python - <<'PY'
import browsergym.miniwob
print("browsergym.miniwob import ok")
PY
```

检查本地 MiniWoB 文件是否存在：

```bash
test -d "$MINIWOB_ROOT/miniwob/html"
test -f "$MINIWOB_ROOT/miniwob/registration.py"
```

运行离线测试：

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

`test_induce_real` 会调用真实 LLM API，不作为离线环境检查项。

## 3. 配置 API

本实验使用 OpenAI-compatible 接口调用 DeepSeek Pro：

```bash
export POLYSKILL_OSS_API_BASE="你的 OpenAI-compatible API base url"
export POLYSKILL_OSS_API_KEY="你的 API key"
```

也兼容：

```bash
export OPENAI_BASE_URL="你的 OpenAI-compatible API base url"
export OPENAI_API_KEY="你的 API key"
```

运行脚本时使用：

```bash
--provider openai-compatible
--model deepseek-v4-pro
```

## 4. 运行 With-Skill 200-Episode Benchmark

确认当前目录是仓库根目录：

```bash
pwd
```

应显示类似：

```text
.../workspace/PolySkill-MiniWoB-Online-Skill
```

设置运行目录：

```bash
export POLYSKILL_WORKDIR="$(pwd)"
export MINIWOB_ROOT="$(pwd)/../miniwob-plusplus"
```

为保证从零开始复现，先清理旧输出：

```bash
rm -rf \
  results/miniwob_200_online_deepseek_pro \
  results/miniwob_200_debug_deepseek_pro \
  results/miniwob_200_skills_deepseek_pro \
  results/miniwob_200_online_deepseek_pro_summary.json \
  results/miniwob_200_online_envs.txt
```

启动 with-skill run：

```bash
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

该脚本会：

- 读取 `$MINIWOB_ROOT/miniwob/registration.py` 中注册的 MiniWoB task type。
- 生成 200 个 episode 顺序并写入 `results/miniwob_200_online_envs.txt`。
- 自动从 `$MINIWOB_ROOT/miniwob/html` 启动 MiniWoB HTTP server。
- 逐任务运行 online skill induction。
- 保存 prompt、step trace、action file snapshot 和 summary。

## 5. 运行 No-Skill Baseline

no-skill baseline 使用同一个 episode 顺序文件：

```text
results/miniwob_200_online_envs.txt
```

它不加载 learned skill，也不归纳新 skill。

先清理旧输出：

```bash
rm -rf \
  results/miniwob_200_no_skill_deepseek_pro \
  results/miniwob_200_no_skill_debug_deepseek_pro \
  results/miniwob_200_no_skill_empty_skills \
  results/miniwob_200_no_skill_deepseek_pro_summary.json
```

启动 no-skill run：

```bash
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

`results/miniwob_200_no_skill_empty_skills` 必须是空目录，不能包含 `induced_polymorphic_actions.py`。

## 6. 生成 With-Skill vs No-Skill 对照报告

```bash
python scripts/local/compare_miniwob_200_skill_vs_no_skill.py \
  --with-skill results/miniwob_200_online_deepseek_pro_summary.json \
  --no-skill results/miniwob_200_no_skill_deepseek_pro_summary.json \
  --out-json results/miniwob_200_skill_vs_no_skill_comparison.json \
  --out-md results/miniwob_200_skill_vs_no_skill_comparison.md
```

输出：

```text
results/miniwob_200_skill_vs_no_skill_comparison.json
results/miniwob_200_skill_vs_no_skill_comparison.md
```

## 7. 每个 Episode 保存的文件

with-skill 每个 episode 会生成独立目录，例如：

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

no-skill baseline 也会保存：

```text
episode_manifest.json
runner.stdout.log
step_trace.txt
prompt_trace.txt
prompts/*.json
prompts/*.txt
```
