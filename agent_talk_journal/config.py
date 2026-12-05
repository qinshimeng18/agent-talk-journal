"""数据目录与个人配置。

数据目录（原始稿件、周/月汇总、统计、汇总页、分享图）按以下顺序确定：
1. 环境变量 AGENT_JOURNAL_DIR
2. 默认 ~/AgentTalkJournal

个人配置放在 <数据目录>/journal.json，全部可选，示例见 examples/journal.example.json：
- project_roots：把会话所在目录归到「项目」时去掉的前缀，例如 ["~/code/"]
- ai：每周任务让 AI 写观察时用的命令、调用前检查（如代理检查）、环境变量钩子
- page：汇总页里的个人解读（阶段、值得分享、不一样的地方）
- share：分享长图的标题、身份句、词云词表、数据卡
代码本身不带任何个人内容。
"""
import importlib.util
import json
import os

HOME = os.path.expanduser('~')
ROOT = os.path.abspath(os.path.expanduser(os.environ.get('AGENT_JOURNAL_DIR') or '~/AgentTalkJournal'))

RAW_DIR = os.path.join(ROOT, '原始稿件')
WEEK_DIR = os.path.join(ROOT, '周汇总')
MONTH_DIR = os.path.join(ROOT, '月汇总')
STAT_DIR = os.path.join(ROOT, '统计')


def _strip_notes(obj):
    """去掉以下划线开头的说明字段。"""
    if isinstance(obj, dict):
        return {k: _strip_notes(v) for k, v in obj.items() if not k.startswith('_')}
    if isinstance(obj, list):
        return [_strip_notes(x) for x in obj]
    return obj


def load_conf():
    path = os.path.join(ROOT, 'journal.json')
    if os.path.exists(path):
        with open(path, encoding='utf-8') as fh:
            return _strip_notes(json.load(fh))
    return {}


CONF = load_conf()


def load_hook(spec):
    """"/path/to/file.py:func" → 可调用对象；路径支持 ~。"""
    if not spec:
        return None
    path, func = spec.rsplit(':', 1)
    path = os.path.expanduser(path)
    mod_spec = importlib.util.spec_from_file_location('journal_hook_' + func, path)
    mod = importlib.util.module_from_spec(mod_spec)
    mod_spec.loader.exec_module(mod)
    return getattr(mod, func)
