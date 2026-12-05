#!/usr/bin/env python3
"""生成 汇总.html：苹果发布会芯片页风格的提问年报。数字每次重算；个人解读文字来自 journal.json 的 page 段。

用法：python3 journal.py page
"""
import collections
import datetime as dt
import glob
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collect import ROOT, chars, kind_of, logical_day, median  # noqa: E402
from config import CONF  # noqa: E402

OUT = os.path.join(ROOT, '汇总.html')
PAGE = CONF.get('page', {})
GRADS = ['go', 'gb', 'gp', 'gg', 'gy', 'gk']

# 页面文案默认值（中性）；journal.json 的 page.text 可逐项覆盖，支持 {统计字段} 占位
TEXT = {
    'hero_tag': '我和 Agent 的一年',
    'hero_lead': '',
    'spec_h2': '这一年的配置单。',
    'top_word_note': '',
    'rhythm_h2': '一天的节奏。',
    'rhythm_lead': '最活跃的时段是 {peak_fmt}，深夜（23:00–05:00）提问占 {late_pct}%。',
    'month_sub': '每月提问条数',
    'agents_h2': '在哪儿提问。',
    'agents_note': '',
    'stages_h2': '这一年的几个阶段。',
    'highlights_h2': '值得分享。',
    'identity_h2': '我怎么跟 Agent 说话。',
    'identity_lead': '去掉名词，只留沟通里的说法；字越大，说得越多。',
    'differences_h2': '和一般人用 AI，不太一样。',
    'footer_note': '',
}


def load():
    rs = []
    for f in sorted(glob.glob(os.path.join(ROOT, '原始稿件', '*.jsonl'))):
        rs += [json.loads(line) for line in open(f, encoding='utf-8')]
    since = CONF.get('since')
    return [r for r in rs if not since or r['ts'] >= since]


def mins(ts):
    h, m = int(ts[11:13]), int(ts[14:16])
    return (h + 24 if h < 5 else h) * 60 + m


def hhmm(m):
    return f'{m // 60 % 24:02d}:{m % 60:02d}'


