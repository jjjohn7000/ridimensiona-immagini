; Script di Inno Setup: crea RidimensionaImmagini_Setup.exe a partire dalla cartella dist\RidimensionaImmagini.
; Si usa con:  ISCC.exe /DVersione=0.11.0 /DNomeVersione="0.11 beta" RidimensionaImmagini.iss
#ifndef Versione
  #define Versione "0.0.0"
#endif
#ifndef NomeVersione
  #define NomeVersione Versione
#endif

[Setup]
AppId={{6F1B7A0E-3C52-4D0B-9E4B-2B7C0B1A5D31}
AppName=Ridimensiona Immagini
AppVersion={#NomeVersione}
VersionInfoVersion={#Versione}
AppPublisher=Giovanni Orlando
AppPublisherURL=https://github.com/jjjohn7000/ridimensiona-immagini
DefaultDirName={localappdata}\Programs\Ridimensiona Immagini
DefaultGroupName=Ridimensiona Immagini
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=RidimensionaImmagini_Setup
SetupIconFile=RidimensionaImmagini.ico
UninstallDisplayIcon={app}\RidimensionaImmagini.exe
UninstallDisplayName=Ridimensiona Immagini
Compression=lzma2/ultra
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
UsePreviousTasks=yes
ShowLanguageDialog=no
LicenseFile=LICENSE

[Languages]
Name: "italiano"; MessagesFile: "compiler:Languages\Italian.isl"

[Tasks]
Name: "desktopicon"; Description: "Crea un'icona sul desktop"; GroupDescription: "Collegamenti:"

[Files]
Source: "dist\RidimensionaImmagini\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Ridimensiona Immagini"; Filename: "{app}\RidimensionaImmagini.exe"
Name: "{autodesktop}\Ridimensiona Immagini"; Filename: "{app}\RidimensionaImmagini.exe"; Tasks: desktopicon

[Run]
; Al termine di un'installazione normale: casella "Avvia Ridimensiona Immagini"
Filename: "{app}\RidimensionaImmagini.exe"; Description: "Avvia Ridimensiona Immagini"; Flags: nowait postinstall skipifsilent
; Dopo un aggiornamento automatico (avviato dal programma con /RELAUNCH=1): riapre il programma
Filename: "{app}\RidimensionaImmagini.exe"; Flags: nowait runasoriginaluser; Check: RiapriProgramma

[Code]
function RiapriProgramma: Boolean;
begin
  Result := ExpandConstant('{param:RELAUNCH|0}') = '1';
end;
