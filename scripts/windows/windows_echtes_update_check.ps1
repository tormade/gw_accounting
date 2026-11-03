# Prueft den Update-Weg wie am Buero-PC: Eine aeltere Version mit Update-Funktion wird
# installiert, findet beim Start das neueste Release im privaten Update-Repo (eingebauter
# Lesezugang, echter Schluessel), und der Test klickt ueber die Windows-Bedienhilfe
# (UI Automation) auf "Jetzt aktualisieren" und "Ja". Danach muss das Programm in der neuen
# Version neu starten und die Daten behalten.
#
# Nur ASCII in dieser Datei: Windows PowerShell 5.1 liest Skripte ohne BOM nicht als UTF-8.
param(
    [Parameter(Mandatory)] [string] $Setup,
    [Parameter(Mandatory)] [string] $Ausgabe,
    [Parameter(Mandatory)] [string] $Erwartet
)

$ErrorActionPreference = "Stop"
$script:Fehler = @()
New-Item -ItemType Directory -Force -Path $Ausgabe | Out-Null
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms, System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class Maus {
    [DllImport("user32.dll")] static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] static extern void mouse_event(uint flags, uint x, uint y, uint daten, IntPtr extra);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr fenster);
    public static void Klick(int x, int y) {
        SetCursorPos(x, y);
        mouse_event(0x0002, 0, 0, 0, IntPtr.Zero);
        mouse_event(0x0004, 0, 0, 0, IntPtr.Zero);
    }
}
"@

$UIA = [System.Windows.Automation.AutomationElement]
$Bereich = [System.Windows.Automation.TreeScope]
$produkt = "Getr$([char]0x00E4)nke Winklmeier"
$programm = Join-Path $env:LOCALAPPDATA "Programs\Winklmeier"
$verknuepfung = Join-Path (Join-Path ([Environment]::GetFolderPath("Programs")) $produkt) "$produkt.lnk"
$daten = Join-Path $env:USERPROFILE ".getraenkeladen_tool"
$eintrag = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\GetraenkeWinklmeier"
$versionsdatei = Join-Path $programm "app\src\getraenkeladen_tool\__init__.py"

function Pruefe([string] $Name, [bool] $Ok, [string] $Detail = "") {
    if ($Ok) { Write-Host "ok     $Name $Detail" }
    else { Write-Host "FEHLER $Name $Detail"; $script:Fehler += $Name }
}

function Foto([string] $Name) {
    $flaeche = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $bild = New-Object System.Drawing.Bitmap $flaeche.Width, $flaeche.Height
    $stift = [System.Drawing.Graphics]::FromImage($bild)
    $stift.CopyFromScreen($flaeche.Location, [System.Drawing.Point]::Empty, $flaeche.Size)
    $bild.Save((Join-Path $Ausgabe "$Name.png"))
    $stift.Dispose(); $bild.Dispose()
}

function Programmfenster {
    Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle } | Select-Object -First 1
}

function Fenster-des-Programms {
    foreach ($prozess in Get-Process pythonw -ErrorAction SilentlyContinue) {
        $bedingung = New-Object System.Windows.Automation.PropertyCondition($UIA::ProcessIdProperty, $prozess.Id)
        foreach ($fenster in $UIA::RootElement.FindAll($Bereich::Children, $bedingung)) { $fenster }
    }
}

# Sucht in allen Fenstern des Programms (auch in Rueckfragen) ein Element, dessen Name zu
# einem der Muster passt (-like). Knoepfe mit Zeilenumbruch im Namen passen ueber "Titel*".
function Element([string[]] $Muster, [int] $Sekunden = 30, [string] $Typ = "") {
    $ende = (Get-Date).AddSeconds($Sekunden)
    do {
        foreach ($fenster in Fenster-des-Programms) {
            foreach ($element in $fenster.FindAll($Bereich::Subtree, [System.Windows.Automation.Condition]::TrueCondition)) {
                $name = $element.Current.Name
                if (-not $name) { continue }
                if ($Typ -and $element.Current.ControlType.ProgrammaticName -ne "ControlType.$Typ") { continue }
                foreach ($m in $Muster) { if ($name -like $m) { return $element } }
            }
        }
        Start-Sleep -Milliseconds 700
    } while ((Get-Date) -lt $ende)
    return $null
}

