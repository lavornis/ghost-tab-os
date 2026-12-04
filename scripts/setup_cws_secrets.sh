#!/usr/bin/env bash
# Sets the 4 Chrome Web Store auto-publish secrets in GitHub Actions via `gh`.
set -euo pipefail

REPO="${1:-lavornis/ghost-tab-os}"
echo "=== Ghost-Tab OS — Chrome Web Store Auto-Publish Secrets Setup ($REPO) ==="
echo ""
read -r -p "1/4 CWS_EXTENSION_ID (32-stellige ID aus dem Chrome Web Store Dashboard): " CWS_EXTENSION_ID
read -r -p "2/4 CWS_CLIENT_ID (OAuth Client ID aus Google Cloud Console): " CWS_CLIENT_ID
read -r -s -p "3/4 CWS_CLIENT_SECRET (OAuth Client Secret): " CWS_CLIENT_SECRET; echo ""
read -r -s -p "4/4 CWS_REFRESH_TOKEN (OAuth Refresh Token für chromewebstore Scope): " CWS_REFRESH_TOKEN; echo ""

gh secret set CWS_EXTENSION_ID --repo "$REPO" --body "$CWS_EXTENSION_ID"
gh secret set CWS_CLIENT_ID --repo "$REPO" --body "$CWS_CLIENT_ID"
gh secret set CWS_CLIENT_SECRET --repo "$REPO" --body "$CWS_CLIENT_SECRET"
gh secret set CWS_REFRESH_TOKEN --repo "$REPO" --body "$CWS_REFRESH_TOKEN"

echo ""
echo "✅ Alle 4 Secrets in $REPO gesetzt!"
echo "Ab dem nächsten git tag (v*) veröffentlicht GitHub Actions die Extension automatisch im Chrome Web Store."
