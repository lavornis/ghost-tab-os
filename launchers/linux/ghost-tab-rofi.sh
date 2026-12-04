#!/usr/bin/env bash
# Ghost-Tab OS — Linux Launcher Adapter (Rofi / Wofi / dmenu)
# Bind this script to a desktop shortcut (e.g. Super+Shift+G) on GNOME, KDE, Hyprland, or i3!

set -euo pipefail

API="http://127.0.0.1:4884"

if command -v rofi >/dev/null 2>&1; then
  PROMPT_CMD=(rofi -dmenu -i -p "Ghost-Tab OS")
elif command -v wofi >/dev/null 2>&1; then
  PROMPT_CMD=(wofi --dmenu -i -p "Ghost-Tab OS")
else
  PROMPT_CMD=(dmenu -i -p "Ghost-Tab OS:")
fi

QUERY=$("${PROMPT_CMD[@]}" < /dev/null || true)
[ -z "$QUERY" ] && exit 0

ENC=$(python3 -c 'import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1]))' "$QUERY")
CHOICE=$(curl -s "${API}/api/search?q=${ENC}&limit=30" | python3 -c '
import json, sys
d = json.load(sys.stdin)
for it in d.get("items", []):
    icon = "👻" if it.get("kind") == "ghost_tab" else "🔖"
    title = (it.get("title") or it.get("url") or "").replace("\t", " ")[:75]
    print(f"{icon} {title}  [{it.get(\"domain\",\"\")}]\t{it.get(\"url\",\"\")}")
' | "${PROMPT_CMD[@]}" || true)

[ -z "$CHOICE" ] && exit 0
URL=$(printf '%s' "$CHOICE" | awk -F'\t' '{print $NF}')
[ -n "$URL" ] && xdg-open "$URL" >/dev/null 2>&1 &
