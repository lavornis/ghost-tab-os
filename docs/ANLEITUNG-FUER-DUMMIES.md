# Ghost-Tab OS — Die Anleitung für Dummies 👻⚡

<!-- AUTO:VERSION_BADGE:START -->
> **Aktuelle Version:** `v2.0.1` · **Stand:** 26.12.2026 · **Repository:** `https://github.com/lavornis/ghost-tab-os` *(wird automatisch über `scripts/sync_docs.py` & GitHub Actions aktuell gehalten)*
<!-- AUTO:VERSION_BADGE:END -->

> **Für wen ist diese Anleitung?**  
> Für jeden, der regelmäßig **50, 200 oder 1.000 Browser-Tabs offen hat**, Angst hat etwas Wichtiges zu schließen — und sich fragt, warum der Computer plötzlich träge wird, der Lüfter dreht und alles ruckelt.  
> **Null Technik-Vorwissen nötig.** Funktioniert auf **Mac, Windows und Linux**.

---

## 1. Das Problem in 30 Sekunden (und der Trick dahinter)

Stell dir deinen Browser wie deinen **Schreibtisch** vor:
- **Ohne Ghost-Tab OS:** Du legst 200 aufgeschlagene Bücher gleichzeitig auf den Schreibtisch. Irgendwann bricht der Tisch zusammen — genau das passiert im Arbeitsspeicher (RAM) deines Rechners.
- **Mit Ghost-Tab OS:** Auf dem Schreibtisch liegen immer nur die **5–15 Seiten**, die du *gerade jetzt* brauchst. Alle anderen werden mit einem **kleinen Foto (Vorschaubild)** in ein blitzschnelles **Regal („Ghost-Tabs“)** gestellt.
  - Dein Browser verbraucht für die 1.000 geparkten Seiten **0 MB Arbeitsspeicher**.
  - Und weil jede Seite ihr **echtes Mini-Foto** behält, erkennst du sie sofort wieder — und mit **einem Klick** liegt sie in einer halben Sekunde wieder offen vor dir!

---

## 2. Was brauchst du? (2 Stufen — du entscheidest!)

### Stufe 1: Nur die Browser-Erweiterung *(reicht für 90 % aller Nutzer!)*
- **Aufwand:** 1 Minute, kostenlos, kein Konto, keine Cloud.
- **Kann schon fast alles:** Echte Seiten-Vorschaubilder, helles übersichtliches Board, Side Panel, automatischer 2-Stufen-RAM-Schutz, Workspaces, Notizen, Doppelte-Tabs-Aufräumer, automatische Absturz-Sicherung alle 10 Minuten.
- **Läuft in:** Google Chrome, Comet, Brave, Microsoft Edge, Arc, Vivaldi (auf Mac, Windows & Linux).

### Stufe 2: Optionaler „Companion“ *(für Power-Features)*
Nur nötig, wenn du zusätzlich willst:
- **Automatischen Obsidian-Sync** (deine Tabs landen täglich automatisch als saubere, privat markierte Markdown-Notizen in deinem Obsidian-Vault — auch wenn Obsidian gar nicht geöffnet ist!)
- **Systemweite Schnellsuche** außerhalb des Browsers (**Raycast** auf Mac, **PowerShell/Flow Launcher** auf Windows, **Rofi** auf Linux)
- **200.000+ Lesezeichen** blitzschnell durchsuchen & Browser-Lesezeichenleiste entschlacken
- **✨ KI-Assistent & Struktur-Sortierer (Local-First!):** Analysiert deine Tabs auf Zuruf, liefert anklickbare Treffer-Auswahlen und sortiert große Mengen per Vorschau in saubere Workspaces & Tags.
- **KI-Anbindung (MCP)** für Claude Desktop, Cursor, Antigravity oder Hermes

> **🔒 Datenschutz-Tipp zur KI-Anbindung (v2.0):**  
> Für private Browser-Tabs und deinen Verlauf empfehlen wir ausdrücklich ein **kleines bis mittleres lokales Sprachmodell** statt eines Cloud-Anbieters — damit verlässt kein einziger Tab deinen Computer! Bewährte kostenlose Starter:
> - **Mac (Apple Silicon M1–M5):** **oMLX** (z. B. `Qwen4-35B-A3B`, `Qwen3-8B` oder `Gemma-3-12B`)
> - **Mac / Windows / Linux:** **Ollama** (z. B. `qwen3:8b`, `qwen3:4b`, `gemma3:4b` oder `llama3.2:3b`) oder **LM Studio**
> - **Optional (Cloud):** Über die Einstellungen lassen sich auch beliebige OpenAI-kompatible Dienste (z. B. Ollama Cloud, OpenRouter, OpenAI), Google Gemini oder Anthropic Claude testweise anbinden. Im Standard-Modus **„Nur Metadaten“** werden dabei niemals vollständige URLs oder Query-Tokens übertragen.

---

## 3. Schritt-für-Schritt-Installation

