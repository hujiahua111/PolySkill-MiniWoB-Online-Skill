# PolySkill MiniWoB Online Skill 实验复现配置

## 1. 这份文档给谁用

这是一份给第二个同学或老师复现实验用的配置文件。目标不是复盘调试失败过程，而是让对方按步骤跑出同一类实验结果，并能检查：

```text
成功轨迹
  -> polymorphic prompt
  -> LLM 输出 skill
  -> parser / validator 接收
  -> skill 持久化
  -> 导出为 action file
  -> 下一任务加载 action/context
  -> executor prompt 中出现 skill
  -> LLM 调用 skill
```

本实验最终复现的是 MiniWoB 上的 online skill induction，不是 WebArena shopping 全量站点复现。WebArena shopping Docker image 约 63GB，不在本 VM 中作为必需步骤。

## 2. 目录约定

以下路径是当前 VM 上已经验证过的路径。换机器时可以改路径，但后续命令中的路径要同步替换。

```text
项目根目录:
/home/hjy/PolySkill-WebArena-Shopping

PolySkill 代码目录:
/home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev

MiniWoB++ HTML 目录:
/home/hjy/PolySkill-WebArena-Shopping/code/miniwob-plusplus/miniwob/html

配置文件目录:
/home/hjy/PolySkill-WebArena-Shopping/configs

实验结果目录:
/home/hjy/PolySkill-WebArena-Shopping/results

复现文档目录:
/home/hjy/PolySkill-WebArena-Shopping/notes
```

原始上游仓库：

```text
https://github.com/simonucl/PolySkill.git
branch: dev
本实验起始 commit: 3b174bf92189a10ca69467d8d7b1e824b9dd46c9
```

## 3. 环境要求

### 3.1 系统要求

建议环境：

```text
Linux / WSL / VM
Python 3.10
Conda
可访问 DeepSeek API
可启动本地 HTTP server
```

本机已验证 Python：

```text
/home/hjy/miniconda3/envs/polyskill-dev/bin/python
Python 3.10.20
```

### 3.2 创建 Conda 环境

```bash
/home/hjy/miniconda3/bin/conda create -y -n polyskill-dev python=3.10 --override-channels -c defaults
```

### 3.3 安装 PolySkill 依赖

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev
/home/hjy/miniconda3/bin/conda run -n polyskill-dev pip install -r requirements.txt
/home/hjy/miniconda3/bin/conda run -n polyskill-dev pip install -e .
```

### 3.4 安装 / 检查 Playwright 浏览器

如果浏览器缺失，运行：

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev
/home/hjy/miniconda3/bin/conda run -n polyskill-dev playwright install chromium
```

### 3.5 基础 import 检查

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev
/home/hjy/miniconda3/bin/conda run -n polyskill-dev python - <<'PY'
import polyskill
import polyskill.evaluation
import browsergym
import litellm
print("imports OK")
PY
```

预期输出：

```text
imports OK
```

## 4. 启动 MiniWoB 服务

MiniWoB 通过本地 HTTP server 提供 HTML 文件。

打开一个终端，执行：

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/miniwob-plusplus/miniwob/html
python3 -m http.server 8081 --bind 127.0.0.1
```

保持该终端运行。另一个终端检查：

```bash
curl -I http://127.0.0.1:8081/miniwob/
```

只要能连上本地服务即可。

本实验使用：

```bash
export MINIWOB_URL=http://127.0.0.1:8081/miniwob/
```

## 5. 配置 DeepSeek Pro / OpenAI-compatible API

不要把真实 API key 写进文档或 git。运行前在 shell 中设置：

```bash
export OPENAI_BASE_URL=https://api.deepseek.com/v1
export OPENAI_API_KEY=你的_DeepSeek_API_Key
export POLYSKILL_OSS_API_BASE=$OPENAI_BASE_URL
export POLYSKILL_OSS_API_KEY=$OPENAI_API_KEY
export MINIWOB_URL=http://127.0.0.1:8081/miniwob/
```

本实验使用的模型参数：

```text
provider: openai-compatible
model: deepseek-v4-pro
temperature: 0.0
```

## 6. 本实验依赖的代码补丁

第二个人如果使用当前 VM 的 patched worktree，可以直接运行后续命令。如果从上游 `PolySkill` dev 分支重新开始，需要把本节列出的改动同步过去。

当前相对上游 dev 分支的代码规模：

