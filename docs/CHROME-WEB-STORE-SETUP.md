# Chrome Web Store Auto-Publish Einrichtung (Einmalig ~10 Min)

Die CI-Pipeline in `.github/workflows/release.yml` enthält bereits den fertigen Job **`publish-chrome-web-store`**. Sobald die 4 GitHub-Secrets hinterlegt sind, lädt jeder neue Release-Tag (`v*`) das Extension-ZIP automatisch in den Chrome Web Store hoch und reicht es zur Veröffentlichung ein — danach aktualisieren Chrome, Comet, Brave und Edge die Erweiterung weltweit vollautomatisch.

---

## Schritt 1 — Chrome Web Store Developer Account & Erst-Upload
1. Öffne https://chrome.google.com/webstore/devconsole und melde dich mit deinem Google-Konto an (einmalige Registrierungsgebühr: **\$5**, 2FA aktivieren).
2. Wähle bei kostenlosen Erweiterungen in der EU den Status **„Non-Trader / Nicht-Händler“** (keine private Wohnadresse öffentlich sichtbar).
3. Klicke **„Neues Element“** und lade das aktuelle `ghost-tab-os-extension-vX.Y.Z.zip` aus den [GitHub Releases](https://github.com/lavornis/ghost-tab-os/releases) hoch.
4. Im Tab **Store-Eintrag**:
   - **Screenshot (`1280×800`):** `docs/store-assets/store-screenshot-1280x800.png` hochladen
   - **Kleine Werbekachel (`440×280`):** `docs/store-assets/store-promo-440x280.png` hochladen
   - **Kategorie:** Produktivität / Workflow & Planung
5. Im Tab **Datenschutz**:
   - **Datenschutzerklärungs-URL:** `https://github.com/lavornis/ghost-tab-os/blob/main/PRIVACY.md`
   - **Datenerhebung:** Keine Nutzerdaten werden erhoben, übertragen oder verkauft (100 % lokal).
   - **Kopierfertige Begründungen der Berechtigungen (EN):**
     - **Single purpose:** `Visual local-first tab manager that discards inactive tabs to save RAM, captures local webpage thumbnails, and restores saved tab constellations.`
     - `tabs` / `tabGroups`: `Read open tabs, natively discard idle tabs to free RAM while keeping them visible, and restore saved tab constellations/groups.`
     - `storage` / `unlimitedStorage`: `Store parked Ghost-Tabs, WebP thumbnails, workspaces, and settings locally in IndexedDB.`
     - `alarms`: `Schedule periodic idle-tab RAM checks and local crash-recovery snapshots.`
     - `sidePanel`: `Display parked Ghost-Tabs alongside the active webpage for 1-click reactivation.`
     - `scripting` / `<all_urls>`: `Capture a local compressed screenshot and short readable text excerpt on demand so parked tabs remain visually recognizable and offline-searchable. No data leaves the device.`
6. Klicke **„Zur Überprüfung einreichen“** (Sichtbarkeit: *Öffentlich* oder *Nicht gelistet*) und notiere deine 32-stellige **Extension-ID** aus der URL des Dashboards (`CWS_EXTENSION_ID`).

---

## Schritt 2 — Google Cloud OAuth-Zugangsdaten erzeugen (~3 Min)
1. Öffne https://console.cloud.google.com/ → neues Projekt (z. B. `ghost-tab-os-publish`) anlegen.
2. Unter **APIs & Dienste → Bibliothek** nach **Chrome Web Store API** suchen und **Aktivieren**.
3. Unter **APIs & Dienste → OAuth-Zustimmungsbildschirm**: Typ **Extern**, Testnutzer = dein eigenes Google-Konto hinzufügen.
4. Unter **APIs & Dienste → Anmeldedaten → Anmeldedaten erstellen → OAuth-Client-ID**:
   - Typ: **Webanwendung**
   - Autorisierte Weiterleitungs-URI: `https://developers.google.com/oauthplayground`
   - **`Client ID`** (`CWS_CLIENT_ID`) und **`Client Secret`** (`CWS_CLIENT_SECRET`) kopieren.
5. Öffne https://developers.google.com/oauthplayground:
   - Oben rechts Zahnrad ⚙️ → **„Use your own OAuth credentials“** aktivieren → Client ID & Client Secret eintragen.
   - Links als Scope eingeben: `https://www.googleapis.com/auth/chromewebstore` → **Authorize APIs** → mit deinem Entwickler-Konto anmelden → **Exchange authorization code for tokens** → **`Refresh token`** (`CWS_REFRESH_TOKEN`) kopieren.

---

## Schritt 3 — Die 4 Secrets per 1 Befehl in GitHub eintragen
Führe im Repository-Ordner einfach aus:

```bash
chmod +x scripts/setup_cws_secrets.sh
./scripts/setup_cws_secrets.sh
```

Fertig! Ab dem nächsten Release-Tag (`git tag vX.Y.Z && git push origin vX.Y.Z`) schiebt GitHub Actions das neue Extension-ZIP vollautomatisch in den Chrome Web Store.
