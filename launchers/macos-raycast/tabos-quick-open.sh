#!/bin/bash

# Required parameters:
# @raycast.schemaVersion 1
# @raycast.title Ghost-Tab: Suchen & Auftauen
# @raycast.mode silent

# Optional parameters:
# @raycast.icon 🔥
# @raycast.packageName Ghost-Tab OS
# @raycast.argument1 { "type": "text", "placeholder": "Tab oder Bookmark suchen..." }

"$HOME/.local/bin/tabos" search "$1" --limit 1 --open-first
