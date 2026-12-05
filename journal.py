#!/usr/bin/env python3
"""agent-talk-journal 统一入口。

    python3 journal.py all                # 抽取 + 统计 + 汇总页 + 分享图（最常用）
    python3 journal.py collect [--since YYYY-MM-DD]
    python3 journal.py page               # 只重建 汇总.html
    python3 journal.py share              # 只重建 分享.html / 分享.png
    python3 journal.py weekly [--force] [--no-ai]   # 每周任务：统计 + 让 Agent 写观察 + 页面
    python3 journal.py export-words <目录>  # 导出聚合数据，交给 Agent 挑词云和分享卡（不含原文）

数据目录：环境变量 AGENT_JOURNAL_DIR，默认 ~/AgentTalkJournal。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'agent_talk_journal'))


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ('-h', '--help'):
        print(__doc__)
        return
    cmd, rest = sys.argv[1], sys.argv[2:]
    sys.argv = [sys.argv[0]] + rest
    if cmd in ('collect', 'all'):
        import collect
        collect.main()
    if cmd in ('page', 'all'):
        import build_html
        build_html.main()
    if cmd in ('share', 'all'):
        import build_share
        build_share.main()
    if cmd == 'weekly':
        import weekly
        weekly.main()
    if cmd == 'export-words':
        import words
        out = rest[0] if rest else 'journal-words'
        print('已导出到', words.export(out))
    if cmd not in ('collect', 'page', 'share', 'all', 'weekly', 'export-words'):
        print(f'未知命令 {cmd}\n{__doc__}')
        sys.exit(1)


if __name__ == '__main__':
    main()
