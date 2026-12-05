#!/usr/bin/env python3
"""生成一份假数据，用来预览页面效果（不读取你的任何真实记录）。

    python3 examples/make_demo.py /tmp/atj-demo
    AGENT_JOURNAL_DIR=/tmp/atj-demo python3 journal.py page
    AGENT_JOURNAL_DIR=/tmp/atj-demo python3 journal.py share
"""
import datetime as dt
import json
import os
import random
import shutil
import sys

LINES = [
    '不要改线上配置，先给我方案', '给我结论，简单点', '为什么会这样？根因是什么', '继续', '你自己测一下再告诉我',
    '1、先排查日志 2、给出修复方案 3、写个回归测试', '说人话，我没看懂', '写进记忆，下次别再犯', '你觉得呢？有没有更好的办法',
    '先对齐一下目标再动手', '马上处理，十分钟内给我结果', '让另一个 Agent 审一遍', '做完通知我', '把这个流程沉淀成 SOP',
    '别过度设计，就行了', '这个报错是怎么回事？', '能不能再快一点？', '还有别的方案吗？', '看实测效果，不要推断', '并行派给两个子 agent 去做', '这个方案合理吗？对比一下', '/usage', '/compact',
]
AGENTS = ['Claude Code'] * 8 + ['Codex（Codex Desktop）'] * 2 + ['Antigravity']
PROJECTS = ['webapp', 'data-pipeline', 'blog', 'infra', 'notes']


def main(out):
    random.seed(42)
    raw = os.path.join(out, '原始稿件')
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(raw)
    start = dt.datetime(2026, 1, 5)
    rows = []
    for day in range(330):
        d = start + dt.timedelta(days=day)
        if random.random() < 0.25:
            continue
        n = random.randint(3, 40)
        session = f'demo-{day}'
        for _ in range(n):
            hour = random.choice([10, 11, 14, 15, 16, 17, 20, 21, 22, 23, 0, 1, 1, 2])
            t = d.replace(hour=hour, minute=random.randint(0, 59)) + (dt.timedelta(days=1) if hour < 5 else dt.timedelta())
            rows.append({'ts': t.strftime('%Y-%m-%d %H:%M:%S'), 'agent': random.choice(AGENTS),
                         'project': random.choice(PROJECTS), 'session': session, 'text': random.choice(LINES)})
    rows.sort(key=lambda r: r['ts'])
    by_month = {}
    for r in rows:
        by_month.setdefault(r['ts'][:7], []).append(r)
    for m, items in by_month.items():
        with open(os.path.join(raw, f'{m}.jsonl'), 'w', encoding='utf-8') as fh:
            fh.writelines(json.dumps(r, ensure_ascii=False) + '\n' for r in items)
    shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'journal.example.json'),
                os.path.join(out, 'journal.json'))
    print(f'已生成 {len(rows)} 条假数据 → {out}')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '/tmp/atj-demo')
