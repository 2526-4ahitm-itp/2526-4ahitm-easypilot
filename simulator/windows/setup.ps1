# EasyPilot Freiflug unter Windows einrichten (einmal, und nach "git pull", wenn sich requirements-freiflug.txt aendert).
#   Rechtsklick -> "Mit PowerShell ausfuehren"   oder   powershell -ExecutionPolicy Bypass -File windows\setup.ps1
# Legt simulator\.venv-win an und installiert requirements-freiflug.txt (ohne torch).
# Optional:  -KI   installiert zusaetzlich torch (CPU) fuer die KI-Modi; das Netz-Modell (models\freefly_nn\best.pt)
#                  muss dann vom Mac kopiert werden (nicht im Repo).
param([switch]$KI, [switch]$NoPause)

$ErrorActionPreference = "Continue"     # Fehler ueber $LASTEXITCODE (pip schreibt Warnungen auf stderr)
$sim = Split-Path -Parent $PSScriptRoot          # ...\simulator
Set-Location $sim

function Done($code) {
    if (-not $NoPause) { Read-Host "Enter zum Schliessen" | Out-Null }
    exit $code
}

# --- Python 3.11 / 3.12 finden (py-Launcher bevorzugt) --------------------------------------------
$python = $null
foreach ($v in "3.12", "3.11", "3.13") {
    try {
        $exe = & py "-$v" -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $exe) { $python = $exe.Trim(); break }
    } catch { }
}
if (-not $python) {
    try {
        $ver = & python -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $ver -in @("3.11", "3.12", "3.13")) { $python = "python" }
    } catch { }
}
if (-not $python) {
    Write-Host ""
    Write-Host "Python 3.11 oder 3.12 nicht gefunden." -ForegroundColor Red
    Write-Host "Installieren:  winget install Python.Python.3.12"
    Write-Host "  oder https://www.python.org/downloads/windows/ (Haken bei 'Add python.exe to PATH' setzen)"
    Write-Host "Danach dieses Skript nochmal starten."
    Done 1
}
Write-Host "Python: $python"

# --- venv + Pakete ------------------------------------------------------------------------------------
$venv = Join-Path $sim ".venv-win"
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) {
    Write-Host "Lege $venv an ..."
    & $python -m venv $venv
    if ($LASTEXITCODE -ne 0) { Write-Host "venv anlegen fehlgeschlagen" -ForegroundColor Red; Done 1 }
}
$vpy = Join-Path $venv "Scripts\python.exe"
& $vpy -m pip install --upgrade pip --quiet
& $vpy -m pip install -r (Join-Path $sim "requirements-freiflug.txt")
if ($LASTEXITCODE -ne 0) { Write-Host "pip install fehlgeschlagen (Internet? Python-Version?)" -ForegroundColor Red; Done 1 }
if ($KI) {
    Write-Host "Installiere torch (CPU) fuer die KI-Modi ..."
    & $vpy -m pip install torch --index-url https://download.pytorch.org/whl/cpu
}

# --- Selbsttest (ohne Fenster) ------------------------------------------------------------------------
Write-Host ""
Write-Host "Selbsttest ..."
& $vpy -m autopilot.freefly --selftest
if ($LASTEXITCODE -ne 0) { Write-Host "Selbsttest fehlgeschlagen (siehe oben)" -ForegroundColor Red; Done 1 }

Write-Host ""
Write-Host "Controller:"
& $vpy -m autopilot.freefly.pad liste

Write-Host ""
Write-Host "Fertig. Starten: windows\Freiflug.bat (Doppelklick). Fernsteuerung kalibrieren: windows\Controller-Kalibrieren.bat" -ForegroundColor Green
Done 0
