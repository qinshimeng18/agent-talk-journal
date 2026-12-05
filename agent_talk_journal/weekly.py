#!/usr/bin/env python3
"""每周自动刷新（launchd/cron 触发，同一个 ISO 周只成功跑一次：哪天开机哪天跑）。

步骤：
1. 全量重建原始稿件、周/月统计、CSV、总结.md 统计段
2. 已结束、但「观察与发现」还是占位的周（最多 3 周）和月（最多 1 个），交给 Agent 写观察
3. 重新生成 汇总.html 和 分享长图
4. macOS 上弹系统通知

手动：python3 journal.py weekly [--force] [--no-ai]
调用哪个 Agent、调用前要不要做检查（如代理是否可用），在 journal.json 的 ai 段配置；默认 `claude -p`。
"""
import argparse
import datetime as dt
import glob
import json
import os
import re
import subprocess
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import collect  # noqa: E402
import build_html  # noqa: E402
from config import CONF, load_hook  # noqa: E402

ROOT = collect.ROOT
STATE = os.path.join(ROOT, '.state', 'last_week')
LOG = os.path.join(ROOT, 'logs', 'weekly.log')
PLACEHOLDER = '（待写'
PARTIAL = '<!-- 未完待续 -->'  # 周/月没结束时写的观察，结束后重写
MAX_WEEKS, MAX_MONTHS = 3, 1


def log(msg):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    line = f'[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}'
    print(line)
    with open(LOG, 'a', encoding='utf-8') as fh:
        fh.write(line + '\n')


def notify(msg):
    if sys.platform == 'darwin':
        subprocess.run(['osascript', '-e', f'display notification "{msg}" with title "agent-talk-journal"'],
                       capture_output=True)


def iso_week(d):
    y, w, _ = d.isocalendar()
    return f'{y}-W{w:02d}'


PROMPT = """你在帮{name}整理本人在各个 Agent（Claude Code、Codex 等）里的提问档案。下面是 {span} 亲手发出的全部提问（JSON 每行一条，text 已截断、已脱敏）。

请写这段时间的「观察与发现」，直接输出 Markdown 正文（不要标题、不要前言）：
{shape}

要求：简体中文、大白话、具体（可以写「连续三天在追 XX 问题」），别写空话。
隐私：不写任何人的姓名、手机号、客户名、用户 ID，同事一律写「同事」；不写任何密钥口令；引用原话只引不含敏感信息的短句。

参考：他已有的习惯总结（新发现的习惯可以点出来，已有的不用重复）：
{habits}

提问数据：
{data}
"""

WEEK_SHAPE = '- 3–6 条短要点：这周主要在忙什么、反复出现的诉求、提问方式的特点或变化、有意思的发现。'
MONTH_SHAPE = ('- 10–20 行：主线工作（按项目/主题）、反复出现的诉求、提问方式的特点或变化、有意思的发现；\n'
               '- 最后单列一小节「可补进习惯文档的点」，没有就写「无」。')


AI = CONF.get('ai', {})
HABITS_FILE = CONF.get('habits_file', '我的提问习惯.md')


def ask(span, shape, rows):
    data = '\n'.join(json.dumps({'ts': r['ts'][5:16], 'agent': r['agent'].split('（')[0], 'proj': r['project'],
                                 'text': re.sub(r'\s+', ' ', r['text'])[:300]}, ensure_ascii=False)
                     for r in rows if collect.kind_of(r['text']) != '命令')
    habits_path = os.path.join(ROOT, HABITS_FILE)
    habits = open(habits_path, encoding='utf-8').read()[:6000] if os.path.exists(habits_path) else '（暂无）'
    prompt = PROMPT.format(name=CONF.get('name', '用户'), span=span, shape=shape, habits=habits, data=data[:150000])
    cmd = [os.path.expanduser(x) for x in AI.get('command', ['claude', '-p', '--output-format', 'json'])]
    env_hook = load_hook(AI.get('env_hook'))
    env = env_hook() if env_hook else None
    res = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=1200,
                         cwd=os.path.expanduser('~'), env=env)
    try:
        obj = json.loads(res.stdout)
        text = (obj.get('result') or '').strip()
        if obj.get('is_error'):
            text = ''
    except ValueError:  # 非 JSON 输出的命令（如 codex exec）直接取标准输出
        text = res.stdout.strip()
    if not text:
        raise RuntimeError(f'Agent 没有返回内容：{(res.stderr or res.stdout)[-200:]}')
    return text


