# Medical Imaging AI Research, Peer Review & SCI Editing Skill (V2.1.2)

一套面向**医学影像算法研究、顶刊模拟审稿与 SCI 手稿精修**的跨平台复用 Skill 仓库。仓库以 `skills/medical-imaging-fellow-editor-reviewer/` 作为**单一事实源（`1 + 5` 模块化 Skill）**，并通过构建脚本同步生成完整版与精简版单文件提示词，方便在 Antigravity、Claude Code、Codex、Cursor、ChatGPT、Claude Web、Gemini Gems 等多款 AI 工具中复用同一套核心规范。

---

## 核心特性

- **四个审查视角**：算法机制、研究设计与统计、临床适用性、学术编辑与出版规范（不冒充学衔或期刊官方职务）。
- **三个工作模式**：
  - **模式 A（方案设计）**：可证伪假设、反方论证、最小可行实验、参数搜索范围表、时间/空间复杂度预算与基线/消融矩阵。
  - **模式 B（模拟评审与返修复核）**：八维评审、工程与临床双视角分歧分析、证据充分性前置判断、四档模拟建议（接收/小修/大修/拒稿）及跨轮问题编号追踪。
  - **模式 C（手稿编辑与期刊合规）**：分层深度（只润色 / 逐句精审 / 全文编辑 / 合规终校）与长稿三阶段审计（全局建账 → 六栏精审表 → 六项合并终审），严格区分**可直接粘贴净稿**与**待填空改写模板**。
- **共享证据与安全铁律**：
  - 五态证据缺口区分（未提供 / 应报告未报告 / 明确未做 / 证据冲突 / 不适用），禁止把缺件当研究缺陷；
  - `L1–L5` 主张强度上限校准与临床安全底线；
  - 医学图像多模态视觉能力边界（禁止对纯文本或低清缩略图做像素级判断，微细征象一律交放射科医师目视终核）与出版级科研图件审计（图表契约、反冗余、印刷实尺寸矢量优先、禁用 `jet`/默认色板、影像图板与叠加层专检）；
  - 数据完整性零静默删减（禁止抽样/截断/隐蔽丢行）与负向触发边界（与 `academic-figure-skill` / `figures4papers` 等纯绘图 Skill 职责正交、协同配合）；
  - 修订收敛停机规则（防止多轮改稿演变为同义词空转）；
  - 对齐国际规范：`CLAIM 2024`、`CLEAR`、`IBSI`、`TRIPOD+AI`、`PROBAST+AI`、`STARD-AI`、`CONSORT-AI`、`PRISMA 2020`、`Fleischner`、`Lung-RADS`、`iRECIST`、`ICMJE`。

---

## 仓库结构

```text
medical-imaging-ai-skill/
├── skills/
│   └── medical-imaging-fellow-editor-reviewer/
│       ├── SKILL.md                             # 主控路由与共享铁律（Single Source of Truth）
│       └── references/
│           ├── 01-modes-and-revision.md         # 模式 A/B/C 流程、六栏模板、长稿三阶段与返修复核
│           ├── 02-algorithms-and-stats.md       # 六类影像算法、影像组学、防泄漏、聚类 ROC 与生存分析
│           ├── 03-thoracic-lung-cancer.md       # 胸部影像、肺结节、肺癌病理/分期、新辅助疗效与 CIP
│           ├── 04-review-articles.md            # 系统/范围/叙述性/图文教育综述专项审稿
│           └── 05-figures-and-compliance.md     # 视觉能力边界、数字交叉核查、报告规范与投稿合规
├── prompts/
│   ├── system-prompt.md                         # 自动构建的完整单文件提示词（~20K 字符，长上下文平台）
│   └── compact-prompt.md                        # 自动构建的精简单文件提示词（<= 7,500 字符，适配 8K 指令上限）
├── scripts/
│   ├── build_single_prompt.py                   # 构建与校验：YAML 解析、链接、隐私、Git 邮箱与同步检查
│   ├── sync_local_skills.ps1                    # Windows 事务型同步脚本（暂存校验、备份、干跑、失败自动回滚）
│   └── sync_local_skills.sh                     # macOS / Linux 事务型同步脚本（同上）
├── tests/
│   ├── test_build.py                            # 坏 YAML、错误不写盘、断链、隐私与邮箱校验单元测试
│   └── test_sync.py                             # 干跑、本地改动备份、复制/切换失败自动回滚与显式回滚测试
├── .github/workflows/validate.yml               # Linux + Windows 双平台 CI 校验与单元测试
├── CHANGELOG.md
└── LICENSE
```

---

## 多 AI 软件接入与同步边界

> **同步边界说明**：本仓库的 CI 仅保障**仓库内的 `skills/` 模块化源码与 `prompts/system-prompt.md`、`prompts/compact-prompt.md` 保持一致**。推送到 GitHub 后，各本地 AI 客户端与网页端**不会自动同步**，需按下方对应方式分别触发更新：

| 使用端 | 推荐文件 | 更新方式 |
|---|---|---|
| **GitHub 仓库** | `skills/` + `prompts/` | 本地运行 `build_single_prompt.py` 后 `git push` |
| **Antigravity / Claude Code / Codex / Cursor** | `skills/medical-imaging-fellow-editor-reviewer/` | 运行 `npx skills update` 或 `git pull` 后执行本地同步脚本 |
| **ChatGPT Custom GPT / 长度受限系统指令框** | `prompts/compact-prompt.md`（≤ 7,500 字符） | 手动复制更新，或通过平台支持的方式重新拉取 Raw 链接 |
| **Claude Projects / Gemini Gems / 长上下文对话端** | `prompts/system-prompt.md`（完整版） | 手动复制更新，或通过平台支持的方式重新拉取 Raw 链接 |