```text
15 files changed, 506 insertions(+), 25 deletions(-)
```

完整逐行代码增删已经导出为 patch 文件：

```text
/home/hjy/PolySkill-WebArena-Shopping/notes/polyskill_dev_full_code_changes.patch
```

这份 patch 包含两部分：

1. 已被 git 跟踪文件的逐行 diff，即每一处 `+` 新增代码和 `-` 删除代码。
2. 当前 worktree 中新增但尚未被 git 跟踪的文件全文，例如 `semantic_actions.py`、`polymorphic_action_exporter.py` 和 `scripts/local/*.py`。

如果要在另一份上游 dev 仓库里复现代码改动，可以先参考本节表格理解每个文件为什么改，再按 `polyskill_dev_full_code_changes.patch` 查看或应用具体代码。

补丁文件生成命令：

```bash
cd /home/hjy/PolySkill-WebArena-Shopping
python3 - <<'PY'
from pathlib import Path
import subprocess
root = Path('/home/hjy/PolySkill-WebArena-Shopping')
repo = root / 'code/PolySkill-dev'
out = root / 'notes/polyskill_dev_full_code_changes.patch'
tracked = subprocess.run(['git','-C',str(repo),'diff','--','.'], text=True, capture_output=True, check=True).stdout
untracked = subprocess.run(['git','-C',str(repo),'ls-files','--others','--exclude-standard'], text=True, capture_output=True, check=True).stdout.splitlines()
parts = [tracked.rstrip(), '']
for rel in untracked:
    p = repo / rel
    if not p.is_file():
        continue
    content = p.read_text(encoding='utf-8', errors='replace').splitlines()
    parts.append(f'diff --git a/{rel} b/{rel}')
    parts.append('new file mode 100644')
    parts.append('index 0000000..0000000')
    parts.append('--- /dev/null')
    parts.append(f'+++ b/{rel}')
    parts.append(f'@@ -0,0 +1,{len(content)} @@')
    parts.extend('+' + line for line in content)
    parts.append('')
out.write_text('\n'.join(parts), encoding='utf-8')
print(out)
PY
```

新增文件：

```text
polyskill/agents/agent/asi_utils/semantic_actions.py
polyskill/core/polymorphic_action_exporter.py
examples/configs/miniwob_polyskill_polymorphic.yaml
scripts/local/export_polymorphic_actions.py
scripts/local/reinduce_focused_skills.py
scripts/local/run_miniwob_deepseek_debug.py
scripts/local/run_miniwob_focused_polyskill.py
scripts/local/run_miniwob_overnight_supervisor.py
scripts/local/run_miniwob_polyskill_all.py
scripts/local/run_miniwob_polyskill_benchmark.py
scripts/local/run_miniwob_polyskill_resume.py
```

修改文件与作用：

| 文件 | 复现实验需要它的原因 |
| --- | --- |
| `tests/e2e/test_pipeline_smoke.py` | 显式 import `browsergym.miniwob`，保证 MiniWoB env 注册。 |
| `polyskill/model/fm.py` | 支持 `POLYSKILL_DEBUG_LOG_DIR`，可保存模型 prompt/response。 |
| `polyskill/agents/agent/hsm_agent.py` | executor prompt 中加入 skill 选择规则；支持 executor debug；让 LLM 看到 action 文档并选择 skill。 |
| `polyskill/evaluation/eval_loop.py` | trajectory 中保存 `axtree_txt`、`bid_semantics`、`action_bid_semantics`。 |
| `polyskill/core/online_hook.py` | 成功轨迹后诱导 polymorphic skill；持久化 `polymorphic_skills.json` 和 source；读取 current skills。 |
| `polyskill/prompts/induction/polymorphic.py` | induction prompt 要求尽量用语义定位动作，减少固定 bid。 |
| `polyskill/core/polymorphic_action_exporter.py` | 将 polymorphic skill 导出为 BrowserGym custom action 文件。 |
| `polyskill/agents/agent/asi_utils/semantic_actions.py` | 提供 `locate_element`、`fill_located`、`click_located`、`select_option_located`。 |
| `polyskill/agents/agent/asi_utils/utils.py` | 把 semantic actions 和 learned action file 加入 action set。 |
| `polyskill/agents/agent/asi_utils/custom_action.py` | 避免 action set 重复污染；把 semantic helper 一起注入可执行 action code。 |
| `polyskill/experiments/run_eval_with_skill_induction.py` | official runner 中支持 `induced_polymorphic_actions.py` 注入 agent。 |
| `scripts/local/run_miniwob_focused_polyskill.py` | 本实验主 runner：online/eval 模式、逐任务刷新 action file、记录 skill reuse。 |
| `scripts/local/run_miniwob_overnight_supervisor.py` | 长跑 supervisor：按 stage 跑任务，单任务超时后继续。 |

