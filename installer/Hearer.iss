#ifndef PythonDir
  #error Specify /DPythonDir=<portable CPython directory>
#endif
#ifndef AppVersion
  #define AppVersion "0.6.0"
#endif

[Setup]
AppId={{8F9D8F56-CBE3-4494-869C-497E6EADD714}
#ifdef SmokeTest
Uninstallable=no
CreateUninstallRegKey=no
UsePreviousAppDir=no
#endif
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
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
SetupIconFile=Hearer.ico
UninstallDisplayIcon={app}\Hearer.ico

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "Hearer.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#PythonDir}\*"; DestDir: "{app}\runtime-cpu"; Excludes: "*.pyc,__pycache__,\Lib\site-packages,\Scripts,\include,\libs,\vcruntime*.dll"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#CpuSite}\*"; DestDir: "{app}\runtime-cpu\Lib\site-packages"; Flags: ignoreversion recursesubdirs
Source: "{#CpuSite}\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v7.1.exe"; DestDir: "{app}\runtime-cpu"; DestName: "ffmpeg.exe"; Flags: ignoreversion
Source: "{#VcDir}\*.dll"; DestDir: "{app}\runtime-cpu"; Flags: ignoreversion
Source: "..\bootstrap.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\desktop.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\wpf_bridge.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\.cache\installer\wpf\*"; DestDir: "{app}\wpf"; Flags: ignoreversion recursesubdirs
Source: "..\hearer.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\icon.png"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\data_paths.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\meeting.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\record.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\capture_worker.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\recognition.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\openvino_backend.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion

#ifndef SmokeTest
[Icons]
Name: "{userdesktop}\Hearer"; Filename: "{app}\runtime-cpu\pythonw.exe"; Parameters: "-E -s -B ""{app}\bootstrap.py"""; WorkingDir: "{app}"; IconFilename: "{app}\Hearer.ico"; Tasks: desktopicon
Name: "{autoprograms}\Hearer"; Filename: "{app}\runtime-cpu\pythonw.exe"; Parameters: "-E -s -B ""{app}\bootstrap.py"""; WorkingDir: "{app}"; IconFilename: "{app}\Hearer.ico"
Name: "{autoprograms}\Hearer (system audio only)"; Filename: "{app}\runtime-cpu\pythonw.exe"; Parameters: "-E -s -B ""{app}\bootstrap.py"" --system-only"; WorkingDir: "{app}"; IconFilename: "{app}\Hearer.ico"

#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Run]
Filename: "{app}\runtime-cpu\pythonw.exe"; Parameters: "-E -s -B ""{app}\bootstrap.py"""; Description: "Hearer"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent
