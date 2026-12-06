# agent-talk-journal

**把你在各个 Agent 里说过的话，变成一份周报、月报和年报。**

Collect every prompt you typed into Claude Code / Codex / Antigravity on your Mac, then build weekly & monthly journals, an Apple-keynote-style yearly page, and a shareable long image — all locally.

<p>
<img src="docs/demo-page.png" width="560" alt="汇总页（演示数据）">
<img src="docs/demo-share.png" width="230" alt="分享长图（演示数据）">
</p>

<sub>截图用的是 <code>examples/make_demo.py</code> 生成的假数据。</sub>

## 它做什么

1. **收集原始稿件**：从本机各 Agent 的本地记录里，只抽出**你亲手发出的提问**。Agent 之间互相派的活不算。按月存成 `原始稿件/YYYY-MM.jsonl`，密钥、手机号、银行卡号等会自动打码。
2. **周/月统计**：每周、每月各生成一份 Markdown，包括条数、长短分布、时段、星期、目录、会话，以及「这周每天说了什么」（每条截前 80 字）。另有两份 CSV，方便自己用 Excel 或 pandas 分析。
3. **观察与发现**：每周自动让你的 Agent 读一遍刚结束那周的提问，写几条观察：在忙什么、反复出现的诉求、提问方式的变化。
4. **汇总页**（`汇总.html`）：黑底配彩色渐变大字，像发布会上的芯片规格页。包含 24 小时、星期、月份分布，各 Agent 占比，沟通词云，以及你自己写的阶段和解读。
5. **分享长图**（`分享.png`）：宽 1080 的竖版长图，可以直接发朋友圈，不含任何对话原文。
6. **提问习惯**：提供提示词模板，让 Agent 从全部提问里总结出你的习惯和常提要求（`我的提问习惯.md`）。以后新开的 Agent 读这份文件，就知道你喜欢怎么协作。

## 支持哪些 Agent

| Agent | 读取位置 | 收录口径 |
|---|---|---|
| Claude Code | `~/.claude/history.jsonl` | 只记交互输入，不受 30 天会话清理影响。`claude -p` 派的活不在里面 |
| Claude Code（补录） | `~/.claude/projects/*/*.jsonl` | history 偶尔漏记（实测约 2%），每次运行从 30 天内的会话里补，补录文件只增不删 |
| Codex | `~/.codex/sessions/`、`~/.codex/archived_sessions/` | 只收桌面版和 TUI；`codex exec`（别的 Agent 派的活）跳过 |
| Antigravity / IDE | `~/.gemini/antigravity{,-ide}/conversations/*.db` | SQLite + protobuf，`step_type=14` 是用户输入 |

只读这些目录，不会改动。欢迎提 PR 接入更多 Agent。

## 快速开始

```bash
git clone https://github.com/qinshimeng18/agent-talk-journal.git ~/agent-talk-journal
cd ~/agent-talk-journal
python3 journal.py all            # 数据默认写到 ~/AgentTalkJournal，可用 AGENT_JOURNAL_DIR 改
open ~/AgentTalkJournal/汇总.html
```

- 不需要安装任何依赖，Python 3.8+ 就行。
- 想生成分享长图的 PNG，需要 Pillow 和 Playwright 自带的 Chromium（`pip install pillow playwright && playwright install chromium`）。没有的话只生成 HTML。
- 想要「关键词候选」功能，需要装 `jieba`（`pip install jieba`）。

先用假数据看效果：

```bash
python3 examples/make_demo.py /tmp/atj-demo
AGENT_JOURNAL_DIR=/tmp/atj-demo python3 journal.py page
open /tmp/atj-demo/汇总.html
```

## 推荐流程：让你的 Agent 来分析你

| 步骤 | 做什么 | 用到 |
|---|---|---|
| 1 | `python3 journal.py all` 收集和统计 | — |
| 2 | 第一次建档时补写历史周/月观察。量大就按月份分给几个 Agent 并行 | `prompts/backfill-observations.md` |
| 3 | 把各 Agent 交回的素材合并成 `我的提问习惯.md`、`总结.md`，以及汇总页的阶段和解读 | `prompts/habits-and-summary.md` |
| 4 | `python3 journal.py export-words <目录>` 导出聚合数据（不含原文），交给另一个 Agent 挑词云和分享卡，结果写进 `journal.json` | `prompts/share-curation.md` |
| 5 | 安装每周自动任务，之后每周末自动更新统计、观察、汇总页和分享图 | `launchd/install-macos.sh` |

第 4 步换一个 Agent 做（比如审美好的那个），拿到的就是独立视角。

## 每周自动运行（macOS）

```bash
bash launchd/install-macos.sh ~/AgentTalkJournal
```

- 周六、周日凌晨 2:00 各触发一次，同一周只成功跑一次：哪天开着电脑就哪天跑。合盖睡眠时错过的会在唤醒后补跑，关机则跳过。
- ⚠️ macOS 不允许后台任务读写 `~/Desktop`、`~/Documents`、`~/Downloads`。仓库和数据目录都要放在这几个目录之外，想在桌面看到就建软链。
- 让 Agent 写观察时默认执行 `claude -p`。可以在 `journal.json` 的 `ai` 段换成别的命令，还可以加一个调用前检查，例如确认代理可用再调用。
- Linux 用 cron：`0 2 * * 6,0 AGENT_JOURNAL_DIR=~/AgentTalkJournal python3 ~/agent-talk-journal/journal.py weekly`

## 数据目录结构

```
~/AgentTalkJournal/
├── journal.json          你的个人配置（可选，见 examples/journal.example.json）
├── 原始稿件/YYYY-MM.jsonl  每条提问一行；补录/ 子目录只增不删
├── 周汇总/YYYY-Www.md     自动统计 + 观察与发现
├── 月汇总/YYYY-MM.md
├── 总结.md                全时段统计 + 你的解读
├── 统计/提问明细.csv、每日.csv
├── 汇总.html、分享.html、分享.png
└── logs/、.state/
```

周/月汇总里 `<!-- AUTO:BEGIN -->` 到 `<!-- AUTO:END -->` 之间由脚本覆盖，之后的「观察与发现」是你或 Agent 写的，重跑不会被冲掉。

## 配置

所有个人内容都在 `<数据目录>/journal.json`，代码里不带任何个人信息。完整示例见 [`examples/journal.example.json`](examples/journal.example.json)。

| 字段 | 作用 |
|---|---|
| `since` | 只统计这个时间之后的提问，例如 `"2026"` |
| `project_roots` | 把会话目录归到项目时要去掉的前缀，例如 `["~/code/"]` |
| `ai.command` / `ai.pre_check` / `ai.env_hook` | 每周写观察时调用哪个 Agent、调用前检查什么、用什么环境变量 |
| `phrases` | 追加你自己的口头禅：说法 → 正则 |
| `page.text` / `page.stages` / `page.highlights` / `page.differences` | 汇总页的标题、阶段和解读卡片 |
| `page.counts` | 自定义计数：名字 → 正则，文案里用 `{c[名字]}` 引用 |
| `share.text` / `share.words` / `share.cards` | 分享长图开头的「年度报告」大标题（`report_title`）、个人标题、身份句、话题标签（`hashtags`）、词云词表和数据卡 |

文案里可以写 `{统计字段}`，每周会自动更新。常用的有：`{total_fmt}`、`{days}`、`{sessions}`、`{streak}`、`{typed_wan}`、`{santi_fmt}`、`{peak_fmt}`、`{peak_hour_n}`、`{late_pct}`、`{question_pct}`、`{first_median}`、`{last_median}`、`{busiest_day}`、`{busiest_n}`、`{longest_session}`、`{median_len}`、`{top_cmd}`、`{top_word}`、`{month_len[2026-06]}`、`{phrases[不要]}`、`{c[自定义]}`。

## 隐私

- 全部在本机运行，不上传任何东西。只有每周写观察那一步，会把那一周的提问（截断、已打码）发给你自己配置的 Agent，和你平时跟它对话走的是同一条通道。
- 打码基于正则，只是兜底，不保证 100%。数据目录里有原文，**不要把数据目录提交到公开仓库**。
- 分享长图和 `export-words` 导出的只有聚合数字和词表，不含原文。发出去之前还是自己看一眼。

## License

MIT