关键能力对应关系：

```text
trajectory 保存语义信息:
  polyskill/evaluation/eval_loop.py

成功轨迹 -> polymorphic skill:
  polyskill/core/online_hook.py
  polyskill/core/inducers/polymorphic_inducer.py
  polyskill/prompts/induction/polymorphic.py

skill 保存:
  polymorphic_skills.json
  polymorphic_sources/*.py

skill -> action file:
  polyskill/core/polymorphic_action_exporter.py

action file -> executor prompt:
  run_miniwob_focused_polyskill.py
  polyskill/agents/agent/asi_utils/utils.py
  polyskill/agents/agent/hsm_agent.py
```

## 7. 运行前测试

### 7.1 单元测试

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev
/home/hjy/miniconda3/bin/conda run -n polyskill-dev python -m pytest tests/agents/test_hsm_agent.py -q
```

当前已验证结果：

```text
6 passed
```

### 7.2 检查 action 文件能加载

如果已有 skill action 文件：

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev
/home/hjy/miniconda3/bin/conda run -n polyskill-dev python - <<'PY'
from polyskill.agents.agent.asi_utils.utils import load_actions_from_file
path = "/home/hjy/PolySkill-WebArena-Shopping/results/miniwob_stage_a_rerun_prompt_rule_skills_deepseek_pro/induced_polymorphic_actions.py"
actions = load_actions_from_file(path)
print(len(actions))
print([a.__name__ for a in actions[:10]])
PY
```

预期：

```text
能输出 action 数量和函数名，不报 ImportError / SyntaxError。
```

## 8. 配置文件

任务分组文件在：

```text
/home/hjy/PolySkill-WebArena-Shopping/configs
```

关键文件：

| 文件 | 用途 |
| --- | --- |
| `miniwob_chain_smoke_envs.txt` | 最小链路 smoke。 |
| `miniwob_stage_a_online_envs.txt` | 高迁移基础任务。 |
| `miniwob_stage_b_online_envs.txt` | 表单、邮件、订票等 workflow。 |
| `miniwob_stage_c_online_envs.txt` | 日期、表格、社交媒体等专项任务。 |
| `miniwob_stage_d_online_envs.txt` | 拖拽、滑块、颜色、几何/数学/视觉任务。 |
| `miniwob_failed_skill_reuse_envs.txt` | 后续用于重跑失败且复用 skill 的任务。 |

## 9. 最小链路 smoke

目的：确认以下链路能跑：

```text
真实 MiniWoB task
  -> agent 执行
  -> trajectory 保存
  -> 成功后 induction
  -> skill 保存
  -> action file 导出
```

命令：

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev

MINIWOB_URL=http://127.0.0.1:8081/miniwob/ \
POLYSKILL_OSS_API_BASE=$OPENAI_BASE_URL \
POLYSKILL_OSS_API_KEY=$OPENAI_API_KEY \
/home/hjy/miniconda3/bin/conda run -n polyskill-dev python scripts/local/run_miniwob_focused_polyskill.py \
  --mode online \
  --env-list /home/hjy/PolySkill-WebArena-Shopping/configs/miniwob_chain_smoke_envs.txt \
  --out /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_chain_smoke_online_deepseek_pro \
  --skills /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_chain_smoke_skills_deepseek_pro \
  --provider openai-compatible \
  --model deepseek-v4-pro \
  --max-steps 30
```

检查：

```bash
ls -la /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_chain_smoke_skills_deepseek_pro
cat /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_chain_smoke_online_deepseek_pro/summary.json
```

应关注字段：

```text
skills_available_before
skill_induced
action_file_before
action_file_after
used_skill_actions
```

## 10. Stage A online run

Stage A 只跑基础高迁移任务，避免一开始混入拖拽、视觉、几何任务污染 skill。

如果要沿用 smoke 生成的初始 skill：

```bash
rm -rf /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_stage_a_rerun_prompt_rule_skills_deepseek_pro
mkdir -p /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_stage_a_rerun_prompt_rule_skills_deepseek_pro
cp -a /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_chain_smoke_skills_deepseek_pro/. \
  /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_stage_a_rerun_prompt_rule_skills_deepseek_pro/
