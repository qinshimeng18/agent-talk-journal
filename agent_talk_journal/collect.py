#!/usr/bin/env python3
"""从本机各 Agent 的本地记录里抽出「我亲手发出的提问」，按月落盘，并生成周/月统计。

用法：
    python3 -m agent_talk_journal.collect            # 全量重建原始稿件 + 刷新所有周/月汇总的自动统计段
    python3 -m agent_talk_journal.collect --since 2026-11-01   # 只刷新这天之后涉及的周/月汇总

只读各 Agent 的数据目录，不改它们。周/月汇总里 <!-- AUTO:BEGIN --> 到 <!-- AUTO:END -->
之间由脚本覆盖，其余部分（观察与发现）手写或由 AI 写，重跑不会被冲掉。
"""
import argparse
import collections
import datetime as dt
import glob
import hashlib
import json
import os
import re
import sqlite3

import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import CONF, HOME, MONTH_DIR, RAW_DIR, ROOT, STAT_DIR, WEEK_DIR  # noqa: E402,F401

# ---------- 脱敏 ----------
SECRET_PATTERNS = [
    (re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----', re.S), '<私钥已打码>'),
    (re.compile(r'sk-[A-Za-z0-9_\-]{16,}'), 'sk-***'),
    (re.compile(r'gh[pousr]_[A-Za-z0-9]{20,}'), 'gh*_***'),
    (re.compile(r'AKID[A-Za-z0-9]{16,}'), 'AKID***'),
    (re.compile(r'\b(?:tskey|hskey)-[A-Za-z0-9\-_]+'), '<key已打码>'),
    (re.compile(r'(?i)(--?(?:auth-?key|authkey|key|token|password|passwd|secret)[ =])\S+'), r'\1***'),
    (re.compile(r'(?i)(bearer\s+)[A-Za-z0-9._\-]{16,}'), r'\1***'),
    # URL 参数里的 key/token（企微 webhook ?key= 等）
    (re.compile(r'(?i)([?&](?:key|token|access_token|secret|sign|signature|ak|sk)=)[^&\s]+'), r'\1***'),
    # 32 位及以上十六进制串（AppSecret、Cloudflare Global Key、各类 token）
    (re.compile(r'(?<![0-9A-Za-z])[0-9a-fA-F]{32,}(?![0-9A-Za-z])'), '<hex已打码>'),
    # URL 里的 user:pass@
    (re.compile(r'(://[^:/\s@]+:)[^@\s/]+@'), r'\1***@'),
    # 「密码 xxx」「口令是 xxx」「password: xxx」等，关键词后的一个值
    (re.compile(r'(?i)((?:password|passwd|pwd|passcode|secret|token|api[ _-]?key|global[ _-]?api[ _-]?key|app[ _-]?secret|secret[ _-]?key|secret[ _-]?id|access[ _-]?key(?:[ _-]?id)?|session[ _-]?id|auth[ _-]?key|webhook[ _-]?key|auth[ _-]?token|access[ _-]?token|wifi|wi-fi|密码|口令|密钥|秘钥|验证码|pin码)'
                r'["\'*]*\s*(?:是|为|:|：|=|\s)\s*["\'*]*)[^\s，。,;；、"\'*]+'), r'\1***'),
    # 银行卡 / 长卡号：15–19 位数字（允许空格或横线分组），只留后 4 位
    (re.compile(r'(?<![\d.])(?:\d[ -]?){14,18}\d(?![\d.])'),
     lambda m: '****' + re.sub(r'\D', '', m.group())[-4:]),
    # 身份证
    (re.compile(r'(?<!\d)\d{6}(?:19|20)\d{2}(?:0\d|1[0-2])\d{2}\d{3}[\dXx](?!\d)'), '<身份证已打码>'),
    # 手机号
    (re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)'), lambda m: m.group()[:3] + '****' + m.group()[-4:]),
    # 邮箱：只留首字母和域名
    (re.compile(r'\b([A-Za-z0-9])[A-Za-z0-9._%+\-]*@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})'), r'\1***@\2'),
    (re.compile(r'[A-Za-z0-9+=_\-]{40,}'), '<长串已打码>'),
]


def redact(text):
    for pat, rep in SECRET_PATTERNS:
        text = pat.sub(rep, text)
    return text


def project_of(path):
    """会话目录 → 项目名：去掉 journal.json 里 project_roots 的前缀后取第一级目录，否则取目录名。"""
    if not path:
        return ''
    path = path.replace(HOME, '~')
    if '/scratchpad' in path or path.startswith(('/private/tmp', '/tmp', '/private/var/folders')):
        return '(临时目录)'
    for prefix in CONF.get('project_roots', []):
        prefix = prefix.rstrip('/') + '/'
        if path.startswith(prefix):
            return path[len(prefix):].split('/')[0] or path
    return path.rstrip('/').split('/')[-1] or path


def rec(agent, ts, text, project='', session='', pasted=''):
    return {
        'ts': dt.datetime.fromtimestamp(ts).strftime('%Y-%m-%d %H:%M:%S'),
        'agent': agent,
        'project': project_of(project),
        'session': session,
        'text': redact(text.strip()),
        **({'pasted': redact(pasted.strip())[:4000]} if pasted.strip() else {}),
    }


# ---------- Claude Code：history.jsonl 只记交互式输入，claude -p 派活不在里面 ----------
def collect_claude():
    out = []
    path = os.path.join(HOME, '.claude/history.jsonl')
    if not os.path.exists(path):
        return out
    for line in open(path, encoding='utf-8', errors='ignore'):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        text = d.get('display') or ''
        pasted = []
        for v in (d.get('pastedContents') or {}).values():
            if isinstance(v, dict) and v.get('type') == 'text' and v.get('content'):
                pasted.append(v['content'])
        out.append(rec('Claude Code', d['timestamp'] / 1000, text, d.get('project', ''),
                       d.get('sessionId', ''), '\n---\n'.join(pasted)))
    return out


# ---------- Claude Code 补录：history.jsonl 偶尔漏记（实测约 2%，多为干活途中插入的消息、带附件的消息）。
# 完整会话 ~/.claude/projects/*/*.jsonl 只保留 30 天，所以每次运行把漏掉的人工输入追加进补录文件，只增不删。
SUPP_PATH = os.path.join(RAW_DIR, '补录', 'claude.jsonl')
_TAG_BLOCK = re.compile(r'<([a-z][\w-]*)[^>]*>.*?</\1>', re.S)


def _norm(t):
    return re.sub(r'\s+', '', t)[:40]


def collect_claude_supplement(history_recs):
    known = set()
    sessions = set()
    for r in history_recs:
        sessions.add(r['session'])
        known.add(_norm(r['text']))
        for part in r.get('pasted', '').split('\n---\n'):
            known.add(_norm(part))
    saved = []
    if os.path.exists(SUPP_PATH):
        saved = [json.loads(line) for line in open(SUPP_PATH, encoding='utf-8')]
    seen = {(r['session'], r['ts'], _norm(r['text'])) for r in saved}
    new = []
    for f in glob.glob(os.path.join(HOME, '.claude/projects/*/*.jsonl')):
        sid = os.path.basename(f)[:-6]
        if sid not in sessions:  # 不在 history 里的会话 = claude -p 派活，不收
            continue
        for line in open(f, encoding='utf-8', errors='ignore'):
            if '"type":"user"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get('isSidechain') or d.get('isMeta') or d.get('isCompactSummary'):
                continue
            c = d.get('message', {}).get('content')
            if isinstance(c, list):
                c = '\n'.join(x.get('text', '') for x in c if isinstance(x, dict) and x.get('type') == 'text')
            text = _TAG_BLOCK.sub('', c or '').strip()
            if not text or text.startswith(('<', '[Request interrupted', 'This session is being continued', 'Caveat:')):
                continue
            try:
                t = dt.datetime.fromisoformat(d['timestamp'].replace('Z', '+00:00')).astimezone().timestamp()
            except Exception:
                continue
            r = rec('Claude Code', t, text, d.get('cwd', ''), sid)
            key = (r['session'], r['ts'], _norm(r['text']))
            if _norm(r['text']) in known or key in seen:
                continue
            seen.add(key)
            new.append(r)
    if new:
        os.makedirs(os.path.dirname(SUPP_PATH), exist_ok=True)
        with open(SUPP_PATH, 'a', encoding='utf-8') as fh:
            for r in new:
                fh.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(f'collect_claude_supplement: 本次新补 {len(new)} 条，累计 {len(saved) + len(new)} 条')
    return saved + new


# ---------- Codex：只收桌面版/TUI 的会话，codex exec（被别的 Agent 派活）跳过 ----------
CODEX_SKIP_PREFIX = ('<environment_context>', '# AGENTS.md instructions', '<user_instructions>',
                     '<INSTRUCTIONS>', '<turn_aborted>', '<subagent', '<user_shell_command>')


def collect_codex():
    out = []
    files = glob.glob(os.path.join(HOME, '.codex/sessions/*/*/*/*.jsonl')) + \
        glob.glob(os.path.join(HOME, '.codex/archived_sessions/*.jsonl'))
    for f in files:
        try:
            with open(f, encoding='utf-8', errors='ignore') as fh:
                first = json.loads(fh.readline())
        except ValueError:
            continue
        meta = first.get('payload', first)
        origin = meta.get('originator') or ''
        if origin == 'codex_exec':
            continue
        cwd, sid = meta.get('cwd', ''), meta.get('id', '')
        start_ts = meta.get('timestamp') or first.get('timestamp')
        for line in open(f, encoding='utf-8', errors='ignore'):
            if '"user"' not in line:
                continue
            d = json.loads(line)
            p = d.get('payload', d)
            if p.get('type') != 'message' or p.get('role') != 'user':
                continue
            texts = [c.get('text', '') for c in p.get('content', []) if isinstance(c, dict)]
            texts = [t for t in texts if t.strip() and not t.lstrip().startswith(CODEX_SKIP_PREFIX)]
            if not texts:
                continue
            ts = d.get('timestamp') or start_ts
            try:
                t = dt.datetime.fromisoformat(ts.replace('Z', '+00:00')).astimezone().timestamp()
            except Exception:
                t = os.path.getmtime(f)
            out.append(rec(f'Codex（{origin or "旧版"}）', t, '\n'.join(texts), cwd, sid))
    return out


# ---------- agy / Antigravity：SQLite 里存 protobuf，step_type=14 是用户输入 ----------
def _varint(b, i):
    r = s = 0
    while True:
        x = b[i]
        i += 1
        r |= (x & 0x7f) << s
        s += 7
        if x < 0x80:
            return r, i


def _walk(b, depth=0, strs=None, ints=None):
    strs = [] if strs is None else strs
    ints = [] if ints is None else ints
    i = 0
    try:
        while i < len(b):
            k, i = _varint(b, i)
            wt = k & 7
            if wt == 0:
                v, i = _varint(b, i)
                ints.append(v)
            elif wt == 1:
                i += 8
            elif wt == 5:
                i += 4
            elif wt == 2:
                n, i = _varint(b, i)
                seg = b[i:i + n]
                i += n
                if depth < 8:
                    _walk(seg, depth + 1, strs, ints)
                try:
                    t = seg.decode('utf-8')
                    if t and all(c.isprintable() or c in '\n\t' for c in t):
                        strs.append(t)
                except UnicodeDecodeError:
                    pass
            else:
                break
    except IndexError:
        pass
    return strs, ints


def collect_agy():
    out = []
    for f in glob.glob(os.path.join(HOME, '.gemini/antigravity*/conversations/*.db')):
        kind = f.split('/')[-3]
        # agy CLI 基本都是 Claude 用 agy -p 派的活；Antigravity / IDE 图形界面才是本人输入
        agent = {'antigravity': 'Antigravity', 'antigravity-ide': 'Antigravity IDE'}.get(kind)
        if not agent:
            continue
        try:
            con = sqlite3.connect(f'file:{f}?mode=ro', uri=True)
            rows = con.execute('select metadata, step_payload from steps where step_type=14').fetchall()
        except sqlite3.Error:
            continue
        for meta, payload in rows:
            strs, _ = _walk(payload or b'')
            strs = [s for s in strs if len(s) > 1]
            if not strs:
                continue
            text = max(strs, key=len)
            _, ints = _walk(meta or b'')
            tss = [v for v in ints if 1.6e9 < v < 2.1e9]
            t = min(tss) if tss else os.path.getmtime(f)
            out.append(rec(agent, t, text, '', os.path.basename(f)[:-3]))
    return out


def collect_all():
    allr = []
    for fn in (collect_claude, collect_codex, collect_agy):
        rs = fn()
        print(f'{fn.__name__}: {len(rs)} 条')
        allr += rs
        if fn is collect_claude:
            allr += collect_claude_supplement(rs)
    seen, uniq = set(), []
    for r in sorted(allr, key=lambda r: r['ts']):
        key = hashlib.md5(f"{r['agent']}|{r['ts']}|{r['text']}".encode()).hexdigest()
        if key not in seen:
            seen.add(key)
            uniq.append(r)
    return uniq


# ---------- 统计 ----------
SHORT_REPLIES = re.compile(r'^(继续|好的?|ok|OK|可以|行|嗯|是的?|对|y|yes|go|开始|执行|同意|没问题)[。！!.]?$')


def kind_of(text):
    if re.match(r'^(/[a-z][\w:-]*|!)(\s|$)', text):
        return '命令'
    if SHORT_REPLIES.match(text.strip()):
        return '短回复'
    return '正文'


LEN_BUCKETS = [(10, '≤10 字'), (50, '11–50'), (200, '51–200'), (1000, '201–1000'), (10 ** 9, '>1000')]
WEEKDAYS = '一二三四五六日'


def chars(r):
    return len(r['text']) + len(r.get('pasted', ''))


def logical_day(r):
    """凌晨 5 点前的提问算前一天，便于看「一天从几点干到几点」。"""
    t = dt.datetime.strptime(r['ts'], '%Y-%m-%d %H:%M:%S') - dt.timedelta(hours=5)
    return t.strftime('%Y-%m-%d')


def median(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else 0


def bar(n, peak, width=30):
    return '█' * max(1, n * width // max(peak, 1))


def stats_block(rs, title, list_prompts):
    lines = [f'## 自动统计（{title}）', '']
    body = [r for r in rs if kind_of(r['text']) == '正文']
    lines.append(f'- 提问总数 **{len(rs)}**：正文 {len(body)}、短回复（继续/好）'
                 f'{sum(kind_of(r["text"]) == "短回复" for r in rs)}、斜杠/叹号命令 '
                 f'{sum(kind_of(r["text"]) == "命令" for r in rs)}')
    if body:
        lens = sorted(chars(r) for r in body)
        lines.append(f'- 正文长度（含粘贴）中位数 {median(lens)} 字，平均 {sum(lens) // len(lens)} 字，最长 {lens[-1]} 字；'
                     f'带粘贴内容的 {sum(1 for r in body if r.get("pasted"))} 条')
    sessions = collections.Counter(r['session'] for r in rs if r['session'])
    if sessions:
        lines.append(f'- 会话 {len(sessions)} 个，平均每个会话 {len(rs) / len(sessions):.1f} 问，'
                     f'最长一个会话 {sessions.most_common(1)[0][1]} 问')
    days = collections.Counter(logical_day(r) for r in rs)
    if days:
        lines.append(f'- 活跃 {len(days)} 天（凌晨 5 点前算前一天），日均 {len(rs) / len(days):.0f} 问，'
                     f'最忙 {days.most_common(1)[0][0]}（{days.most_common(1)[0][1]} 条）')
    hours = collections.Counter(int(r['ts'][11:13]) for r in rs)
    late = sum(v for h, v in hours.items() if h >= 23 or h < 5)
    lines.append(f'- 深夜（23:00–05:00）提问 {late} 条，占 {late * 100 // max(len(rs), 1)}%')

    lines += ['', '| Agent | 条数 | 长度中位数 |', '|---|---|---|']
    by_agent = collections.defaultdict(list)
    for r in body:
        by_agent[r['agent']].append(chars(r))
    for k, v in collections.Counter(r['agent'] for r in rs).most_common():
        lines.append(f'| {k} | {v} | {median(by_agent.get(k, []))} |')

    lines += ['', '| 目录/项目 | 条数 | 长度中位数 | 活跃天数 |', '|---|---|---|---|']
    by_proj = collections.defaultdict(list)
    for r in rs:
        by_proj[r['project'] or '(未知)'].append(r)
    for k, v in sorted(by_proj.items(), key=lambda kv: -len(kv[1]))[:12]:
        lines.append(f'| {k} | {len(v)} | {median([chars(r) for r in v if kind_of(r["text"]) == "正文"])} '
                     f'| {len({logical_day(r) for r in v})} |')

    if body:
        lb = collections.Counter(next(name for lim, name in LEN_BUCKETS if chars(r) <= lim) for r in body)
        peak = max(lb.values())
        lines += ['', '长短分布（正文）：', '```']
        for _, name in LEN_BUCKETS:
            if lb.get(name):
                lines.append(f'{name:>9} {bar(lb[name], peak)} {lb[name]}')
        lines.append('```')

    wd = collections.Counter(dt.date.fromisoformat(r['ts'][:10]).weekday() for r in rs)
    lines += ['', '按星期：' + '　'.join(f'周{WEEKDAYS[i]} {wd.get(i, 0)}' for i in range(7))]

    cmds = collections.Counter(r['text'].split()[0] for r in rs if kind_of(r['text']) == '命令' and r['text'].split())
    if cmds:
        lines += ['', '常用命令：' + '、'.join(f'`{k}`×{v}' for k, v in cmds.most_common(10))]
    lines += ['', '按小时分布：', '```']
    peak = max(hours.values()) if hours else 1
    for h in range(24):
        if hours.get(h):
            lines.append(f'{h:02d}时 {bar(hours[h], peak)} {hours[h]}')
    lines.append('```')
    if list_prompts:
        lines += ['', '### 这周说了什么（正文提问，每条截前 80 字）']
        by_day = collections.defaultdict(list)
        for r in rs:
            by_day[logical_day(r)].append(r)
        for day in sorted(by_day):
            items = by_day[day]
            b = [r for r in items if kind_of(r['text']) == '正文']
            lines += ['', f'**{day} 周{WEEKDAYS[dt.date.fromisoformat(day).weekday()]}**　{len(items)} 条，'
                          f'{items[0]["ts"][11:16]} → {items[-1]["ts"][11:16]}'
                          f'{"（次日）" if items[-1]["ts"][:10] != day else ""}，长度中位数 {median([chars(r) for r in b])}', '']
            for r in b:
                one = re.sub(r'\s+', ' ', r['text'])[:80]
                lines.append(f'- {r["ts"][11:16]} [{r["agent"].split("（")[0]}·{r["project"] or "-"}·{chars(r)}字] {one}')
    return '\n'.join(lines)


def trend_block(by_month):
    lines = ['', '### 按月趋势', '', '| 月份 | 提问数 | 活跃天数 | 日均 | 长度中位数 | 深夜占比 | Codex 占比 | 第一大项目 |',
             '|---|---|---|---|---|---|---|---|']
    for m in sorted(by_month):
        rs = by_month[m]
        days = {logical_day(r) for r in rs}
        late = sum(1 for r in rs if int(r['ts'][11:13]) >= 23 or int(r['ts'][11:13]) < 5)
        codex = sum(1 for r in rs if r['agent'].startswith('Codex'))
        top = collections.Counter(r['project'] or '(未知)' for r in rs).most_common(1)[0]
        lines.append(f'| {m} | {len(rs)} | {len(days)} | {len(rs) / len(days):.0f} '
                     f'| {median([chars(r) for r in rs if kind_of(r["text"]) == "正文"])} '
                     f'| {late * 100 // len(rs)}% | {codex * 100 // len(rs)}% | {top[0]}（{top[1]}） |')
    return '\n'.join(lines)


def write_csv(rs):
    import csv
    os.makedirs(STAT_DIR, exist_ok=True)
    with open(os.path.join(STAT_DIR, '提问明细.csv'), 'w', encoding='utf-8-sig', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['时间', '日期', '归属日(5点切)', '小时', '星期', 'Agent', '目录/项目', '类型', '正文字数', '粘贴字数', '总字数', '会话'])
        for r in rs:
            d = dt.date.fromisoformat(r['ts'][:10])
            w.writerow([r['ts'], r['ts'][:10], logical_day(r), int(r['ts'][11:13]), '周' + WEEKDAYS[d.weekday()],
                        r['agent'], r['project'], kind_of(r['text']), len(r['text']), len(r.get('pasted', '')),
                        chars(r), r['session']])
    by_day = collections.defaultdict(list)
    for r in rs:
        by_day[logical_day(r)].append(r)
    with open(os.path.join(STAT_DIR, '每日.csv'), 'w', encoding='utf-8-sig', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['归属日', '星期', '提问数', '正文数', '首条', '末条', '长度中位数', '总字数', '会话数', '深夜条数', 'Claude', 'Codex', 'Antigravity', '主要项目'])
        for day in sorted(by_day):
            items = by_day[day]
            b = [r for r in items if kind_of(r['text']) == '正文']
            ag = collections.Counter(r['agent'].split('（')[0] for r in items)
            projs = collections.Counter(r['project'] or '(未知)' for r in items).most_common(3)
            w.writerow([day, '周' + WEEKDAYS[dt.date.fromisoformat(day).weekday()], len(items), len(b),
                        items[0]['ts'][5:16], items[-1]['ts'][5:16], median([chars(r) for r in b]),
                        sum(chars(r) for r in items), len({r['session'] for r in items}),
                        sum(1 for r in items if int(r['ts'][11:13]) >= 23 or int(r['ts'][11:13]) < 5),
                        ag.get('Claude Code', 0), ag.get('Codex', 0), ag.get('Antigravity', 0) + ag.get('Antigravity IDE', 0),
                        '、'.join(f'{k}({v})' for k, v in projs)])


TEMPLATE = """# {title}

<!-- AUTO:BEGIN -->
<!-- AUTO:END -->

## 观察与发现

（待写：这段时间主要在忙什么、反复出现的诉求、提问方式上的变化、值得沉淀进「我的提问习惯.md」的点。）
"""


def write_summary(path, title, block):
    content = open(path, encoding='utf-8').read() if os.path.exists(path) else TEMPLATE.format(title=title)
    new = re.sub(r'<!-- AUTO:BEGIN -->.*?<!-- AUTO:END -->',
                 lambda _: f'<!-- AUTO:BEGIN -->\n{block}\n<!-- AUTO:END -->', content, flags=re.S)
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(new)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--since', help='只刷新该日期（含）之后的周/月汇总，YYYY-MM-DD')
    args = ap.parse_args()
    for d in (RAW_DIR, WEEK_DIR, MONTH_DIR):
        os.makedirs(d, exist_ok=True)
    rs = collect_all()

    by_month = collections.defaultdict(list)
    for r in rs:
        by_month[r['ts'][:7]].append(r)
    for m, items in by_month.items():
        with open(os.path.join(RAW_DIR, f'{m}.jsonl'), 'w', encoding='utf-8') as fh:
            for r in items:
                fh.write(json.dumps(r, ensure_ascii=False) + '\n')

    since = args.since or '0000'
    by_week = collections.defaultdict(list)
    for r in rs:
        y, w, _ = dt.date.fromisoformat(r['ts'][:10]).isocalendar()
        by_week[f'{y}-W{w:02d}'].append(r)
    for wk, items in by_week.items():
        if items[-1]['ts'][:10] < since:
            continue
        y, w = wk.split('-W')
        mon = dt.date.fromisocalendar(int(y), int(w), 1)
        title = f'{wk} 周汇总（{mon} ~ {mon + dt.timedelta(days=6)}）'
        write_summary(os.path.join(WEEK_DIR, f'{wk}.md'), title, stats_block(items, wk, True))
    for m, items in by_month.items():
        if items[-1]['ts'][:10] < since:
            continue
        write_summary(os.path.join(MONTH_DIR, f'{m}.md'), f'{m} 月汇总', stats_block(items, m, False))
    write_csv(rs)
    write_summary(os.path.join(ROOT, '总结.md'), '总结',
                  stats_block(rs, '全时段', False) + '\n' + trend_block(by_month))
    print(f'共 {len(rs)} 条，{len(by_month)} 个月，{len(by_week)} 周 → {ROOT}')


if __name__ == '__main__':
    main()
