# Prueft das Setup auf einem echten Windows: stille Installation, Verknuepfungen, Start
# ueber die Verknuepfung wie beim Anwender, Update, Programmtest und Deinstallation.
param(
    [Parameter(Mandatory)] [string] $Setup,
    [Parameter(Mandatory)] [string] $Ausgabe
)

$ErrorActionPreference = "Stop"
$script:Fehler = @()
New-Item -ItemType Directory -Force -Path $Ausgabe | Out-Null

function Pruefe([string] $Name, [bool] $Ok, [string] $Detail = "") {
    if ($Ok) { Write-Host "ok     $Name $Detail" }
    else { Write-Host "FEHLER $Name $Detail"; $script:Fehler += $Name }
}

function Foto([string] $Name) {
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    $flaeche = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $bild = New-Object System.Drawing.Bitmap $flaeche.Width, $flaeche.Height
    $stift = [System.Drawing.Graphics]::FromImage($bild)
    $stift.CopyFromScreen($flaeche.Location, [System.Drawing.Point]::Empty, $flaeche.Size)
    $bild.Save((Join-Path $Ausgabe "$Name.png"))
    $stift.Dispose(); $bild.Dispose()
}

function Installiere {
    (Start-Process -FilePath $Setup -ArgumentList "/S" -Wait -PassThru).ExitCode
}

$produkt = "Getränke Winklmeier"
$programm = Join-Path $env:LOCALAPPDATA "Programs\Winklmeier"
$startmenue = Join-Path ([Environment]::GetFolderPath("Programs")) $produkt
$verknuepfung = Join-Path $startmenue "$produkt.lnk"
$desktop = Join-Path ([Environment]::GetFolderPath("Desktop")) "$produkt.lnk"
$ablage = Join-Path ([Environment]::GetFolderPath("MyDocuments")) $produkt
$daten = Join-Path $env:USERPROFILE ".getraenkeladen_tool"
$python = Join-Path $programm "python\python.exe"

Write-Host "== Installation"
Pruefe "Setup endet ohne Fehler" ((Installiere) -eq 0)
Pruefe "Programm installiert" (Test-Path (Join-Path $programm "python\pythonw.exe"))
Pruefe "Start-Datei installiert" (Test-Path (Join-Path $programm "app\start_winklmeier.pyw"))
Pruefe "Anleitung installiert" (Test-Path (Join-Path $programm "app\Bedienungsanleitung.pdf"))
Pruefe "Ablageordner angelegt" (Test-Path $ablage)
Pruefe "Verknuepfung Startmenue" (Test-Path $verknuepfung)
Pruefe "Verknuepfung Desktop" (Test-Path $desktop)
Pruefe "Eintrag Apps und Features" (Test-Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\GetraenkeWinklmeier")

$shell = New-Object -ComObject WScript.Shell
$lnk = $shell.CreateShortcut($verknuepfung)
Pruefe "Verknuepfung startet pythonw" ($lnk.TargetPath -like "*\python\pythonw.exe") $lnk.TargetPath
Pruefe "Verknuepfung startet im Ablageordner" ($lnk.WorkingDirectory -eq $ablage) $lnk.WorkingDirectory

Write-Host "== Start ueber die Verknuepfung"
Start-Process -FilePath $verknuepfung
$fenster = $null
foreach ($versuch in 1..60) {
    Start-Sleep -Seconds 2
    $fenster = Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle } | Select-Object -First 1
    if ($fenster) { break }
}
Pruefe "Programmfenster erscheint" ([bool] $fenster) $fenster.MainWindowTitle
Start-Sleep -Seconds 3
Foto "programm_laeuft"
Pruefe "Kein Startfehler" (-not (Test-Path (Join-Path $daten "startfehler.log")))
Pruefe "Datenbank angelegt" (Test-Path (Join-Path $daten "data\getraenkeladen.db"))
Pruefe "Protokoll angelegt" (Test-Path (Join-Path $daten "data\logs\programm.log"))

# In Python vergleichen: Die Ausgabe ueber die Konsole wuerde die Umlaute verfaelschen.
$abfrage = "import sqlite3,sys; sys.exit(0 if sqlite3.connect(sys.argv[1]).execute(""select value from app_settings where key='ablage.arbeitsordner'"").fetchone()[0] == sys.argv[2] else 1)"
& $python -c $abfrage (Join-Path $daten "data\getraenkeladen.db") $ablage
Pruefe "Ablageordner festgeschrieben" ($LASTEXITCODE -eq 0) $ablage