def compute(rs):
    from words import phrase_counts
    body = [r for r in rs if kind_of(r['text']) == '正文']
    days = sorted({logical_day(r) for r in rs})
    best = cur = 1
    for a, b in zip(days, days[1:]):
        cur = cur + 1 if (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days == 1 else 1
        best = max(best, cur)
    per_day = collections.defaultdict(list)
    for r in rs:
        per_day[logical_day(r)].append(r['ts'])
    first = [min(mins(t) for t in ts) for ts in per_day.values()]
    last = [max(mins(t) for t in ts) for ts in per_day.values()]
    hours = collections.Counter(int(r['ts'][11:13]) for r in rs)
    late = sum(v for h, v in hours.items() if h >= 23 or h < 5)
    wd = collections.Counter(dt.date.fromisoformat(r['ts'][:10]).weekday() for r in rs)
    months = collections.Counter(r['ts'][:7] for r in rs)
    month_len = {m: median([chars(r) for r in body if r['ts'][:7] == m]) for m in months}
    sessions = collections.Counter(r['session'] for r in rs if r['session'])
    agents = collections.Counter(r['agent'].split('（')[0] for r in rs)
    projects = collections.Counter(r['project'] or '(未知)' for r in rs)
    busiest = collections.Counter(logical_day(r) for r in rs).most_common(1)[0]
    cmds = collections.Counter(r['text'].split()[0] for r in rs if kind_of(r['text']) == '命令' and r['text'].split())
    top_cmd = cmds.most_common(1)[0] if cmds else ('-', 0)
    phrases = phrase_counts(rs)
    top_word = max(phrases.items(), key=lambda kv: kv[1]) if phrases else ('-', 0)
    custom = {k: sum(1 for r in rs if re.search(p, r['text'])) for k, p in PAGE.get('counts', {}).items()}

    total_chars = sum(chars(r) for r in rs)
    typed = sum(len(r['text']) for r in rs)
    s = {
        'total': len(rs), 'body': len(body), 'days': len(days), 'streak': best,
        'sessions': len(sessions), 'longest_session': sessions.most_common(1)[0][1] if sessions else 0,
        'total_chars': total_chars, 'typed_chars': typed, 'santi': typed / 200000,
        'median_len': median([chars(r) for r in body]),
        'peak_hour': hours.most_common(1)[0][0], 'peak_hour_n': hours.most_common(1)[0][1],
        'late_pct': late * 100 // len(rs),
        'first_median': hhmm(median(first)), 'last_median': hhmm(median(last)),
        'after2': sum(1 for m in last if m >= 26 * 60),
        'top_cmd': top_cmd[0], 'top_cmd_n': top_cmd[1], 'top_word': top_word[0], 'top_word_n': top_word[1],
        'question_pct': sum(1 for r in rs if re.search(r'[?？]\s*$', r['text'])) * 100 // len(rs),
        'busiest_day': busiest[0], 'busiest_n': busiest[1],
        'projects_n': len(projects),
        'hours': [hours.get(h, 0) for h in range(24)],
        'weekdays': [wd.get(i, 0) for i in range(7)],
        'months': sorted(months.items()), 'month_len': month_len,
        'agents': agents.most_common(), 'projects': projects.most_common(8),
        'phrases': phrases, 'c': custom,
        'start': rs[0]['ts'][:10], 'end': rs[-1]['ts'][:10],
        'generated': dt.datetime.now().strftime('%Y-%m-%d %H:%M'),
    }
    s.update(total_fmt=f"{s['total']:,}", typed_wan=f"{typed / 10000:.0f}", wan=f"{total_chars / 10000:.0f}",
             santi_fmt=f"{s['santi']:.1f}", peak_fmt=f"{s['peak_hour']:02d}:00",
             agent_names='、'.join(k for k, _ in s['agents']), year=s['end'][:4])
    return s


def fmt(text, s):
    """文案里的 {统计字段} 用当前统计替换；{c[名字]} 是 page.counts 里自定义正则的计数，{phrases[说法]} 是短语计数。"""
    return text.format(**s)


def bars(values, labels, unit='条', highlight=None, tip_labels=None):
    peak = max(values) or 1
    hi = highlight if highlight is not None else values.index(peak)
    cells = []
    for i, (v, lab) in enumerate(zip(values, labels)):
        h = max(2, round(v * 100 / peak))
        tip = f'{(tip_labels or labels)[i]}：{v:,} {unit}'
        cells.append(
            f'<div class="bar{" hi" if i == hi else ""}" data-tip="{html.escape(tip)}" tabindex="0">'
            f'<i style="height:{h}%"></i><span>{html.escape(lab)}</span></div>')
    return '<div class="bars">' + ''.join(cells) + '</div>'


def table(rows, head):
    th = ''.join(f'<th>{h}</th>' for h in head)
    tr = ''.join('<tr>' + ''.join(f'<td>{html.escape(str(c))}</td>' for c in row) + '</tr>' for row in rows)
    return f'<details><summary>查看数据</summary><table><tr>{th}</tr>{tr}</table></details>'


def section_cards(eyebrow, h2, cards, s):
    """cards: [{tag,title,body}]，文案可含 <b> 和 {统计字段}。没配置就不出这一节。"""
    if not cards:
        return ''
    items = ''.join(
        f'<div class="card"><div class="tag grad {GRADS[i % len(GRADS)]}">{fmt(c.get("tag", ""), s)}</div>'
        f'<h4>{fmt(c.get("title", ""), s)}</h4><p>{fmt(c.get("body", ""), s)}</p></div>'
        for i, c in enumerate(cards))
    return f'\n<section>\n  <div class="eyebrow">{eyebrow}</div>\n  <h2>{h2}</h2>\n  <div class="cards">{items}</div>\n</section>\n'


def section_stages(h2, stages, s):
    if not stages:
        return ''
    items = ''.join(
        f'<div class="stage"><div class="t">{fmt(x.get("when", ""), s)}</div>'
        f'<div class="n grad {GRADS[i % len(GRADS)]}">{fmt(x.get("name", ""), s)}</div><p>{fmt(x.get("desc", ""), s)}</p></div>'
        for i, x in enumerate(stages))
    return f'\n<section>\n  <div class="eyebrow">阶段</div>\n  <h2>{h2}</h2>\n  <div class="stages">{items}</div>\n</section>\n'


def render(s):
    t = {k: fmt(v, s) for k, v in dict(TEXT, **PAGE.get('text', {})).items()}
    hrs = s['hours']
    hour_chart = bars(hrs, [f'{h}' if h % 3 == 0 else '' for h in range(24)],
                      tip_labels=[f'{h:02d}:00–{h:02d}:59' for h in range(24)])
    wk_names = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
    wk_chart = bars(s['weekdays'], wk_names)
    mlabels = [m[5:].lstrip('0') + '月' for m, _ in s['months']]
    m_chart = bars([v for _, v in s['months']], mlabels, tip_labels=[m for m, _ in s['months']])
    agent_total = sum(v for _, v in s['agents'])
    agent_rows = ''.join(
        f'<div class="share"><b>{html.escape(k)}</b><div class="track"><i style="width:{max(1, v * 100 // agent_total)}%"></i></div>'
        f'<em>{v:,} · {v * 100 / agent_total:.1f}%</em></div>' for k, v in s['agents'])
    proj_rows = ''.join(f'<li><span>{html.escape(k)}</span><em>{v:,}</em></li>' for k, v in s['projects'])
    from build_share import cloud, share_text
    return TEMPLATE.format(
        **{k: v for k, v in s.items() if isinstance(v, (int, float, str))}, t=t,
        hour_chart=hour_chart, wk_chart=wk_chart, m_chart=m_chart,
        hour_table=table([(f'{h:02d}时', v) for h, v in enumerate(hrs)], ['小时', '条数']),
        wk_table=table(list(zip(wk_names, s['weekdays'])), ['星期', '条数']),
        m_table=table([(m, v, s['month_len'][m]) for m, v in s['months']], ['月份', '条数', '长度中位数']),
        agent_rows=agent_rows, proj_rows=proj_rows, cloud=cloud(),
        stages_html=section_stages(t['stages_h2'], PAGE.get('stages'), s),
        highlights_html=section_cards('值得分享', t['highlights_h2'], PAGE.get('highlights'), s),
        differences_html=section_cards('不一样的地方', t['differences_h2'], PAGE.get('differences'), s),
        share_title=share_text(s)['title'],
    )


TEMPLATE = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>我和 AI 的一年</title>
<style>
:root {{
  --bg: #000; --tile: #111113; --tile2: #1c1c1e; --line: #2c2c2e;
  --ink: #f5f5f7; --ink2: #a1a1a6; --ink3: #6e6e73; --bar: #2997ff; --bar-hi: #ff6a3d;
  --g-orange: linear-gradient(90deg, #ff9f0a, #ff375f);
  --g-blue: linear-gradient(90deg, #64d2ff, #0a84ff);
  --g-purple: linear-gradient(90deg, #bf5af2, #ff375f);
  --g-green: linear-gradient(90deg, #30d158, #64d2ff);
  --g-yellow: linear-gradient(90deg, #ffd60a, #ff9f0a);
  --g-pink: linear-gradient(90deg, #ff6482, #bf5af2);
}}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{ background: var(--bg); color: var(--ink); -webkit-font-smoothing: antialiased;
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "PingFang SC", "Helvetica Neue", sans-serif;
  line-height: 1.5; }}
.wrap {{ max-width: 1080px; margin: 0 auto; padding: 0 16px; }}
section {{ padding: 72px 0 24px; }}
.eyebrow {{ color: var(--ink2); font-size: 17px; font-weight: 600; letter-spacing: .02em; margin-bottom: 8px; }}
h1 {{ font-size: clamp(44px, 9vw, 104px); font-weight: 700; letter-spacing: -.03em; line-height: 1.02; }}
h2 {{ font-size: clamp(30px, 5vw, 56px); font-weight: 700; letter-spacing: -.02em; line-height: 1.08; margin-bottom: 12px; }}
.lead {{ font-size: clamp(19px, 2.4vw, 24px); color: var(--ink2); max-width: 760px; margin-top: 16px; font-weight: 500; }}
.lead b {{ color: var(--ink); }}
.grad {{ background-clip: text; -webkit-background-clip: text; color: transparent; }}
.go {{ background-image: var(--g-orange); }} .gb {{ background-image: var(--g-blue); }}
.gp {{ background-image: var(--g-purple); }} .gg {{ background-image: var(--g-green); }}
.gy {{ background-image: var(--g-yellow); }} .gk {{ background-image: var(--g-pink); }}
.hero {{ padding-top: 96px; text-align: center; }}
.hero .num {{ font-size: clamp(88px, 22vw, 240px); font-weight: 800; letter-spacing: -.05em; line-height: .95; margin: 12px 0 4px; }}
.hero .lead {{ margin: 16px auto 0; }}
.grid {{ display: grid; gap: 14px; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); margin-top: 36px; }}
.tile {{ background: var(--tile); border-radius: 28px; padding: 28px 26px 26px; min-height: 190px; display: flex; flex-direction: column; justify-content: space-between; }}
.tile.wide {{ grid-column: 1 / -1; min-height: 0; }}
.tile .v.time {{ font-size: clamp(40px, 4.4vw, 50px); line-height: 1.05; }}
.tile .k {{ font-size: 15px; color: var(--ink2); font-weight: 600; }}
.tile .v {{ font-size: clamp(52px, 7vw, 76px); font-weight: 800; letter-spacing: -.035em; line-height: 1; margin: 18px 0 10px; }}
.tile .v small {{ font-size: .38em; font-weight: 700; letter-spacing: 0; margin-left: 4px; }}
.tile .d {{ font-size: 15px; color: var(--ink2); }}
.tile .d b {{ color: var(--ink); font-weight: 600; }}
.vs {{ display: flex; align-items: baseline; gap: 14px; flex-wrap: wrap; }}
.vs .sep {{ color: var(--ink3); font-size: 28px; font-weight: 600; }}
.panel {{ background: var(--tile); border-radius: 28px; padding: 28px 26px; margin-top: 14px; }}
.panel h3 {{ font-size: 21px; font-weight: 700; }}
.panel .sub {{ color: var(--ink2); font-size: 15px; margin-top: 2px; }}
.bars {{ display: flex; align-items: flex-end; gap: 4px; height: 220px; margin-top: 24px; padding-bottom: 26px; position: relative; }}
.bar {{ flex: 1; height: 100%; display: flex; flex-direction: column; justify-content: flex-end; position: relative; outline: none; cursor: default; }}
.bar i {{ display: block; background: var(--bar); border-radius: 4px 4px 0 0; opacity: .8; transition: opacity .15s; }}
.bar.hi i {{ background: var(--bar-hi); opacity: 1; }}
.bar:hover i, .bar:focus i {{ opacity: 1; }}
.bar span {{ position: absolute; bottom: -24px; left: 50%; transform: translateX(-50%); font-size: 12px; color: var(--ink3); white-space: nowrap; }}
#tip {{ position: fixed; pointer-events: none; background: var(--tile2); color: var(--ink); border: 1px solid var(--line);
  padding: 6px 10px; border-radius: 10px; font-size: 13px; font-weight: 600; opacity: 0; transition: opacity .1s; z-index: 9; }}
details {{ margin-top: 14px; }}
summary {{ color: var(--bar); font-size: 14px; cursor: pointer; }}
table {{ border-collapse: collapse; margin-top: 10px; font-size: 13px; color: var(--ink2); }}
td, th {{ padding: 3px 14px 3px 0; text-align: left; font-weight: 500; }}
th {{ color: var(--ink); }}
.two {{ display: grid; gap: 14px; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); }}
.share {{ display: grid; grid-template-columns: 110px 1fr auto; gap: 12px; align-items: center; margin-top: 18px; font-size: 15px; }}
.share b {{ font-weight: 600; }}
.share em {{ font-style: normal; color: var(--ink2); font-size: 13px; }}
.track {{ height: 8px; background: var(--tile2); border-radius: 4px; overflow: hidden; }}
.track i {{ display: block; height: 100%; background: var(--bar); border-radius: 4px; }}
ol.proj {{ list-style: none; margin-top: 14px; }}
ol.proj li {{ display: flex; justify-content: space-between; gap: 12px; padding: 9px 0; border-bottom: 1px solid var(--line); font-size: 15px; }}
ol.proj li span {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
ol.proj li em {{ font-style: normal; color: var(--ink2); }}
.stages {{ display: grid; gap: 14px; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); margin-top: 32px; }}
.stage {{ background: var(--tile); border-radius: 24px; padding: 22px; }}
.stage .t {{ font-size: 13px; color: var(--ink3); font-weight: 600; }}
.stage .n {{ font-size: 26px; font-weight: 800; margin: 4px 0 8px; letter-spacing: -.02em; }}
.stage p {{ font-size: 14px; color: var(--ink2); }}
.cards {{ display: grid; gap: 14px; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); margin-top: 32px; }}
.card {{ background: var(--tile); border-radius: 28px; padding: 28px 26px; }}
.card .tag {{ font-size: 13px; font-weight: 700; letter-spacing: .04em; }}
.card h4 {{ font-size: 24px; font-weight: 700; letter-spacing: -.01em; margin: 8px 0 10px; line-height: 1.25; }}
.card p {{ color: var(--ink2); font-size: 16px; }}
.card p b {{ color: var(--ink); font-weight: 600; }}
.cloud {{ --cs: .62; background: var(--tile); border-radius: 28px; padding: 40px 28px; margin-top: 32px;
  display: flex; flex-wrap: wrap; justify-content: center; align-items: center; gap: 10px 22px; line-height: 1.15; }}
.cloud .w {{ white-space: nowrap; letter-spacing: -.01em; }}
.cloud .muted {{ color: var(--ink3); }}
@media (max-width: 700px) {{ .cloud {{ --cs: .36; padding: 28px 16px; gap: 6px 12px; }} }}
.btns {{ display: flex; gap: 12px; justify-content: center; flex-wrap: wrap; margin-top: 28px; }}
.btn {{ display: inline-block; padding: 12px 24px; border-radius: 980px; font-size: 17px; font-weight: 600; text-decoration: none; }}
.btn.pri {{ background: #0a84ff; color: #fff; }}
.btn.sec {{ color: #2997ff; border: 1px solid #2997ff; }}
.sharebox {{ background: var(--tile); border-radius: 28px; padding: 32px 28px; margin-top: 32px; display: flex; gap: 32px; align-items: center; flex-wrap: wrap; }}
.sharebox img {{ width: 220px; max-height: 420px; object-fit: cover; object-position: top; border-radius: 18px; border: 1px solid var(--line); }}
.sharebox .txt {{ flex: 1; min-width: 240px; }}
.sharebox .txt p {{ color: var(--ink2); font-size: 16px; margin-top: 8px; }}
.sharebox .btns {{ justify-content: flex-start; }}
footer {{ color: var(--ink3); font-size: 13px; padding: 56px 0 64px; border-top: 1px solid var(--line); margin-top: 64px; }}
</style>
</head>
<body>
<div id="tip"></div>
<div class="wrap">

<section class="hero">
  <div class="eyebrow">{start} — {end} · {t[hero_tag]}</div>
  <div class="num grad go">{total_fmt}</div>
  <h1>次提问。</h1>
  <div class="btns"><a class="btn pri" href="分享.png" target="_blank">查看分享长图</a><a class="btn sec" href="分享.png" download="agent-talk-journal.png">下载 PNG</a></div>
  <p class="lead">跨 {agent_names}，<b>{days} 个活跃日</b>，<b>{sessions} 个会话</b>，<b>{projects_n} 个目录</b>。{t[hero_lead]}</p>
</section>

<section>
  <div class="eyebrow">规格</div>
  <h2>{t[spec_h2]}</h2>
  <div class="grid">
    <div class="tile"><div class="k">累计输入</div><div class="v grad gb">{wan}<small>万字</small></div><div class="d">亲手打字和语音约 <b>{santi_fmt} 本《三体》</b>，另含粘贴内容</div></div>
    <div class="tile"><div class="k">全天峰值</div><div class="v grad gp">{peak_fmt}</div><div class="d">这一个小时共 <b>{peak_hour_n} 条</b>，全天最高</div></div>
    <div class="tile"><div class="k">深夜占比</div><div class="v grad go">{late_pct}<small>%</small></div><div class="d">23:00–05:00 之间的提问</div></div>
    <div class="tile"><div class="k">最长连续</div><div class="v grad gg">{streak}<small>天</small></div><div class="d">一天不落地跟 AI 说话</div></div>
    <div class="tile"><div class="k">开工 · 收工</div><div class="v time grad gy">{first_median}<br><span style="color:var(--ink3);-webkit-text-fill-color:var(--ink3)">→ </span>{last_median}</div><div class="d">每天第一条和最后一条的中位时间；<b>{after2} 天</b>过了凌晨 2 点才收工</div></div>
    <div class="tile"><div class="k">最忙一天</div><div class="v grad gk">{busiest_n}<small>条</small></div><div class="d">{busiest_day}，一天里和 AI 来回了 {busiest_n} 次</div></div>
    <div class="tile"><div class="k">最长会话</div><div class="v grad gb">{longest_session}<small>问</small></div><div class="d">正文中位长度 {median_len} 字</div></div>
    <div class="tile"><div class="k">最常用命令</div><div class="v grad gg" style="font-size:clamp(30px,3.4vw,44px);overflow-wrap:anywhere">{top_cmd}</div><div class="d">敲了 <b>{top_cmd_n} 次</b></div></div>
    <div class="tile wide"><div class="k">最常说的一个词</div>
      <div class="v grad go">「{top_word}」{top_word_n}<small>次</small></div>
      <div class="d">只有 <b>{question_pct}%</b> 的消息以问号结尾。{t[top_word_note]}</div></div>
  </div>
</section>

<section>
  <div class="eyebrow">节奏</div>
  <h2>{t[rhythm_h2]}</h2>
  <p class="lead">{t[rhythm_lead]}</p>
  <div class="panel"><h3>24 小时分布</h3><div class="sub">每小时的提问条数，橙色为峰值</div>{hour_chart}{hour_table}</div>
  <div class="two">
    <div class="panel"><h3>按星期</h3><div class="sub">一周七天的提问条数</div>{wk_chart}{wk_table}</div>
    <div class="panel"><h3>按月</h3><div class="sub">{t[month_sub]}</div>{m_chart}{m_table}</div>
  </div>
</section>

<section>
  <div class="eyebrow">分工</div>
  <h2>{t[agents_h2]}</h2>
  <div class="two">
    <div class="panel"><h3>在哪个 Agent 里提问</h3><div class="sub">只算亲手发的，不含 Agent 之间派的活</div>{agent_rows}
      <p class="sub" style="margin-top:18px">{t[agents_note]}</p></div>
    <div class="panel"><h3>在哪些目录里</h3><div class="sub">提问最多的 8 个</div><ol class="proj">{proj_rows}</ol></div>
  </div>
</section>
{stages_html}{highlights_html}
<section>
  <div class="eyebrow">说话方式</div>
  <h2>{t[identity_h2]}</h2>
  <p class="lead">{t[identity_lead]}</p>
  <div class="cloud">{cloud}</div>
</section>
{differences_html}
<section>
  <div class="eyebrow">分享</div>
  <h2>发朋友圈用这张。</h2>
  <div class="sharebox">
    <a href="分享.png" target="_blank"><img src="分享.png" alt="分享长图预览"></a>
    <div class="txt">
      <h3 style="font-size:24px">{share_title}</h3>
      <p>1080 宽竖版长图：沟通词云 + 数据卡，不含任何对话原文。</p>
      <p>每周自动任务会一起刷新；想马上重做，在终端跑 <code>python3 journal.py share</code>。</p>
      <div class="btns"><a class="btn pri" href="分享.png" download="agent-talk-journal.png">下载 PNG</a><a class="btn sec" href="分享.html" target="_blank">打开网页版</a></div>
    </div>
  </div>
</section>

<footer>
  数据：本机各 Agent 里的本人提问（不含 Agent 之间派的活），已打码。<br>
  数字生成于 {generated}。{t[footer_note]}<br>
  由 agent-talk-journal 生成，详细内容见数据目录里的 <code>周汇总/</code>、<code>月汇总/</code>、<code>总结.md</code>。
</footer>
</div>
<script>
const tip = document.getElementById('tip');
document.querySelectorAll('.bar').forEach(b => {{
  const show = e => {{ tip.textContent = b.dataset.tip; tip.style.opacity = 1;
    const r = b.getBoundingClientRect(); const x = e && e.clientX ? e.clientX : r.left + r.width / 2;
    tip.style.left = Math.min(window.innerWidth - tip.offsetWidth - 8, Math.max(8, x - tip.offsetWidth / 2)) + 'px';
    tip.style.top = (r.top + r.height - b.querySelector('i').offsetHeight - 40) + 'px'; }};
  b.addEventListener('mousemove', show); b.addEventListener('focus', show);
  b.addEventListener('mouseleave', () => tip.style.opacity = 0); b.addEventListener('blur', () => tip.style.opacity = 0);
}});
</script>
</body>
</html>
'''


def main():
    s = compute(load())
    with open(OUT, 'w', encoding='utf-8') as fh:
        fh.write(render(s))
    print(f'已生成 {OUT}')


if __name__ == '__main__':
    main()
