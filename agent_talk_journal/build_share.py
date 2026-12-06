#!/usr/bin/env python3
"""生成朋友圈分享长图：分享.html + 分享.png（1080 宽）。

数字实时计算；标题、身份句、词云词表、数据卡来自 journal.json 的 share 段，没配置时按统计自动生成。
建议让你的 Agent 用 prompts/share-curation.md 挑词和数据卡，再写进 journal.json。
用法：python3 journal.py share
"""
import glob
import html
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_html as bh  # noqa: E402
from config import CONF  # noqa: E402

ROOT = bh.ROOT
OUT_HTML = os.path.join(ROOT, '分享.html')
OUT_PNG = os.path.join(ROOT, '分享.png')
SHARE = CONF.get('share', {})
GRADS = ['go', 'gb', 'gp', 'gg', 'gy', 'gk']

TEXT = {
    'badge': '我的年度报告',
    'report_title': 'Agent 使用年报',
    'title': '我和 Agent 的一年',
    'subtitle': '{days} 个活跃日，{sessions} 个会话',
    'hero_label': '条亲手发出的指令',
    'identity_h2': '我怎么跟 Agent 说话。',
    'identity_desc': '去掉名词，只留沟通里的说法。字越大，说得越多。',
    'cards_h2': '几个有意思的数字。',
    'quote': '',
    'hashtags': '#我的{year}Agent年报　#晒晒你的Agent用法',
    'foot': '数据来自本人的 Agent 提问记录，自动统计，不含任何对话原文<br>用开源工具 agent-talk-journal 生成，你也可以测一测自己的',
}

DEFAULT_CARDS = [
    {'big': '{question_pct}%', 'label': '以问号结尾的「提问」', 'note': '其余都是指令、反馈和拍板。'},
    {'big': '{total_fmt}', 'label': '亲手发给 Agent 的指令', 'note': '{days} 个活跃日，最长连续 {streak} 天。'},
    {'big': '{typed_wan} 万字', 'label': '亲手输入 · 约 {santi_fmt} 部《三体》', 'note': '单条中位 {median_len} 字。'},
    {'big': '{peak_fmt}', 'label': '全天最活跃的一小时', 'note': '这一小时 {peak_hour_n} 条，深夜占 {late_pct}%。'},
    {'big': '{busiest_n} 条', 'label': '单日最高纪录', 'note': '最长一次会话来回 {longest_session} 轮。'},
    {'big': '「{top_word}」', 'label': '最常说的一个词', 'note': '{top_word_n} 条提问里出现。'},
]


def _s():
    return bh.compute(bh.load())


def share_text(s):
    return {k: bh.fmt(v, s) for k, v in dict(TEXT, **SHARE.get('text', {})).items()}


def cloud(rs=None):
    """大小词交错打散（固定种子），最大的两个词放中间行。"""
    import random
    from words import default_words
    words = [tuple(w) for w in SHARE.get('words', [])] or default_words(rs if rs is not None else bh.load())
    words = sorted(words, key=lambda x: -x[1])
    top, rest = words[:2], words[2:]
    random.Random(7).shuffle(rest)
    mid = len(rest) // 2
    ordered = rest[:mid] + top + rest[mid:]
    spans = []
    for i, (word, weight) in enumerate(ordered):
        size = 26 + weight * 9
        cls = 'grad ' + GRADS[i % len(GRADS)] if weight >= 5 else 'muted'
        spans.append(f'<span class="w {cls}" style="font-size:calc(var(--cs, 1) * {size}px);font-weight:{500 + weight * 40}">'
                     f'{html.escape(word)}</span>')
    return '\n'.join(spans)


def render(s):
    t = share_text(s)
    t.setdefault('title_html', t['title'])
    t.setdefault('report_year', str(s['year']))
    cards = SHARE.get('cards') or DEFAULT_CARDS
    n = len(cards)

    def full(i):  # 前两张通栏；剩下的两两并排，落单的最后一张通栏
        return i < 2 or (i == n - 1 and (n - 2) % 2 == 1)

    card_html = '\n'.join(
        f'<div class="card{" full" if full(i) else ""}"><div class="big grad {GRADS[i % len(GRADS)]}">{html.escape(bh.fmt(c["big"], s))}</div>'
        f'<div class="label">{html.escape(bh.fmt(c.get("label", ""), s))}</div>'
        f'<div class="note">{html.escape(bh.fmt(c.get("note", ""), s))}</div></div>'
        for i, c in enumerate(cards))
    quote = f'<div class="quote">{t["quote"]}</div>' if t['quote'] else ''
    return TEMPLATE.format(cloud=cloud(), cards=card_html, total=s['total_fmt'], t=t, quote=quote)


