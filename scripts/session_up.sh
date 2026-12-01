#!/bin/bash
# 启动隔离的 Xvfb(-dpi 96) + D-Bus 会话 + AT-SPI 无障碍总线。
set -u
source "$(dirname "$0")/env.sh"
mkdir -p "$XDG_RUNTIME_DIR"; chmod 700 "$XDG_RUNTIME_DIR"

# 1) Xvfb：-dpi 96 让 AT-SPI 坐标与物理像素 1:1（Xvfb 默认按屏幕 mm 算出 100 DPI，
#    会导致 AT-SPI 上报的逻辑坐标 = 物理 * 96/dpi）
if ! pgrep -f "[X]vfb $DISPLAY" >/dev/null; then
  Xvfb $DISPLAY -screen 0 1600x1000x24 -dpi 96 -nolisten tcp -ac >/tmp/xvfb.log 2>&1 &
  sleep 1.5
fi

# 2) 私有 D-Bus 会话总线
if [ ! -S "$XDG_RUNTIME_DIR/bus" ] || ! dbus-send --session --print-reply \
     --dest=org.freedesktop.DBus / org.freedesktop.DBus.Peer.Ping >/dev/null 2>&1; then
  rm -f "$XDG_RUNTIME_DIR/bus"
  dbus-daemon --session --address="unix:path=$XDG_RUNTIME_DIR/bus" --fork \
    --print-pid >"$XDG_RUNTIME_DIR/bus.pid" 2>/dev/null
  sleep 0.5
fi

# 3) AT-SPI 总线（at-spi-bus-launcher 顺带拉起 registryd）
if ! dbus-send --session --print-reply --dest=org.freedesktop.DBus / \
      org.freedesktop.DBus.ListNames 2>/dev/null | grep -q 'org.a11y.Bus'; then
  /usr/lib/at-spi-bus-launcher >/tmp/atspi-bus.log 2>&1 &
  sleep 1.5
fi

# 4) 把 a11y 标记为"正在使用"（IsEnabled=true）
#    实测（2026-12-01）：org.a11y.Status IsEnabled 默认 false，
#    因为没有辅助技术在"登记使用"。置 true 后行为与之前一致 —— 也就是说
#    它不是决定因素（真正让 Qt 建树的是 QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1，
#    见 env.sh）。这里仍然置 true，让环境更接近真实桌面，减少不确定性。
gdbus call --session --dest org.a11y.Bus --object-path /org/a11y/bus \
  --method org.freedesktop.DBus.Properties.Set org.a11y.Status IsEnabled "<true>" \
  >/dev/null 2>&1 || true
gsettings set org.gnome.desktop.interface toolkit-accessibility true >/dev/null 2>&1 || true

# 5) 自检：微信起来后应能在 AT-SPI 里看到 app=wechat。
#    看不到就说明无障碍树没建（通常是 QT_LINUX_ACCESSIBILITY_ALWAYS_ON 没生效，
#    或微信不是同一 X display），**不要**据此判断"面板是自绘的"。
echo "[session_up] DBUS=$DBUS_SESSION_BUS_ADDRESS QT_A11Y=$QT_LINUX_ACCESSIBILITY_ALWAYS_ON"

# 6) 前置自检：Xvfb/dbus 起来了不等于微信起来了。这里**明确提示**下一步。
if ! pgrep -x wechat >/dev/null 2>&1 && ! pgrep -x weixin >/dev/null 2>&1; then
  echo "[session_up] !! AT-SPI 上还没有微信 -> 请先运行: bash scripts/wechat_up.sh" >&2
  echo "[session_up]    拉起后确认: DISPLAY=$DISPLAY xdotool search --name '微信'" >&2
fi
