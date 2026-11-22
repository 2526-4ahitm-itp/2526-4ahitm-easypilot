# EasyPilot Freiflug als richtiges Programm installieren: .exe bauen, nach C:\Spiele\EasyPilotFreiflug kopieren,
# Startmenue-Ordner "EasyPilot Freiflug" und Desktop-Verknuepfung mit Icon anlegen.
#   powershell -ExecutionPolicy Bypass -File windows\install.ps1            (vorher einmal setup.ps1)
#   -Ziel <Ordner>   anderer Installationsordner      -OhneBuild   vorhandenes dist\EasyPilotFreiflug nehmen
# Spielstand und Kalibrierung liegen in %APPDATA%\EasyPilotFreiflug und bleiben beim Neu-Installieren erhalten.
param([string]$Ziel = "C:\Spiele\EasyPilotFreiflug", [switch]$OhneBuild)

$ErrorActionPreference = "Stop"
$sim = Split-Path -Parent $PSScriptRoot          # ...\simulator
Set-Location $sim
$dist = Join-Path $sim "dist\EasyPilotFreiflug"

if (-not $OhneBuild) {
    $vpy = Join-Path $sim ".venv-win\Scripts\python.exe"
    if (-not (Test-Path $vpy)) { throw "Noch nicht eingerichtet: zuerst windows\setup.ps1 ausfuehren." }
    & $vpy -m pip install --quiet pyinstaller pillow
    & $vpy -m PyInstaller --noconfirm --log-level WARN windows\freiflug.spec
    if ($LASTEXITCODE -ne 0) { throw "Build fehlgeschlagen ($LASTEXITCODE)" }
}
if (-not (Test-Path (Join-Path $dist "EasyPilotFreiflug.exe"))) { throw "Keine .exe in $dist" }

# Laeuft das Spiel aus dem Zielordner, liesse es sich nicht ueberschreiben
$exe = Join-Path $Ziel "EasyPilotFreiflug.exe"
if (Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe }) {
    throw "Der Freiflug laeuft gerade aus $Ziel - erst beenden, dann nochmal."
}

Write-Host "Kopiere nach $Ziel ..."
New-Item -ItemType Directory -Force $Ziel | Out-Null
if (Test-Path (Join-Path $Ziel "_internal")) { Remove-Item -Recurse -Force (Join-Path $Ziel "_internal") }
Copy-Item -Recurse -Force "$dist\*" $Ziel
Copy-Item -Force windows\exe\*.bat $Ziel
Copy-Item -Force ..\README-FREIFLUG.md $Ziel
Copy-Item -Force windows\freiflug.ico $Ziel

$shell = New-Object -ComObject WScript.Shell
$ico = Join-Path $Ziel "freiflug.ico"
function New-Link($pfad, $programm, $argumente, $info) {
    # Nicht $ziel nennen: PowerShell unterscheidet keine Gross-/Kleinschreibung, das wuerde $Ziel (Ordner) verdecken
    $l = $shell.CreateShortcut($pfad)
    $l.TargetPath = $programm
    $l.Arguments = $argumente
    $l.WorkingDirectory = $Ziel
    $l.IconLocation = "$ico,0"
    $l.Description = $info
    $l.Save()
}

$menu = Join-Path ([Environment]::GetFolderPath("Programs")) "EasyPilot Freiflug"
if (Test-Path $menu) { Remove-Item -Recurse -Force $menu }
New-Item -ItemType Directory -Force $menu | Out-Null
New-Link (Join-Path $menu "EasyPilot Freiflug.lnk") $exe "" "FPV-Drohnen-Simulator (Vollbild, F = Fenster)"
New-Link (Join-Path $menu "Freiflug im Fenster.lnk") $exe "--window --size 1600x900" "Freiflug im Fenster starten"
New-Link (Join-Path $menu "Controller kalibrieren.lnk") (Join-Path $Ziel "Controller-Kalibrieren.bat") "" "Fernsteuerung einmal kalibrieren"
New-Link (Join-Path $menu "Spielstand sichern.lnk") (Join-Path $Ziel "Spielstand-Sichern.bat") "" "Bestzeiten und Geister als ZIP in Dokumente sichern"
New-Link (Join-Path $menu "Spielstand laden.lnk") (Join-Path $Ziel "Spielstand-Laden.bat") "" "Spielstand-ZIP von einem anderen PC laden"
New-Link (Join-Path ([Environment]::GetFolderPath("Desktop")) "EasyPilot Freiflug.lnk") $exe "" "FPV-Drohnen-Simulator"

Write-Host ""
Write-Host "Fertig: Startmenue -> EasyPilot Freiflug, und auf dem Desktop." -ForegroundColor Green
Write-Host "An die Taskleiste: Spiel starten, Rechtsklick aufs Icon in der Taskleiste -> 'An Taskleiste anheften'."
