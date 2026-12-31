; The Windows setup. build_exe.py runs it with the version filled in; it needs Inno Setup (https://jrsoftware.org/isinfo.php).
#ifndef Version
  #define Version "0.0.0"
#endif
#define Exe "Khoj.exe"

[Setup]
AppId={{7E0E3B0E-6D0C-4D0B-9E5B-2D1D5C0A4B1F}
AppName=Khoj Browser
AppVersion={#Version}
AppVerName=Khoj Browser {#Version}
AppPublisher=Aarav Gupta
AppPublisherURL=https://aarav-cc.netlify.app/
AppSupportURL=https://github.com/aaravgupta0202/khoj_browser/issues
AppUpdatesURL=https://github.com/aaravgupta0202/khoj_browser/releases
VersionInfoVersion={#Version}
DefaultDirName={autopf}\Khoj
DefaultGroupName=Khoj
; always ask for the drive and folder, and show how much space is needed
DisableDirPage=no
DisableWelcomePage=no
DisableProgramGroupPage=yes
AppendDefaultDirName=yes
UsePreviousAppDir=yes
; for this user without an administrator password, or for everyone if that is chosen
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
LicenseFile=..\LICENSE
SetupIconFile=khoj\assets\brand\khoj.ico
UninstallDisplayIcon={app}\{#Exe}
UninstallDisplayName=Khoj Browser
WizardStyle=modern dynamic
WizardImageFile=build\wizard-large.png
WizardSmallImageFile=build\wizard-small.png
WizardImageFileDynamicDark=build\wizard-large.png
WizardSmallImageFileDynamicDark=build\wizard-small.png
Compression=lzma2/max
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
SolidCompression=yes
OutputDir=..\builds
OutputBaseFilename=Khoj-Setup-{#Version}
CloseApplications=yes
RestartApplications=no
ChangesAssociations=yes

[Tasks]
Name: desktopicon; Description: "Put a shortcut on the &desktop"
Name: browser; Description: "List Khoj among the &browsers of Windows, so that it can be the default"

[InstallDelete]
; files of an older version must not stay behind
Type: filesandordirs; Name: "{app}\khoj"
Type: filesandordirs; Name: "{app}\PySide6"

[Files]
Source: "..\builds\Khoj\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Khoj"; Filename: "{app}\{#Exe}"; AppUserModelID: "Khoj.Browser"
Name: "{autodesktop}\Khoj"; Filename: "{app}\{#Exe}"; AppUserModelID: "Khoj.Browser"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\KhojHTML"; ValueType: string; ValueData: "Khoj page"; Flags: uninsdeletekey; Tasks: browser
Root: HKA; Subkey: "Software\Classes\KhojHTML\DefaultIcon"; ValueType: string; ValueData: "{app}\{#Exe},0"; Tasks: browser
Root: HKA; Subkey: "Software\Classes\KhojHTML\shell\open\command"; ValueType: string; ValueData: """{app}\{#Exe}"" ""%1"""; Tasks: browser
Root: HKA; Subkey: "Software\Clients\StartMenuInternet\Khoj"; ValueType: string; ValueData: "Khoj"; Flags: uninsdeletekey; Tasks: browser
Root: HKA; Subkey: "Software\Clients\StartMenuInternet\Khoj\DefaultIcon"; ValueType: string; ValueData: "{app}\{#Exe},0"; Tasks: browser
Root: HKA; Subkey: "Software\Clients\StartMenuInternet\Khoj\shell\open\command"; ValueType: string; ValueData: """{app}\{#Exe}"""; Tasks: browser
Root: HKA; Subkey: "Software\Clients\StartMenuInternet\Khoj\Capabilities"; ValueType: string; ValueName: "ApplicationName"; ValueData: "Khoj"; Tasks: browser
Root: HKA; Subkey: "Software\Clients\StartMenuInternet\Khoj\Capabilities"; ValueType: string; ValueName: "ApplicationDescription"; ValueData: "An open source browser that is easy to use and yours to customise"; Tasks: browser
Root: HKA; Subkey: "Software\Clients\StartMenuInternet\Khoj\Capabilities"; ValueType: string; ValueName: "ApplicationIcon"; ValueData: "{app}\{#Exe},0"; Tasks: browser
Root: HKA; Subkey: "Software\Clients\StartMenuInternet\Khoj\Capabilities\URLAssociations"; ValueType: string; ValueName: "http"; ValueData: "KhojHTML"; Tasks: browser
Root: HKA; Subkey: "Software\Clients\StartMenuInternet\Khoj\Capabilities\URLAssociations"; ValueType: string; ValueName: "https"; ValueData: "KhojHTML"; Tasks: browser
Root: HKA; Subkey: "Software\Clients\StartMenuInternet\Khoj\Capabilities\FileAssociations"; ValueType: string; ValueName: ".html"; ValueData: "KhojHTML"; Tasks: browser
Root: HKA; Subkey: "Software\Clients\StartMenuInternet\Khoj\Capabilities\FileAssociations"; ValueType: string; ValueName: ".htm"; ValueData: "KhojHTML"; Tasks: browser
Root: HKA; Subkey: "Software\RegisteredApplications"; ValueType: string; ValueName: "Khoj"; ValueData: "Software\Clients\StartMenuInternet\Khoj\Capabilities"; Flags: uninsdeletevalue; Tasks: browser

[Run]
Filename: "{app}\{#Exe}"; Description: "Open Khoj"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: dirifempty; Name: "{app}"

[Messages]
WelcomeLabel2=This puts [name/ver] on your computer.%n%nKhoj is a free, open source browser that is easy to use and yours to customise. It was made by Aarav Gupta.%n%nYou can choose the drive and folder on one of the next pages.
SelectDirLabel3=Choose the drive and folder for [name].
FinishedLabel=Khoj is ready. Your bookmarks, history and passwords are kept in the .khoj folder of your user account, and stay there if you uninstall Khoj.
