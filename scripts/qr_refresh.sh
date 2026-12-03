#!/bin/bash
# 登录二维码保鲜器(2026-12-03)。
# 每 ~75 秒把当前登录窗二维码重截到稳定路径 evidence/qr-login-latest.png
# (原子替换:先写 /tmp 再 mv,读者永远看到完整 PNG)。
# 退出条件:登录成功(微信主窗口宽度 >= 800;登录窗是 280x380)或 20 分钟超时。
source "$(dirname "$0")/env.sh"
cd "$(dirname "$0")/.."
STABLE=evidence/qr-login-latest.png
DEADLINE=$(( $(date +%s) + 20*60 ))
i=0
while [ "$(date +%s)" -lt "$DEADLINE" ]; do
  i=$((i+1))
  # 登录成功判据:出现 >= 800px 宽的微信窗口(主界面),登录窗只有 280px 宽
  win=$(xdotool search --name '微信' 2>/dev/null | head -1)
  w=""
  if [ -n "$win" ]; then
    w=$(xdotool getwindowgeometry "$win" 2>/dev/null | sed -n 's/.*Geometry: \([0-9]*\)x.*/\1/p')
  fi
  if [ -n "$w" ] && [ "$w" -ge 800 ]; then
    echo "[qr_refresh] LOGIN_OK window width=$w (round $i, $(date +%H:%M:%S))"
    exit 0
  fi
  ffmpeg -y -loglevel error -f x11grab -video_size 1600x1000 -i :99 -frames:v 1 /tmp/qr_full.png
  ffmpeg -y -loglevel error -i /tmp/qr_full.png -vf "crop=220:230:690:355" /tmp/qr_crop.png
  mv /tmp/qr_crop.png "$STABLE"
  echo "[qr_refresh] round $i captured $(date +%H:%M:%S) -> $STABLE (win_w=${w:-none})"
  sleep 75
done
echo "[qr_refresh] TIMEOUT after 20min (rounds=$i)"
exit 1