def fill(path, text):
    content = open(path, encoding='utf-8').read()
    head = content[:content.index('<!-- AUTO:END -->') + len('<!-- AUTO:END -->')]
    stamp = f'\n\n## 观察与发现\n\n{text}\n\n<sub>由 weekly.py 于 {dt.date.today()} 自动生成</sub>\n'
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(head + stamp)


def _needs(path):
    text = open(path, encoding='utf-8').read()
    return PLACEHOLDER in text or PARTIAL in text


def pending(rs, today):
    weeks, months = {}, {}
    for r in rs:
        d = dt.date.fromisoformat(r['ts'][:10])
        weeks.setdefault(iso_week(d), []).append(r)
        months.setdefault(r['ts'][:7], []).append(r)
    todo = []
    for wk in sorted(weeks, reverse=True):
        y, w = wk.split('-W')
        sunday = dt.date.fromisocalendar(int(y), int(w), 7)
        path = os.path.join(collect.WEEK_DIR, f'{wk}.md')
        if sunday < today and os.path.exists(path) and _needs(path):
            todo.append(('week', wk, path, weeks[wk]))
    todo = todo[:MAX_WEEKS]
    mtodo = []
    for m in sorted(months, reverse=True):
        path = os.path.join(collect.MONTH_DIR, f'{m}.md')
        if m < today.strftime('%Y-%m') and os.path.exists(path) and _needs(path):
            mtodo.append(('month', m, path, months[m]))
    return todo + mtodo[:MAX_MONTHS]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--force', action='store_true', help='本周已跑过也再跑')
    ap.add_argument('--no-ai', action='store_true', help='只刷新统计和 HTML，不调 Claude')
    args = ap.parse_args()
    today = dt.date.today()
    week = iso_week(today)
    if not args.force and os.path.exists(STATE) and open(STATE).read().strip() == week:
        log(f'{week} 已跑过，跳过')
        return

    log('开始：重建原始稿件与统计')
    sys.argv = [sys.argv[0]]
    collect.main()

    notes = []
    if not args.no_ai:
        rs = []
        for f in sorted(glob.glob(os.path.join(collect.RAW_DIR, '*.jsonl'))):
            rs += [json.loads(line) for line in open(f, encoding='utf-8')]
        todo = pending(rs, today)
        if todo:
            try:
                check = load_hook(AI.get('pre_check'))
                ok, why = check() if check else (True, '未配置调用前检查')
            except Exception as e:
                ok, why = False, f'调用前检查出错：{e}'
            log(f'调用前检查：{"通过" if ok else "未通过"}（{why}）')
            if ok:
                for kind, key, path, rows in todo:
                    try:
                        shape = WEEK_SHAPE if kind == 'week' else MONTH_SHAPE
                        fill(path, ask(key, shape, rows))
                        notes.append(key)
                        log(f'已写观察：{key}')
                    except Exception as e:
                        log(f'写 {key} 失败：{e}')
            else:
                notes.append('调用前检查未通过，观察未写')

    build_html.main()
    try:
        import build_share
        build_share.main()
    except Exception as e:
        log(f'分享长图生成失败：{e}')
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, 'w') as fh:
        fh.write(week)
    msg = '统计和汇总页已刷新' + (f'；观察：{"、".join(notes)}' if notes else '')
    log('完成：' + msg)
    notify(msg)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        log('失败：' + traceback.format_exc())
        notify('每周刷新失败，看 logs/weekly.log')
        raise