```

运行 Stage A：

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev

MINIWOB_URL=http://127.0.0.1:8081/miniwob/ \
POLYSKILL_OSS_API_BASE=$OPENAI_BASE_URL \
POLYSKILL_OSS_API_KEY=$OPENAI_API_KEY \
/home/hjy/miniconda3/bin/conda run -n polyskill-dev python scripts/local/run_miniwob_focused_polyskill.py \
  --mode online \
  --env-list /home/hjy/PolySkill-WebArena-Shopping/configs/miniwob_stage_a_online_envs.txt \
  --out /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_stage_a_rerun_prompt_rule_online_deepseek_pro \
  --skills /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_stage_a_rerun_prompt_rule_skills_deepseek_pro \
  --provider openai-compatible \
  --model deepseek-v4-pro \
  --max-steps 30
```

检查：

```bash
cat /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_stage_a_rerun_prompt_rule_online_deepseek_pro/summary.json
ls -la /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_stage_a_rerun_prompt_rule_skills_deepseek_pro/induced_polymorphic_actions.py
```

## 11. Stage B/C/D online long run

Stage B/C/D 使用 supervisor 跑。它会：

- 自动逐任务运行。
- 单任务超过 timeout 后记为失败并继续。
- 每个成功任务后保存 skill。
- 每个后续任务开始前刷新 action file。
- 最终生成统一 summary。

命令：

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev

OPENAI_BASE_URL=$OPENAI_BASE_URL \
OPENAI_API_KEY=$OPENAI_API_KEY \
POLYSKILL_OSS_API_BASE=$OPENAI_BASE_URL \
POLYSKILL_OSS_API_KEY=$OPENAI_API_KEY \
/home/hjy/miniconda3/bin/conda run -n polyskill-dev python scripts/local/run_miniwob_overnight_supervisor.py \
  --task-timeout-seconds 1200
```

输出位置：

```text
/home/hjy/PolySkill-WebArena-Shopping/results/miniwob_overnight_online_deepseek_pro
/home/hjy/PolySkill-WebArena-Shopping/results/miniwob_overnight_debug_deepseek_pro
/home/hjy/PolySkill-WebArena-Shopping/results/miniwob_final_online_deepseek_pro_summary.json
```

查看最终结果：

```bash
cat /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_final_online_deepseek_pro_summary.json
```

## 12. 当前已复现实验结果

当前完整 online benchmark summary：

```text
/home/hjy/PolySkill-WebArena-Shopping/results/miniwob_final_online_deepseek_pro_summary.json
```

结果：

```text
total: 83
success: 29
failed: 54
success_rate: 34.94%
skill_reuse_tasks: 16
successful_with_skill_reuse: 8
failed_with_skill_reuse: 8
persisted_skills: 27
exported_action_count: 24
```

按 stage：

```text
Stage A: 18 total, 12 success, 6 failed, 4 reuse, 0 failed_with_reuse
Stage B: 13 total, 3 success, 10 failed, 3 reuse, 3 failed_with_reuse
Stage C: 19 total, 8 success, 11 failed, 7 reuse, 5 failed_with_reuse
Stage D: 33 total, 6 success, 27 failed, 2 reuse, 0 failed_with_reuse
```

实际复用过的 skill：

```text
click_contact_email
enter_name_and_submit
focus_text_input
pick_color_and_submit
retweet
search_movies
select_date_and_submit
select_options_and_submit
submit_answer
submit_form_text
submit_text
```

## 13. 如何确认 online skill 链路真的打通

看最终 summary 中每个 item 的字段：

```json
{
  "skills_available_before": 4,
  "action_file_before": ".../induced_polymorphic_actions.py",
  "action_file_after": ".../induced_polymorphic_actions.py",
  "used_skill_actions": ["enter_name_and_submit"],
  "skill_induced": "enter_name_and_submit"
}
```

判断标准：

| 字段 | 说明 |
| --- | --- |
| `skills_available_before > 0` | 当前任务开始前已有 skill。 |
| `action_file_before` 非空 | 当前 agent 加载了 learned action file。 |
| `used_skill_actions` 非空 | 当前任务实际调用了 learned skill action。 |
| `skill_induced` 非空 | 当前成功任务又生成了新 skill。 |
| 下一任务的 `skills_available_before` 增加 | online pass 内新 skill 被后续任务看到了。 |

## 14. 生成 skill 复用 prompt 报告

已有报告：

```text
/home/hjy/PolySkill-WebArena-Shopping/notes/overnight_83_skill_reuse_prompt_report.md
/home/hjy/PolySkill-WebArena-Shopping/notes/overnight_83_skill_reuse_prompts/
```

该报告覆盖昨晚 83 个任务中所有 `used_skill_actions` 非空的任务：

```text
skill_reuse_tasks: 16
任务-skill-prompt 记录: 17
```

其中 `read-table` 同时调用了两个 skill，所以记录数是 17。

报告包含：

- 每个任务的 goal。
- 成功/失败。
- 使用的 skill。
- 实际 action。
- 对应 skill 源码。
- 对应 executor prompt 全文。

## 15. 失败且复用 skill 的重跑验证

如果要复现 helper 修复后的验证，可以运行：

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev

MINIWOB_URL=http://127.0.0.1:8081/miniwob/ \
POLYSKILL_OSS_API_BASE=$OPENAI_BASE_URL \
POLYSKILL_OSS_API_KEY=$OPENAI_API_KEY \
/home/hjy/miniconda3/bin/conda run -n polyskill-dev python scripts/local/run_miniwob_focused_polyskill.py \
  --mode eval \
  --env-list /home/hjy/PolySkill-WebArena-Shopping/configs/miniwob_failed_skill_reuse_envs.txt \
  --out /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_failed_skill_reuse_rerun_after_helper_fix \
  --skills /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_stage_a_rerun_prompt_rule_skills_deepseek_pro \
  --provider openai-compatible \
  --model deepseek-v4-pro \
  --max-steps 30
```