### Aktuelle Downloads
<!-- AUTO:DOWNLOAD_LINKS:START -->
- **Chrome Web Store (1-Klick-Installation für Chrome / Comet / Brave / Edge):** [Im Chrome Web Store installieren](https://chromewebstore.google.com/detail/pnhcdbbkpgjloekhmadcnpljadglbgnb)
- **Chrome / Comet / Brave / Edge Extension (ZIP):** [`ghost-tab-os-extension-v2.0.1.zip`](https://github.com/lavornis/ghost-tab-os/releases/latest)
- **Firefox Extension (AMO / Developer Edition / Unpacked):** [`ghost-tab-os-firefox-v2.0.1.zip`](https://github.com/lavornis/ghost-tab-os/releases/latest)
- **macOS Companion (Apple Silicon & Intel):** [`ghost-tab-companion-macos-arm64`](https://github.com/lavornis/ghost-tab-os/releases/latest) / `macos-x64`
- **Windows Companion (64-bit):** [`ghost-tab-companion-windows-x64.exe`](https://github.com/lavornis/ghost-tab-os/releases/latest)
- **Linux Companion (64-bit / ARM64):** [`ghost-tab-companion-linux-x64`](https://github.com/lavornis/ghost-tab-os/releases/latest)
<!-- AUTO:DOWNLOAD_LINKS:END -->

### A) Die Browser-Erweiterung installieren (Mac, Windows & Linux — identisch!)
1. Lade die aktuelle `ghost-tab-os-extension-vX.Y.Z.zip` herunter und **entpacke** den Ordner (Doppelklick auf Mac / „Alle extrahieren“ auf Windows).
2. Öffne in deinem Browser eine neue Registerkarte und tippe oben in die Adressleiste:
   - Chrome / Brave / Edge: `chrome://extensions`
   - Comet: `comet://extensions`
3. Schalte oben rechts den Schalter **„Entwicklermodus“ (Developer mode)** ein.
4. Klicke oben links auf **„Entpackte Erweiterung laden“ (Load unpacked)** und wähle den entpackten Ordner `ghost-tab-os-extension`.
5. **Fertig!** Klicke oben rechts neben der Adressleiste auf das Puzzle-Symbol 🧩 und pinne das **blaue Blitz-Symbol ⚡ (Ghost-Tab OS)** an deine Leiste.

---

### B) Optional: Den Companion installieren (für Obsidian, Launcher, 200k Bookmarks & KI)

#### Auf dem Mac (macOS)
1. Lade `ghost-tab-companion-macos-arm64` *(Apple Silicon M1–M5)* herunter.
2. Terminal öffnen, Quarantäne-Flag entfernen *(weil Open-Source-Binaries ohne teures Apple-Developer-Abo beim ersten Start eine Gatekeeper-Warnung zeigen)* und einmalig installieren:
   ```bash
   chmod +x ~/Downloads/ghost-tab-companion-macos-arm64
   xattr -dr com.apple.quarantine ~/Downloads/ghost-tab-companion-macos-arm64
   ~/Downloads/ghost-tab-companion-macos-arm64 install-companion
   ```
3. **Raycast-Nutzer:** In Raycast unter *Settings → Script Commands → `+`* den Ordner `launchers/macos-raycast` hinzufügen — fertig!

#### Auf Windows (10 / 11)
1. Lade `ghost-tab-companion-windows-x64.exe` herunter (z. B. nach `C:\Tools\ghost-tab\`).
2. **Hinweis zu Windows SmartScreen:** Da dies ein kostenloses Open-Source-Projekt ohne gekauftes EV-Code-Signing-Zertifikat ist, zeigt Windows beim allerersten Start den blauen Warnhinweis *„Der Computer wurde durch Windows geschützt“*.  
   → Klicke dort auf **„Weitere Informationen“** → **„Trotzdem ausführen“**. *(Falls du 100 % sicher sein willst, kannst du vorher unten die `SHA256SUMS.txt`-Prüfsumme vergleichen oder den Companion direkt als lesbaren Python-Quellcode starten: `python companion/cli.py serve`.)*
3. PowerShell öffnen und einmalig ausführen:
   ```powershell
   .\ghost-tab-companion-windows-x64.exe install-companion
   ```
4. Der Companion startet ab sofort automatisch mit Windows, und deine Browser-Erweiterung zeigt unten links automatisch **`🟢 Companion verbunden`** an!
5. Für schnelle Suche aus PowerShell / Flow Launcher liegt `launchers/windows/ghost-tab-search.ps1` bereit.

#### Auf Linux (Ubuntu, Fedora, Arch, Mint …)
1. Lade `ghost-tab-companion-linux-x64` herunter:
   ```bash
   chmod +x ~/Downloads/ghost-tab-companion-linux-x64
   ~/Downloads/ghost-tab-companion-linux-x64 install-companion
   ```
2. Der Companion richtet automatisch einen `systemd --user`-Dienst ein.
3. Rofi/Wofi-Nutzer binden einfach `launchers/linux/ghost-tab-rofi.sh` an ein Tastenkürzel (z. B. `Super+Shift+G`).

---

## 4. Dein Alltag in 60 Sekunden (Die wichtigsten Tricks)

### Die wichtigsten Tastenkürzel
<!-- AUTO:SHORTCUTS:START -->
| Tastenkürzel | Funktion |
|---|---|
| `Alt+Shift+G` | Ghost-Tab Visual Board öffnen |
| `Alt+Shift+F` | Aktuellen Tab sofort mit Screenshot einfrieren |
| `Alt+Shift+X` | Alle inaktiven Fenster einfrieren & RAM freigeben |
| `gt <suchbegriff>` *(Adressleiste)* | Blitzsuche über Live-Tabs & Ghost-Tabs |
<!-- AUTO:SHORTCUTS:END -->

### Die 5 Lieblings-Knöpfe
1. **❄️ Inaktive Fenster einfrieren:** Du hast 8 Fenster offen? Ein Klick — alle 7 Fenster im Hintergrund werden samt Vorschaubildern sicher verpackt und geschlossen. Dein Computer atmet sofort auf!
2. **💤 Inaktive Tabs schlafen legen:** Lässt alle Tabs oben sichtbar, setzt aber ihren Arbeitsspeicher sofort auf 0 MB.
3. **🔥 Öffnen / Auftauen:** Klick auf irgendeine Karte im Visual Board → die Seite geht sofort wieder auf — sogar an der exakten Scroll-Stelle, wo du aufgehört hast!
4. **🔄 Context-Swap (unter „Workspaces“):** Du arbeitest an „Urlaub“ und musst kurz zu „Steuererklärung“? Ein Klick packt dein aktuelles Fenster ein und öffnet alle Tabs des anderen Projekts in einem frischen Fenster — inkl. farbiger Chrome-Tab-Gruppen!
5. **📝 Notiz an eine Karte heften:** Klick auf das Notiz-Symbol einer Karte und schreib dir einen Merksatz („Angebot gilt bis Freitag“) — den findest du später auch über die Suche!

---

## 5. Wie bleiben alle auf dem neuesten Stand? (Auto-Update)

- **Companion (Mac / Windows / Linux):** Ein einziger Befehl holt automatisch die neueste geprüfte Version direkt von GitHub:
  ```bash
  tabos update
  ```
  *(bzw. `ghost-tab-companion update` auf Windows/Linux — inkl. automatischer SHA256-Sicherheitsprüfung!)*
- **Browser-Erweiterung:** Sobald sie im Chrome Web Store veröffentlicht ist, aktualisiert Chrome/Comet/Brave sie **vollautomatisch im Hintergrund**. Bei manueller Installation zeigt der Companion dir automatisch an, wenn eine neue Version bereitsteht.
- **Diese Anleitung selbst:** Wird bei jedem Update automatisch durch unser Build-System aktualisiert, damit Tastenkürzel, Downloads und Funktionen immer zum aktuellen Stand passen.

---

## 6. Häufige Fragen („Hilfe, ich habe Angst etwas zu verlieren!“)

- **Gehen meine Tabs beim Einfrieren verloren?**  
  **Nein!** Jeder Tab wird erst sicher in deiner lokalen Datenbank gespeichert und **erst danach** im Browser geschlossen. Zusätzlich macht die Erweiterung alle 10 Minuten automatisch eine Absturz-Sicherung (*🛡 Crash-Recovery*).
- **Werden meine besuchten Seiten in irgendeine Cloud hochgeladen?**  
  **Nein, niemals!** 100 % deiner Tabs, Screenshots, Notizen und Lesezeichen bleiben ausschließlich lokal auf deiner eigenen Festplatte. Kein Konto, kein Abo, kein Tracking.
- **Was ist, wenn ich meinen Obsidian-Vault mit anderen teile oder auf GitHub sichere?**  
  **Schutz eingebaut:** Jeder erzeugte Obsidian-Tab-Digest bekommt automatisch `private: true`, `publish: false` und `dg-publish: false` im Kopfbereich (damit Obsidian Publish / Digital Garden ihn nicht veröffentlicht), eine eigene `.gitignore` im Ordner `Ghost-Tabs/` verhindert versehentliches Git-Teilen, und geheime URL-Parameter (`?token=...`, `?key=...`, `?auth=...`) werden automatisch durch `REDACTED` ersetzt. Außerdem kannst du in `~/.tab-os/config.json` unter `obsidian_exclude_domains` beliebige sensible Domains komplett vom Export ausschließen!
- **Kann ich prüfen, ob eine heruntergeladene Datei echt & unverändert ist?**  
  Ja! Jedes Release enthält eine `SHA256SUMS.txt` sowie eine kryptografische GitHub-Build-Attestation (`gh attestation verify <datei> --owner lavornis`).
- **Was passiert mit laufender Musik / YouTube / angepinnten Chats?**  
  In den Einstellungen sind „Angepinnte Tabs schützen“ und „Tabs mit Audio/Video schützen“ standardmäßig aktiviert — außerdem kannst du jede beliebige Website (z. B. Gmail, WhatsApp Web) auf die **Whitelist** setzen.
- **Es ist mir zu dunkel / zu hell!**  
  Oben rechts im Visual Board einfach auf **`🌙` / `☀️`** klicken — deine Einstellung wird gespeichert.