function Baum([string] $Name) {
    $zeilen = foreach ($fenster in Fenster-des-Programms) {
        foreach ($element in $fenster.FindAll($Bereich::Subtree, [System.Windows.Automation.Condition]::TrueCondition)) {
            "$($element.Current.ControlType.ProgrammaticName)`t$(($element.Current.Name -replace "`r?`n", ' | '))"
        }
    }
    $zeilen | Set-Content -Path (Join-Path $Ausgabe "$Name.txt") -Encoding UTF8
}

# Knoepfe ueber die Bedienhilfe ausloesen; Eintraege der Seitenleiste wie mit der Maus anklicken,
# denn nur ein Klick wechselt dort den Bereich.
function Klicke($Element) {
    if ($Element.Current.ControlType.ProgrammaticName -ne "ControlType.ListItem") {
        try {
            $Element.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
            return
        } catch [System.InvalidOperationException] { }
    }
    $fenster = Programmfenster
    if ($fenster) { [void] [Maus]::SetForegroundWindow($fenster.MainWindowHandle); Start-Sleep -Milliseconds 300 }
    $rahmen = $Element.Current.BoundingRectangle
    [Maus]::Klick([int]($rahmen.X + $rahmen.Width / 2), [int]($rahmen.Y + $rahmen.Height / 2))
}

function Abbruch([string] $Grund) {
    Pruefe $Grund $false
    Foto "abbruch"
    Baum "abbruch_bedienelemente"
    Copy-Item (Join-Path $daten "data\logs\programm.log") $Ausgabe -ErrorAction SilentlyContinue
    exit 1
}

function Oeffne-Einstellungen([string] $Foto) {
    $verwaltung = Element @("Verwaltung*") 20 "ListItem"
    if (-not $verwaltung) { Abbruch "Seitenleiste Verwaltung gefunden" }
    Klicke $verwaltung
    $kachel = Element @("Einstellungen*") 20 "Button"
    if (-not $kachel) { Abbruch "Kachel Einstellungen gefunden" }
    Klicke $kachel
    $stand = Element @("Installiert: Version*") 20
    if (-not $stand) { Abbruch "Bereich Programm-Update sichtbar" }
    Start-Sleep -Seconds 1
    Foto $Foto
    return $stand.Current.Name
}

Write-Host "== Aeltere Version installieren"
Pruefe "Setup endet ohne Fehler" ((Start-Process -FilePath $Setup -ArgumentList "/S" -Wait -PassThru).ExitCode -eq 0)
$vorher = (Get-ItemProperty $eintrag).DisplayVersion
Pruefe "Aeltere Version installiert" ($vorher -and $vorher -ne $Erwartet) $vorher
Pruefe "Lesezugang liegt im Programm" (Test-Path (Join-Path $programm "app\update_zugang.txt"))

Write-Host "== Start: Das Programm sucht selbst nach dem Update"
Start-Process -FilePath $verknuepfung
$fenster = $null
foreach ($versuch in 1..60) {
    Start-Sleep -Seconds 2
    $fenster = Programmfenster
    if ($fenster) { break }
}
if (-not $fenster) { Abbruch "Programmfenster erscheint" }
$altePid = $fenster.Id
# Bis 0.1.2 verschwindet der Hinweis nach 6 Sekunden; massgeblich ist der Bereich in den Einstellungen.
$hinweis = Element @("Neue Programmversion $Erwartet*") 40
Foto "1_start"
Baum "1_bedienelemente_start"
Pruefe "Hinweis beim Start" ([bool] $hinweis) $(if ($hinweis) { $hinweis.Current.Name })