当前已验证结果：

```text
total: 8
success: 1
failed: 7
success_rate: 12.5%
```

验证点：

```text
不再出现 NameError: _normalize_role
enter-date 使用 select_date_and_submit 后成功
no-skill 对照中同类 enter-date 失败
```

no-skill 对照命令：

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev

MINIWOB_URL=http://127.0.0.1:8081/miniwob/ \
POLYSKILL_OSS_API_BASE=$OPENAI_BASE_URL \
POLYSKILL_OSS_API_KEY=$OPENAI_API_KEY \
/home/hjy/miniconda3/bin/conda run -n polyskill-dev python scripts/local/run_miniwob_focused_polyskill.py \
  --mode eval \
  --env-list /home/hjy/PolySkill-WebArena-Shopping/configs/miniwob_enter_date_only.txt \
  --out /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_enter_date_no_skill_after_helper_fix \
  --skills /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_empty_no_skill_control \
  --provider openai-compatible \
  --model deepseek-v4-pro \
  --max-steps 30
```

## 16. 重要产物路径

| 产物 | 路径 |
| --- | --- |
| 最终 summary | `/home/hjy/PolySkill-WebArena-Shopping/results/miniwob_final_online_deepseek_pro_summary.json` |
| 最终 skill 库 | `/home/hjy/PolySkill-WebArena-Shopping/results/miniwob_stage_a_rerun_prompt_rule_skills_deepseek_pro` |
| 导出的 action file | `/home/hjy/PolySkill-WebArena-Shopping/results/miniwob_stage_a_rerun_prompt_rule_skills_deepseek_pro/induced_polymorphic_actions.py` |
| persisted skill metadata | `/home/hjy/PolySkill-WebArena-Shopping/results/miniwob_stage_a_rerun_prompt_rule_skills_deepseek_pro/polymorphic_skills.json` |
| skill source 目录 | `/home/hjy/PolySkill-WebArena-Shopping/results/miniwob_stage_a_rerun_prompt_rule_skills_deepseek_pro/polymorphic_sources` |
| 83-task skill prompt 报告 | `/home/hjy/PolySkill-WebArena-Shopping/notes/overnight_83_skill_reuse_prompt_report.md` |
| 83-task prompt 附件 | `/home/hjy/PolySkill-WebArena-Shopping/notes/overnight_83_skill_reuse_prompts` |
| 本配置文档 | `/home/hjy/PolySkill-WebArena-Shopping/notes/full_polyskill_reproduction_and_patch_report.md` |

## 17. 最短复现命令清单

假设依赖已经安装、MiniWoB server 已启动、API 环境变量已设置：

```bash
cd /home/hjy/PolySkill-WebArena-Shopping/code/PolySkill-dev

