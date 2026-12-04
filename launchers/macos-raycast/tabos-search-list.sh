#!/bin/bash

# Required parameters:
# @raycast.schemaVersion 1
# @raycast.title Ghost-Tab: Suche (Liste)
# @raycast.mode fullOutput

# Optional parameters:
# @raycast.icon 🔍
# @raycast.packageName Ghost-Tab OS
# @raycast.argument1 { "type": "text", "placeholder": "Suchbegriff..." }

"$HOME/.local/bin/tabos" search "$1" --limit 25