TEMPLATE = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=1080">
<title>{t[title]}</title>
<style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{ background: #000; }}
body {{ width: 1080px; color: #f5f5f7; -webkit-font-smoothing: antialiased;
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "PingFang SC", sans-serif; }}
.grad {{ background-clip: text; -webkit-background-clip: text; color: transparent; }}
.go {{ background-image: linear-gradient(90deg, #ff9f0a, #ff375f); }}
.gb {{ background-image: linear-gradient(90deg, #64d2ff, #0a84ff); }}
.gp {{ background-image: linear-gradient(90deg, #bf5af2, #ff375f); }}
.gg {{ background-image: linear-gradient(90deg, #30d158, #64d2ff); }}
.gy {{ background-image: linear-gradient(90deg, #ffd60a, #ff9f0a); }}
.gk {{ background-image: linear-gradient(90deg, #ff6482, #bf5af2); }}
.muted {{ color: #6e6e73; }}
.page {{ padding: 120px 72px 96px; }}
.head {{ text-align: center; }}
.badge {{ display: inline-block; font-size: 32px; font-weight: 700; letter-spacing: .12em; color: #f5f5f7;
  padding: 14px 36px; border-radius: 999px; border: 2px solid rgba(255,255,255,.28); }}
.year {{ font-size: 200px; font-weight: 800; letter-spacing: -.05em; line-height: 1; margin-top: 44px; }}
.rtitle {{ font-size: 120px; font-weight: 800; letter-spacing: -.03em; line-height: 1.1; margin-top: 8px; }}
.bar {{ width: 120px; height: 8px; border-radius: 4px; margin: 56px auto 0;
  background: linear-gradient(90deg, #ff9f0a, #ff375f); }}
h1 {{ font-size: 64px; line-height: 1.2; font-weight: 800; letter-spacing: -.02em; text-align: center; margin-top: 56px; }}
.sub {{ font-size: 36px; color: #a1a1a6; text-align: center; margin-top: 24px; font-weight: 500; }}
.tags {{ font-size: 34px; font-weight: 700; text-align: center; margin-top: 80px; color: #f5f5f7; letter-spacing: .02em; }}
.hero {{ font-size: 300px; font-weight: 800; letter-spacing: -.055em; line-height: 1; text-align: center; margin-top: 64px; }}
.hero-l {{ text-align: center; font-size: 34px; color: #a1a1a6; margin-top: 8px; font-weight: 600; }}
.sec {{ font-size: 30px; color: #a1a1a6; font-weight: 700; letter-spacing: .06em; margin: 120px 0 12px; }}
h2 {{ font-size: 72px; font-weight: 800; letter-spacing: -.03em; line-height: 1.12; }}
.desc {{ font-size: 32px; color: #a1a1a6; line-height: 1.6; margin-top: 28px; font-weight: 500; }}
.cloud {{ background: #111113; border-radius: 44px; padding: 64px 48px; margin-top: 48px;
  display: flex; flex-wrap: wrap; justify-content: center; align-items: center; gap: 18px 34px; line-height: 1.15; }}
.w {{ letter-spacing: -.01em; white-space: nowrap; }}
.cards {{ display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 24px; margin-top: 48px; }}
.card {{ background: #111113; border-radius: 40px; padding: 48px 40px 44px; }}
.card.full {{ grid-column: 1 / -1; }}
.big {{ font-size: 76px; font-weight: 800; letter-spacing: -.04em; line-height: 1.08; }}
.card.full .big {{ font-size: 168px; white-space: nowrap; }}
.label {{ font-size: 30px; font-weight: 700; margin-top: 22px; line-height: 1.3; }}
.note {{ font-size: 26px; color: #a1a1a6; margin-top: 12px; line-height: 1.45; }}
.quote {{ font-size: 64px; font-weight: 800; letter-spacing: -.02em; line-height: 1.3; text-align: center; margin-top: 140px; }}
.foot {{ font-size: 24px; color: #6e6e73; text-align: center; margin-top: 72px; line-height: 1.6; }}
</style></head>
<body><div class="page">
  <div class="head">
    <div class="badge">{t[badge]}</div>
    <div class="year grad go">{t[report_year]}</div>
    <div class="rtitle">{t[report_title]}</div>
    <div class="bar"></div>
  </div>
  <h1>{t[title_html]}</h1>
  <div class="sub">{t[subtitle]}</div>
  <div class="hero grad go">{total}</div>
  <div class="hero-l">{t[hero_label]}</div>

  <h2 style="margin-top:120px">{t[identity_h2]}</h2>
  <p class="desc">{t[identity_desc]}</p>
  <div class="cloud">
{cloud}
  </div>

  <div class="sec">数据</div>
  <h2>{t[cards_h2]}</h2>
  <div class="cards">
{cards}
  </div>

  {quote}
  <div class="tags">{t[hashtags]}</div>
  <div class="foot">{t[foot]}</div>
</div></body></html>
'''


def screenshot():
    shells = glob.glob(os.path.expanduser(
        '~/Library/Caches/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell'))
    if not shells:
        print('没找到 Playwright 的 headless chromium，只生成了 HTML')
        return
    prof = tempfile.mkdtemp(prefix='share-shot-')
    raw = os.path.join(prof, 'raw.png')
    try:
        subprocess.run([sorted(shells)[-1], '--headless', '--use-mock-keychain', '--password-store=basic',
                        f'--user-data-dir={prof}', '--hide-scrollbars', '--window-size=1080,9000',
                        f'--screenshot={raw}', 'file://' + OUT_HTML],
                       capture_output=True, timeout=120)
        from PIL import Image
        im = Image.open(raw).convert('RGB')
        w, h = im.size
        px = im.load()
        bottom = h - 1
        while bottom > 0 and all(px[x, bottom] == (0, 0, 0) for x in range(0, w, 6)):
            bottom -= 1
        im.crop((0, 0, w, min(h, bottom + 96))).save(OUT_PNG, optimize=True)
        print(f'已生成 {OUT_PNG}（{w}x{min(h, bottom + 96)}）')
    finally:
        shutil.rmtree(prof, ignore_errors=True)


def main():
    s = _s()
    with open(OUT_HTML, 'w', encoding='utf-8') as fh:
        fh.write(render(s))
    print(f'已生成 {OUT_HTML}')
    screenshot()


if __name__ == '__main__':
    main()