# 1. 测试 agent/action_set 补丁
/home/hjy/miniconda3/bin/conda run -n polyskill-dev python -m pytest tests/agents/test_hsm_agent.py -q

# 2. 跑 smoke
MINIWOB_URL=http://127.0.0.1:8081/miniwob/ \
POLYSKILL_OSS_API_BASE=$OPENAI_BASE_URL \
POLYSKILL_OSS_API_KEY=$OPENAI_API_KEY \
/home/hjy/miniconda3/bin/conda run -n polyskill-dev python scripts/local/run_miniwob_focused_polyskill.py \
  --mode online \
  --env-list /home/hjy/PolySkill-WebArena-Shopping/configs/miniwob_chain_smoke_envs.txt \
  --out /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_chain_smoke_online_deepseek_pro \
  --skills /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_chain_smoke_skills_deepseek_pro \
  --provider openai-compatible \
  --model deepseek-v4-pro \
  --max-steps 30

# 3. 跑 Stage A
MINIWOB_URL=http://127.0.0.1:8081/miniwob/ \
POLYSKILL_OSS_API_BASE=$OPENAI_BASE_URL \
POLYSKILL_OSS_API_KEY=$OPENAI_API_KEY \
/home/hjy/miniconda3/bin/conda run -n polyskill-dev python scripts/local/run_miniwob_focused_polyskill.py \
  --mode online \
  --env-list /home/hjy/PolySkill-WebArena-Shopping/configs/miniwob_stage_a_online_envs.txt \
  --out /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_stage_a_rerun_prompt_rule_online_deepseek_pro \
  --skills /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_stage_a_rerun_prompt_rule_skills_deepseek_pro \
  --provider openai-compatible \
  --model deepseek-v4-pro \
  --max-steps 30

# 4. 跑后续 stage
OPENAI_BASE_URL=$OPENAI_BASE_URL \
OPENAI_API_KEY=$OPENAI_API_KEY \
POLYSKILL_OSS_API_BASE=$OPENAI_BASE_URL \
POLYSKILL_OSS_API_KEY=$OPENAI_API_KEY \
/home/hjy/miniconda3/bin/conda run -n polyskill-dev python scripts/local/run_miniwob_overnight_supervisor.py \
  --task-timeout-seconds 1200

# 5. 看最终结果
cat /home/hjy/PolySkill-WebArena-Shopping/results/miniwob_final_online_deepseek_pro_summary.json
```

## 18. 常见检查点

### 18.1 MiniWoB 页面连不上

检查 server 是否启动：

```bash
curl -I http://127.0.0.1:8081/miniwob/
```

### 18.2 API 调用失败导致 noop

打开 debug：

```bash
export POLYSKILL_DEBUG_LOG_DIR=/home/hjy/PolySkill-WebArena-Shopping/results/debug_logs
```

检查：

```text
fm_call_XXXX.json
executor_debug_XXXX.json
```

### 18.3 skill 生成了但下一题没用上

检查：

```text
polymorphic_skills.json 是否更新
induced_polymorphic_actions.py 是否更新
summary.json 中 action_file_before 是否非空
summary.json 中 skills_available_before 是否增加
executor prompt/action doc 是否出现该 skill
```

### 18.4 semantic action 报 `_normalize_role` NameError

说明 `custom_action.py` 的 semantic helper 注入补丁缺失。运行：

```bash
/home/hjy/miniconda3/bin/conda run -n polyskill-dev python -m pytest tests/agents/test_hsm_agent.py -q
```

应通过包含 helper 注入的测试。

## 19. 本文档与其他 notes 的关系

```text
full_polyskill_reproduction_and_patch_report.md
  当前主复现配置文件。第二个人优先看这个。

miniwob_polyskill_environment_config.md / .doc
  早期环境配置文档，内容更杂，包含一些失败分析。

setup_log.md
  原始追加日志，用来追溯操作历史，不建议作为复现主入口。

polymorphic_chain_patch_review.md
  链路补丁复盘，用来理解为什么要改代码。

overnight_83_skill_reuse_prompt_report.md
  83-task 中所有 skill 调用任务的 prompt/skill 报告。
```
