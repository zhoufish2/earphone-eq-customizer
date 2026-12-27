; Inno Setup 6 script for Earphone EQ Customizer
#define MyAppName "Earphone EQ Customizer"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "zhoufish2"
#define MyAppExeName "EarphoneEQCustomizer.exe"

[Setup]
AppId={{7E8A5B2C-4F1D-4D9A-9E3B-1A2C5D8F6B40}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
OutputDir=..\release
OutputBaseFilename=EarphoneEQCustomizer-Setup-v{#MyAppVersion}
SetupIconFile=..\app_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut (创建桌面快捷方式)"; GroupDescription: "Shortcuts:"
Name: "installeapo"; Description: "Install Equalizer APO 1.4.2 audio engine (安装底层音频引擎组件，首次安装必选)"; GroupDescription: "Audio Engine Component:"; Check: not IsEapoInstalled

[Files]
Source: "..\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\redist\EqualizerAPO-x64-1.4.2.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Tasks: installeapo

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Equalizer APO Device Selector"; Filename: "{commonpf64}\EqualizerAPO\DeviceSelector.exe"; WorkingDir: "{commonpf64}\EqualizerAPO"; Check: IsEapoInstalled
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{tmp}\EqualizerAPO-x64-1.4.2.exe"; Parameters: "/S"; StatusMsg: "Installing Equalizer APO 1.4.2 audio engine..."; Flags: waituntilterminated; Tasks: installeapo
Filename: "{commonpf64}\EqualizerAPO\DeviceSelector.exe"; WorkingDir: "{commonpf64}\EqualizerAPO"; Description: "Open Equalizer APO Device Selector (打开耳机绑定器勾选你的蓝牙耳机)"; Flags: nowait postinstall skipifsilent unchecked; Check: IsEapoInstalled
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName} (立即启动通用耳机调音台)"; Flags: nowait postinstall skipifsilent

[Code]
function IsEapoInstalled: Boolean;
begin
  Result := FileExists(ExpandConstant('{commonpf64}\EqualizerAPO\DeviceSelector.exe')) or
            FileExists(ExpandConstant('{commonpf64}\EqualizerAPO\Configurator.exe'));
end;