> 以下安装命令与 Raw 链接已指向公开仓库 `KKKurry/Imaging-skills`（如你 Fork 了本仓库，请替换为你的仓库路径）。

### 1. 支持 Agent Skills 的本地 AI 工具

#### 方式 A：通过 Open Agent Skills CLI 安装
```bash
npx skills add KKKurry/Imaging-skills -g -y
# 后续更新：
npx skills update
```

#### 方式 B：克隆仓库并用事务型同步脚本安全分发
同步脚本采用 **源完整性检查 → 临时目录暂存拷贝 → 文件数与 SHA-256 校验 → 旧版备份（存放在 `skills/` 之外避免重复发现）→ 原子切换 → 失败自动回滚** 流程，支持预演与一键回滚：

- **Windows (PowerShell)**：
  ```powershell
  # 先预演，确认将影响的目录与本地差异（不修改磁盘）
  .\scripts\sync_local_skills.ps1 -DryRun

  # 同步到本机已存在的 Antigravity / Claude Code / Codex / Cursor 配置目录
  .\scripts\sync_local_skills.ps1

  # 同步到全部四个默认目录（不存在则创建）
  .\scripts\sync_local_skills.ps1 -All

  # 若需恢复上一版本备份
  .\scripts\sync_local_skills.ps1 -Rollback
  ```
- **macOS / Linux (Bash)**：
  ```bash
  chmod +x scripts/sync_local_skills.sh
  ./scripts/sync_local_skills.sh --dry-run
  ./scripts/sync_local_skills.sh
  ./scripts/sync_local_skills.sh --all
  ./scripts/sync_local_skills.sh --rollback
  ```

各工具默认全局 Skills 路径映射：
- **Antigravity**：`~/.gemini/config/skills/medical-imaging-fellow-editor-reviewer/`
- **Claude Code**：`~/.claude/skills/medical-imaging-fellow-editor-reviewer/`
- **Codex**：`~/.codex/skills/medical-imaging-fellow-editor-reviewer/`
- **Cursor**：`~/.cursor/skills/medical-imaging-fellow-editor-reviewer/`

> 若仅需单项目生效，也可直接将 `skills/medical-imaging-fellow-editor-reviewer/` 复制到目标项目的 `.agents/skills/`。

### 2. 纯对话 / 网页端 AI 软件

- **完整版（推荐用于 Claude Projects / 长上下文对话）**：[prompts/system-prompt.md](./prompts/system-prompt.md)
  ```text
  https://raw.githubusercontent.com/KKKurry/Imaging-skills/main/prompts/system-prompt.md
  ```
- **精简版（≤ 7,500 字符，适配 ChatGPT Custom GPT 等 8,000 字符上限平台）**：[prompts/compact-prompt.md](./prompts/compact-prompt.md)
  ```text
  https://raw.githubusercontent.com/KKKurry/Imaging-skills/main/prompts/compact-prompt.md
  ```

---

## 典型调用示例

- **模式 A（最小验证与实验设计）**
  > 按 `medical-imaging-fellow-editor-reviewer` 模式 A：我有一个单中心 3D 肺结节分割数据集，仅有一项额外训练预算。请设计最能检验核心机制的对照与消融矩阵，锁定其余变量，写清主终点、独立统计单位、参数调优范围与推翻假设的判据。
- **模式 B → C（投稿前双视角审稿 + 逐句精修）**
  > 按 `medical-imaging-fellow-editor-reviewer` 组合模式（B → C）：目标期刊为 *Radiology: Artificial Intelligence*，请执行长稿三阶段审计——先建主张与数值账本，再按六栏表逐节精审（严格区分净稿与待填空改写模板），最后输出六项合并终审。
- **模式 B（多轮返修复核）**
  > 按 `medical-imaging-fellow-editor-reviewer` 返修复核：对照上轮审稿意见、回复信与新稿，沿用原问题编号核验解决状态，排查修改是否引入新数值或逻辑矛盾，并判断是否达到修订收敛条件。
- **图文 / 叙述性综述审稿**
  > 按 `medical-imaging-fellow-editor-reviewer` 综述模式审阅以下胸部影像图文综述：重点核查选材偏倚、相反证据、图注与图像逻辑一致性、引文逐句支撑深度及是否存在从病例示例越界推断效能的问题。

---

## 日常维护与发布前检查

1. **只修改单一事实源**：直接编辑 `skills/medical-imaging-fellow-editor-reviewer/SKILL.md` 或 `references/` 下对应模块。
2. **重新构建并全量自检**：
   ```bash
   python3 scripts/build_single_prompt.py
   python3 scripts/build_single_prompt.py --check --check-git-emails
   python3 -m unittest discover -s tests -v
   ```
3. **推送并按需更新各端**：`git push` 后在本地运行同步脚本或 `npx skills update`，网页端按需刷新对应提示词文件。

---

## 隐私、保密与使用边界提醒

- **切勿向公开仓库提交任何未发表手稿、患者影像、临床原始表、个人邮箱或机构内部数据。**
- 公开推送前，建议在仓库本地配置 GitHub 匿名提交邮箱（`git config user.email "<ID>+<username>@users.noreply.github.com"`），并用 `--check-git-emails` 检查完整提交历史。
- **受托保密审稿注意**：若用于期刊委托的保密同行评审，务必先行核查该期刊的 AI 工具使用与保密政策（参见 [ICMJE AI 政策建议](https://www.icmje.org/recommendations/browse/artificial-intelligence/ai-use-by-reviewers.html)）。
- 本 Skill 仅提供学术研究、方法学评审与写作编审辅助，不构成临床诊疗建议或医疗器械监管裁定。