# Sichtbare Fensterkante gegen die Flaeche ueber der Taskleiste.
Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System;
using System.Runtime.InteropServices;
public struct Kanten { public int Links, Oben, Rechts, Unten; }
public static class Dwm {
    [DllImport("dwmapi.dll")]
    public static extern int DwmGetWindowAttribute(IntPtr fenster, int attribut, out Kanten wert, int groesse);
}
"@
$kanten = New-Object Kanten
[void] [Dwm]::DwmGetWindowAttribute($fenster.MainWindowHandle, 9, [ref] $kanten, [System.Runtime.InteropServices.Marshal]::SizeOf($kanten))
$frei = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
# 1 Pixel Spielraum: Windows zaehlt die duenne Randlinie mit, Inhalt verdeckt sie nicht.
Pruefe "Fenster endet ueber der Taskleiste" ($kanten.Unten -le ($frei.Bottom + 1) -and $kanten.Oben -ge $frei.Top) "Fenster $($kanten.Oben)-$($kanten.Unten), frei $($frei.Top)-$($frei.Bottom)"

Write-Host "== Update, waehrend das Programm laeuft"
Pruefe "Setup verweigert Update bei offenem Programm" ((Installiere) -ne 0)
Pruefe "Programm laeuft weiter" ([bool] (Get-Process pythonw -ErrorAction SilentlyContinue))
Get-Process pythonw -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 3

Write-Host "== Update bei geschlossenem Programm"
Pruefe "Update laeuft durch" ((Installiere) -eq 0)
Pruefe "Daten nach Update erhalten" (Test-Path (Join-Path $daten "data\getraenkeladen.db"))

Write-Host "== Programmtest mit dem mitgelieferten Python"
& $python (Join-Path $PSScriptRoot "windows_smoke.py") $Ausgabe
Pruefe "Programmtest bestanden" ($LASTEXITCODE -eq 0)

if ($env:UPDATE_TEST_REPO) {
    Write-Host "== Update aus dem laufenden Programm heraus"
    Start-Process -FilePath $verknuepfung
    foreach ($versuch in 1..60) {
        Start-Sleep -Seconds 2
        if (Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle }) { break }
    }
    $alterStand = Join-Path $programm "app\alter_stand.txt"
    Set-Content -Path $alterStand -Value "alt"
    & $python (Join-Path $PSScriptRoot "windows_update_check.py")
    Pruefe "Update geladen, geprueft, Setup gestartet" ($LASTEXITCODE -eq 0)
    Start-Sleep -Seconds 6
    Pruefe "Setup wartet, bis das Programm zu ist" (Test-Path $alterStand)
    Foto "update_wartet"
    Get-Process pythonw -ErrorAction SilentlyContinue | Stop-Process -Force
    $fenster = $null
    foreach ($versuch in 1..90) {
        Start-Sleep -Seconds 2
        if ($versuch -eq 3) { Foto "update_laeuft" }
        if (Test-Path $alterStand) { continue }
        $fenster = Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle } | Select-Object -First 1
        if ($fenster) { break }
    }
    Pruefe "Alter Programmstand ersetzt" (-not (Test-Path $alterStand))
    Pruefe "Programm startet nach dem Update neu" ([bool] $fenster)
    Foto "nach_update"
    Pruefe "Daten nach dem Update erhalten" (Test-Path (Join-Path $daten "data\getraenkeladen.db"))
    Get-Process pythonw -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep -Seconds 3
}

Write-Host "== Deinstallation"
Start-Process -FilePath (Join-Path $programm "Deinstallieren.exe") -ArgumentList "/S" -Wait
foreach ($versuch in 1..30) {
    if (-not (Test-Path (Join-Path $programm "python"))) { break }
    Start-Sleep -Seconds 2
}
Pruefe "Programm entfernt" (-not (Test-Path (Join-Path $programm "python")))
Pruefe "Verknuepfungen entfernt" (-not (Test-Path $desktop) -and -not (Test-Path $startmenue))
Pruefe "Eintrag entfernt" (-not (Test-Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\GetraenkeWinklmeier"))
Pruefe "Datenbank bleibt erhalten" (Test-Path (Join-Path $daten "data\getraenkeladen.db"))

Copy-Item (Join-Path $daten "data\logs\programm.log") $Ausgabe -ErrorAction SilentlyContinue
Write-Host ""
if ($script:Fehler.Count) {
    Write-Host "$($script:Fehler.Count) Pruefung(en) fehlgeschlagen: $($script:Fehler -join ', ')"
    exit 1
}
Write-Host "Alle Pruefungen bestanden."
