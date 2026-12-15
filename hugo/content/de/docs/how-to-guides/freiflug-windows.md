---
title: Freiflug unter Windows starten
weight: 10
---

Voraussetzung: Windows 10/11, Git und Python 3.12. Fehlt etwas, in PowerShell:
`winget install Git.Git` und `winget install Python.Python.3.12`, danach ein neues Fenster öffnen.

{{% steps %}}

### Repo holen und einrichten

```powershell
git clone https://github.com/2526-4ahitm-itp/2526-4ahitm-easypilot.git
cd 2526-4ahitm-easypilot\simulator
powershell -ExecutionPolicy Bypass -File windows\setup.ps1
```

`setup.ps1` legt `simulator\.venv-win` an, installiert `requirements-freiflug.txt` und macht einen
Selbsttest.

### Starten

`simulator\windows\Freiflug.bat` doppelklicken. Der Sim startet im Vollbild, Taste F wechselt ins
Fenster. Fehlermeldungen zeigt `Freiflug-Konsole.bat --window`.

### Fernsteuerung kalibrieren

DJI FPV RC 3 per USB-C-Datenkabel anstecken, dann im Menü „Fernsteuerung kalibrieren …“ wählen
oder `simulator\windows\Controller-Kalibrieren.bat` starten und den Anweisungen folgen.

### Optional: als Programm installieren

`simulator\windows\Installieren.bat` baut die `.exe`, kopiert sie nach `C:\Spiele\EasyPilotFreiflug`
und legt Startmenü-Eintrag und Desktop-Verknüpfung an. Nach `git pull` einfach nochmal ausführen.

{{% /steps %}}

Steuerung, Spielstand sichern/laden und Fehlerbehebung: `README-FREIFLUG.md` im Repo-Wurzelverzeichnis.
