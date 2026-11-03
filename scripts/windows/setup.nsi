; Windows-Setup fuer Getraenke Winklmeier. Wird von build_setup.py aufgerufen, das
; STAGE_DIR, OUT_FILE, APP_VERSION und ICON_FILE setzt. Laeuft auch auf macOS (makensis).
;
; Installiert ohne Administratorrechte in den Benutzerordner. Daten liegen getrennt
; (%USERPROFILE%\.getraenkeladen_tool und Dokumente\Getränke Winklmeier) und bleiben
; bei Update und Deinstallation erhalten.

Unicode true
SetCompressor /SOLID lzma
RequestExecutionLevel user
ManifestDPIAware true

!include "MUI2.nsh"
!include "FileFunc.nsh"

!define PRODUCT "Getränke Winklmeier"
!define REG_UNINSTALL "Software\Microsoft\Windows\CurrentVersion\Uninstall\GetraenkeWinklmeier"
!define ABLAGE "$DOCUMENTS\${PRODUCT}"
!define PYTHONW "$INSTDIR\python\pythonw.exe"
!define STARTDATEI "$INSTDIR\app\start_winklmeier.pyw"
!define SYMBOL "$INSTDIR\app\assets\app-icon.ico"

Name "${PRODUCT}"
OutFile "${OUT_FILE}"
InstallDir "$LOCALAPPDATA\Programs\Winklmeier"
InstallDirRegKey HKCU "${REG_UNINSTALL}" "InstallLocation"
BrandingText "${PRODUCT} ${APP_VERSION}"

!define MUI_ICON "${ICON_FILE}"
!define MUI_UNICON "${ICON_FILE}"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "${PRODUCT} jetzt starten"
!define MUI_FINISHPAGE_RUN_FUNCTION StarteProgramm

; Update aus dem Programm heraus (/NEUSTART): nur der Fortschritt, keine Klicks.
Var NEUSTART

!define MUI_PAGE_CUSTOMFUNCTION_PRE SeiteBeimUpdateUeberspringen
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_PAGE_CUSTOMFUNCTION_PRE SeiteBeimUpdateUeberspringen
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "German"

; Die Verknuepfung muss das Programm starten, nicht pythonw direkt: Nur sie setzt den
; Ablageordner als Startordner, den das Programm beim ersten Start festschreibt.
Function StarteProgramm
  ExecShell "open" "$SMPROGRAMS\${PRODUCT}\${PRODUCT}.lnk"
FunctionEnd

Function .onInit
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/NEUSTART" $R1
  IfErrors +2
  StrCpy $NEUSTART 1
FunctionEnd

Function SeiteBeimUpdateUeberspringen
  StrCmp $NEUSTART 1 0 +2
  Abort
FunctionEnd

Function .onInstSuccess
  StrCmp $NEUSTART 1 0 +2
  Call StarteProgramm
FunctionEnd

; Das Programm hat das Setup gestartet und schliesst sich gerade. Bis zu 60 Sekunden warten.
!macro WarteAufProgrammende
  StrCmp $NEUSTART 1 0 fertig_gewartet
  IfFileExists "$INSTDIR\python\python311.dll" 0 fertig_gewartet
  StrCpy $1 0
  noch_gesperrt:
    ClearErrors
    FileOpen $0 "$INSTDIR\python\python311.dll" a
    IfErrors 0 geschlossen
    IntOp $1 $1 + 1
    IntCmp $1 120 fertig_gewartet
    Sleep 500
    Goto noch_gesperrt
  geschlossen:
    FileClose $0
  fertig_gewartet:
!macroend

; Ein laufendes Programm sperrt seine DLLs; ein Update wuerde halb durchlaufen.
!macro WarteBisGeschlossen
  IfFileExists "$INSTDIR\python\python311.dll" 0 frei
  pruefen:
    ClearErrors
    FileOpen $0 "$INSTDIR\python\python311.dll" a
    IfErrors gesperrt
    FileClose $0
    Goto frei
  gesperrt:
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "${PRODUCT} ist noch geöffnet. Bitte das Programm schließen und dann „Wiederholen“ wählen." /SD IDCANCEL IDRETRY pruefen
    Abort
  frei:
!macroend

Section "Programm"
  !insertmacro WarteAufProgrammende
  !insertmacro WarteBisGeschlossen

  ; Alte Programmdateien vollstaendig ersetzen; die Daten liegen nicht in diesem Ordner.
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\python"

  SetOutPath "$INSTDIR"
  File /r "${STAGE_DIR}/*"

  CreateDirectory "${ABLAGE}"
  CreateDirectory "$SMPROGRAMS\${PRODUCT}"
  ; SetOutPath bestimmt den Startordner der danach angelegten Verknuepfungen.
  SetOutPath "${ABLAGE}"
  CreateShortCut "$SMPROGRAMS\${PRODUCT}\${PRODUCT}.lnk" "${PYTHONW}" '"${STARTDATEI}"' "${SYMBOL}"
  CreateShortCut "$DESKTOP\${PRODUCT}.lnk" "${PYTHONW}" '"${STARTDATEI}"' "${SYMBOL}"
  CreateShortCut "$SMPROGRAMS\${PRODUCT}\Bedienungsanleitung.lnk" "$INSTDIR\app\Bedienungsanleitung.pdf"
  CreateShortCut "$SMPROGRAMS\${PRODUCT}\Ablageordner.lnk" "${ABLAGE}"
  SetOutPath "$INSTDIR"

  WriteUninstaller "$INSTDIR\Deinstallieren.exe"
  WriteRegStr HKCU "${REG_UNINSTALL}" "DisplayName" "${PRODUCT}"
  WriteRegStr HKCU "${REG_UNINSTALL}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "${REG_UNINSTALL}" "Publisher" "${PRODUCT}"
  WriteRegStr HKCU "${REG_UNINSTALL}" "DisplayIcon" "${SYMBOL}"
  WriteRegStr HKCU "${REG_UNINSTALL}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${REG_UNINSTALL}" "UninstallString" '"$INSTDIR\Deinstallieren.exe"'
  WriteRegDWORD HKCU "${REG_UNINSTALL}" "NoModify" 1
  WriteRegDWORD HKCU "${REG_UNINSTALL}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  !insertmacro WarteBisGeschlossen
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\python"
  Delete "$INSTDIR\Deinstallieren.exe"
  RMDir "$INSTDIR"
  Delete "$DESKTOP\${PRODUCT}.lnk"
  RMDir /r "$SMPROGRAMS\${PRODUCT}"
  DeleteRegKey HKCU "${REG_UNINSTALL}"
  MessageBox MB_OK|MB_ICONINFORMATION "Das Programm wurde entfernt. Datenbank, Sicherungen und Belege bleiben erhalten." /SD IDOK
SectionEnd