Write-Host "== Verwaltung -> Einstellungen -> Jetzt aktualisieren"
$stand = Oeffne-Einstellungen "2_einstellungen_alt"
Pruefe "Einstellungen zeigen die alte Version" ($stand -like "*$vorher") $stand
$knopf = Element @("Jetzt aktualisieren") 90 "Button"
if (-not $knopf) { Abbruch "Knopf Jetzt aktualisieren sichtbar" }
$angebot = Element @("Neue Version $Erwartet*") 5
Pruefe "Einstellungen melden die neue Version" ([bool] $angebot) $(if ($angebot) { $angebot.Current.Name })
Klicke $knopf
$frage = Element @("Version $Erwartet jetzt installieren*") 300
Foto "3_rueckfrage"
if (-not $frage) { Abbruch "Rueckfrage nach dem Download" }
Pruefe "Download und Signatur ok, Rueckfrage erscheint" $true
$ja = Element @("Ja", "&Ja", "Yes", "&Yes") 10 "Button"
if (-not $ja) { Abbruch "Knopf Ja in der Rueckfrage" }
try { Klicke $ja } catch { Write-Host "Hinweis: Programm schloss sich waehrend des Klicks ($($_.Exception.Message))" }

Write-Host "== Programm schliesst sich, Setup aktualisiert, Programm startet neu"
$zu = $false
foreach ($versuch in 1..60) {
    Start-Sleep -Seconds 1
    if (-not (Get-Process -Id $altePid -ErrorAction SilentlyContinue)) { $zu = $true; break }
}
Pruefe "Programm schliesst sich selbst" $zu
$neu = $null
foreach ($versuch in 1..120) {
    Start-Sleep -Seconds 2
    if ($versuch -eq 4) { Foto "4_update_laeuft" }
    $neu = Programmfenster
    if ($neu -and $neu.Id -ne $altePid -and (Get-ItemProperty $eintrag).DisplayVersion -eq $Erwartet) { break }
    $neu = $null
}
Pruefe "Programm startet nach dem Update neu" ([bool] $neu)
Pruefe "Neue Version eingetragen" ((Get-ItemProperty $eintrag).DisplayVersion -eq $Erwartet) (Get-ItemProperty $eintrag).DisplayVersion
Pruefe "Programmdateien in neuer Version" ((Get-Content $versionsdatei -Raw) -match [regex]::Escape("""$Erwartet""")) $versionsdatei
Pruefe "Daten erhalten" (Test-Path (Join-Path $daten "data\getraenkeladen.db"))
if (-not $neu) { Abbruch "Neue Version laeuft" }

Write-Host "== Neue Version: Stand und Suche von Hand"
Start-Sleep -Seconds 12
$stand = Oeffne-Einstellungen "5_einstellungen_neu"
Pruefe "Einstellungen zeigen die neue Version" ($stand -like "*$Erwartet") $stand
$suchen = Element @("Nach Update suchen") 10 "Button"
if (-not $suchen) { Abbruch "Knopf Nach Update suchen" }
Klicke $suchen
$aktuell = Element @("Das Programm ist aktuell.") 60
Foto "6_programm_aktuell"
Pruefe "Suche von Hand: Programm ist aktuell" ([bool] $aktuell)
$reste = @(Get-ChildItem (Join-Path $daten "updates") -Filter "*.exe" -ErrorAction SilentlyContinue)
Pruefe "Geladenes Setup wieder aufgeraeumt" ($reste.Count -eq 0) "$($reste.Count) Datei(en)"
Pruefe "Kein Startfehler" (-not (Test-Path (Join-Path $daten "startfehler.log")))

Get-Process pythonw -ErrorAction SilentlyContinue | Stop-Process -Force
Copy-Item (Join-Path $daten "data\logs\programm.log") $Ausgabe -ErrorAction SilentlyContinue
Write-Host ""
if ($script:Fehler.Count) {
    Write-Host "$($script:Fehler.Count) Pruefung(en) fehlgeschlagen: $($script:Fehler -join ', ')"
    exit 1
}
Write-Host "Alle Pruefungen bestanden."
