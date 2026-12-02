# Stellt den Bildschirm des Windows-Test-Rechners auf 1920 x 1080 (Standard dort: 1024 x 768),
# damit die Oberflaechen-Pruefung realistische Bueroschirme nachbildet. Die Windows-Skalierung
# (125 %, 150 %) simuliert danach QT_SCALE_FACTOR.
param([int]$Breite = 1920, [int]$Hoehe = 1080)

Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Anzeige {
  [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Ansi)]
  public struct DEVMODE {
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)] public string dmDeviceName;
    public short dmSpecVersion; public short dmDriverVersion; public short dmSize; public short dmDriverExtra;
    public int dmFields; public int dmPositionX; public int dmPositionY; public int dmDisplayOrientation;
    public int dmDisplayFixedOutput; public short dmColor; public short dmDuplex; public short dmYResolution;
    public short dmTTOption; public short dmCollate;
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)] public string dmFormName;
    public short dmLogPixels; public int dmBitsPerPel; public int dmPelsWidth; public int dmPelsHeight;
    public int dmDisplayFlags; public int dmDisplayFrequency; public int dmICMMethod; public int dmICMIntent;
    public int dmMediaType; public int dmDitherType; public int dmReserved1; public int dmReserved2;
    public int dmPanningWidth; public int dmPanningHeight;
  }
  [DllImport("user32.dll")] public static extern int EnumDisplaySettings(string name, int mode, ref DEVMODE dm);
  [DllImport("user32.dll")] public static extern int ChangeDisplaySettings(ref DEVMODE dm, int flags);
  public static int Setze(int breite, int hoehe) {
    DEVMODE dm = new DEVMODE();
    dm.dmSize = (short)Marshal.SizeOf(typeof(DEVMODE));
    EnumDisplaySettings(null, -1, ref dm);
    dm.dmPelsWidth = breite;
    dm.dmPelsHeight = hoehe;
    dm.dmFields = 0x80000 | 0x100000;
    return ChangeDisplaySettings(ref dm, 0);
  }
}
"@

$ergebnis = [Anzeige]::Setze($Breite, $Hoehe)
Write-Host "ChangeDisplaySettings: $ergebnis (0 = ok)"
Start-Sleep -Seconds 2
Add-Type -AssemblyName System.Windows.Forms
$bildschirm = [System.Windows.Forms.Screen]::PrimaryScreen
Write-Host "Bildschirm jetzt: $($bildschirm.Bounds.Width) x $($bildschirm.Bounds.Height), nutzbar $($bildschirm.WorkingArea)"
