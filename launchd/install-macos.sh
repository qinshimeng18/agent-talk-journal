#!/bin/bash
# 安装每周自动任务（macOS launchd）：周六、周日凌晨 2:00 各触发一次，同一周只成功跑一次。
# 用法：bash launchd/install-macos.sh [数据目录]      卸载：bash launchd/install-macos.sh --uninstall
#
# 注意：macOS 不允许后台任务读写 ~/Desktop、~/Documents、~/Downloads。
# 本仓库和数据目录都要放在这几个目录之外（例如 ~/agent-talk-journal、~/AgentTalkJournal），
# 想在桌面上看到，就建软链：ln -s ~/AgentTalkJournal ~/Desktop/AgentTalkJournal
set -euo pipefail
LABEL="local.agent-talk-journal.weekly"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

if [ "${1:-}" = "--uninstall" ]; then
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"; echo "已卸载"; exit 0
fi

REPO="$(cd "$(dirname "$0")/.." && pwd)"
DATA="${1:-${AGENT_JOURNAL_DIR:-$HOME/AgentTalkJournal}}"
DATA="$(mkdir -p "$DATA" && cd "$DATA" && pwd)"
for p in "$REPO" "$DATA"; do
  case "$p" in "$HOME/Desktop"*|"$HOME/Documents"*|"$HOME/Downloads"*)
    echo "⚠️  $p 在受保护目录里，后台任务读不了。请挪到别处后再装（可在桌面建软链）。"; exit 1;;
  esac
done
mkdir -p "$DATA/logs" "$HOME/Library/LaunchAgents"
PY="$(command -v python3)"
CLAUDE_DIR="$(dirname "$(command -v claude 2>/dev/null || echo /usr/local/bin/claude)")"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array><string>$PY</string><string>$REPO/journal.py</string><string>weekly</string></array>
  <key>WorkingDirectory</key><string>$DATA</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>$CLAUDE_DIR:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
    <key>HOME</key><string>$HOME</string>
    <key>LANG</key><string>zh_CN.UTF-8</string>
    <key>AGENT_JOURNAL_DIR</key><string>$DATA</string>
  </dict>
  <key>StartCalendarInterval</key>
  <array>
    <dict><key>Weekday</key><integer>6</integer><key>Hour</key><integer>2</integer><key>Minute</key><integer>0</integer></dict>
    <dict><key>Weekday</key><integer>0</integer><key>Hour</key><integer>2</integer><key>Minute</key><integer>0</integer></dict>
  </array>
  <key>StandardOutPath</key><string>$DATA/logs/launchd.log</string>
  <key>StandardErrorPath</key><string>$DATA/logs/launchd.log</string>
  <key>RunAtLoad</key><false/>
</dict>
</plist>
EOF
plutil -lint "$PLIST" >/dev/null
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "✅ 已安装：每周六、周日 02:00 运行，数据目录 $DATA"
echo "   立即试跑：launchctl kickstart gui/$(id -u)/$LABEL ；日志：$DATA/logs/weekly.log"
