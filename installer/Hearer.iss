#ifndef PythonDir
  #error Specify /DPythonDir=<portable CPython directory>
#endif
#ifndef AppVersion
  #define AppVersion "0.4.1"
#endif

[Setup]
AppId={{8F9D8F56-CBE3-4494-869C-497E6EADD714}
AppName=Hearer
AppVersion={#AppVersion}
AppPublisher=Qwelcer
AppPublisherURL=https://github.com/Qwelcer/hearer
DefaultDirName={localappdata}\Programs\Hearer
DefaultGroupName=Hearer
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=Hearer-Setup-{#AppVersion}-x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\runtime\pythonw.exe

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "{#PythonDir}\*"; DestDir: "{app}\runtime"; Excludes: "*.pyc,*.__pycache__,__pycache__"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\bootstrap.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\desktop.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\desktop_ui\*"; DestDir: "{app}\desktop_ui"; Flags: ignoreversion recursesubdirs
Source: "..\hearer.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\hearer-icon.png"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\data_paths.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\meeting.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\record.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\capture_worker.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\recognition.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\openvino_backend.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userdesktop}\Hearer"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\bootstrap.py"""; WorkingDir: "{app}"; Tasks: desktopicon
Name: "{autoprograms}\Hearer"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\bootstrap.py"""; WorkingDir: "{app}"
Name: "{autoprograms}\Hearer (system audio only)"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\bootstrap.py"" --system-only"; WorkingDir: "{app}"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\bootstrap.py"""; Description: "Hearer"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent
