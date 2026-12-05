"""沟通说法统计：默认短语表、关键词候选（给 AI 挑词云用）、默认词云词表。

短语表只看「怎么跟 Agent 说话」，不含任何实体名词。可在 journal.json 的 phrases 里增删。
"""
import collections
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collect import kind_of  # noqa: E402
from config import CONF  # noqa: E402

# 说法 → 正则（匹配到即计 1 条提问）
PHRASES = {
    '不要': '不要', '别': '别(?!人)', '继续': '^继续', '为什么': '为什么',
    '逐条来': r'(^|\s)1[、.．]', '马上': '快点|速度|尽快|立即|马上|赶紧',
    '你觉得呢': '你觉得|你建议|你的建议', '写进记忆': '记住|记忆|写进|沉淀',
    '看实测': '实测|真实效果|实际(去)?测|真实(的|场景)', '沉淀 SOP': 'SOP|sop|手册|记录一下',
    '给我结论': '结论', '先审批': '审批|我同意|让我同意|等我确认', '先方案再动手': '先.{1,12}再|先告诉我|先给(我)?方案',
    '并行派活': '子 ?agent|并行|subagent', '做完通知我': '通知|群里', '你自己测': '自己.{0,4}(测|验证|看看|试)',
    '对齐': '对齐', '说人话': '人话|小白|简单点|简单一点|简单些', '另一个 AI 审': '另一个.{0,6}(审|评|看)|交叉|评审',
    '拿证据': '证据', '根因': '根因|根本原因', '有没有更好的': '有没有更好|更好的(方案|办法)',
}


def phrase_counts(rs):
    phrases = dict(PHRASES, **CONF.get('phrases', {}))
    body = [r for r in rs if kind_of(r['text']) != '命令']
    return {k: sum(1 for r in body if re.search(v, r['text'])) for k, v in phrases.items()}


def default_words(rs, n=30):
    """没配置 share.words 时，用短语计数自动生成词云（权重按对数缩放到 1–10）。"""
    counts = [(k, v) for k, v in phrase_counts(rs).items() if v > 0]
    counts.sort(key=lambda kv: -kv[1])
    counts = counts[:n]
    if not counts:
        return []
    top = math.log(counts[0][1] + 1)
    return [(k, max(1, round(10 * math.log(v + 1) / top))) for k, v in counts]


def keyword_candidates(rs, min_df=8, limit=300):
    """非名词关键词 + 与通用中文语料相比的独特度（需要 jieba）。给 AI 挑词云用。"""
    try:
        import jieba
        import jieba.posseg as pseg
    except ImportError:
        return []
    jieba.setLogLevel(60)
    keep = ('v', 'vd', 'a', 'ad', 'd', 'c', 'l', 'i', 'an', 'z', 'y', 'e')
    body = [r for r in rs if kind_of(r['text']) != '命令']
    df = collections.Counter()
    for r in body:
        t = re.sub(r'https?://\S+|`[^`]*`|[A-Za-z0-9_./:\-]+', '', r['text'])
        df.update({w for w, f in pseg.cut(t) if f.startswith(keep) and len(w) >= 2})
    freq, total, n = jieba.dt.FREQ, jieba.dt.total, len(body)
    out = []
    for w, c in df.items():
        if c < min_df:
            continue
        lift = math.log10((c / n) / ((freq.get(w, 0) + 1) / total))
        out.append({'词': w, '出现在几条提问里': c, '比普通中文高出的数量级(log10)': round(lift, 2),
                    '_score': c * lift})
    out.sort(key=lambda x: -x['_score'])
    for x in out:
        x.pop('_score')
    return out[:limit]


def export(path_dir):
    """导出给 AI 挑词云/分享卡的聚合数据（不含原文）。"""
    import build_html
    rs = build_html.load()
    s = build_html.compute(rs)
    os.makedirs(path_dir, exist_ok=True)
    keep = {k: v for k, v in s.items() if k not in ('projects', 'generated')}
    with open(os.path.join(path_dir, 'stats.json'), 'w', encoding='utf-8') as fh:
        json.dump(keep, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(path_dir, 'phrases.json'), 'w', encoding='utf-8') as fh:
        json.dump(phrase_counts(rs), fh, ensure_ascii=False, indent=1)
    with open(os.path.join(path_dir, 'keywords.json'), 'w', encoding='utf-8') as fh:
        json.dump(keyword_candidates(rs), fh, ensure_ascii=False, indent=0)
    return path_dir
