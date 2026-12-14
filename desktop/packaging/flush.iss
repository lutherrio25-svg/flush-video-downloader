; Inno Setup script untuk build Windows Flush Video Downloader.
;
; Tujuan akhirnya satu file yang bisa di-double-click orang non-teknis:
; flush-<version>-setup.exe. Meng-install ke Program Files (satu prompt UAC,
; machine-wide — di mana program Windows seharusnya hidup), memasang shortcut
; Start Menu, dan MENYIMPAN hasil unduhan di folder Downloads user — lokasi
; software dan lokasi file unduhan sengaja dipisah. State app (daftar tugas)
; hidup di %LOCALAPPDATA%\flush, bukan di folder instalasi.
;
; Build: ISCC.exe /DAppVersion=0.3.0 packaging\flush.iss   (dari folder dist-exe\flush)
;        — versi SELALU datang dari /DAppVersion (dibaca dari exe hasil build),
;          jangan pernah menulis versi mati di script ini.

#define AppName "Flush™ Video Downloader"
#define AppPublisher "STAR Corps Bks"
#define AppExe "flush-window.exe"
#define CliExe "flush.exe"
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{5737EA44-64FB-5AB6-89E8-83555E94B1D1}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
; Version resource (Properties -> Details) untuk setup exe-nya sendiri
VersionInfoVersion={#AppVersion}.0
VersionInfoProductVersion={#AppVersion}
VersionInfoTextVersion={#AppVersion}
VersionInfoCompany={#AppPublisher}
VersionInfoDescription=Flush Video Downloader Installer
VersionInfoProductName={#AppName}
VersionInfoCopyright=Flush™ is a trademark of STAR Corps Bks · MIT License (c) 2026 STAR Corps Bks
AppSupportURL=https://github.com/lutherrio25-svg/flush-video-downloader/issues
; Machine-wide on principle: a program belongs in Program Files, and one UAC prompt at install
; time beats an app that lives invisibly inside a user profile. Data tidak ikut ke sini:
; hasil unduhan ke Downloads user, state ke %LOCALAPPDATA%\flush.
DefaultDirName={autopf}\Flush Video Downloader
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
; Owner mengumpulkan semua installer di D:\Downloads supaya tidak berserakan.
OutputDir=D:\Downloads
OutputBaseFilename=flush-{#AppVersion}-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Ikon yang Windows tampilkan di wizard, Add/Remove Programs, dan di setup.exe.
SetupIconFile=flush.ico
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExe}
ChangesEnvironment=no

[Files]
; Installer mengirim build jendela saja: exe konsol adalah milik skrip/CI, dan
; program yang dibuka dari Start Menu tidak punya urusan menumpahkan terminal.
Source: "..\dist-exe\flush\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion; Excludes: "flush.exe"
; Ekstensi Chrome ikut terbundel supaya user cukup menu Info → Pasang Ekstensi
; (Load unpacked dari folder ini) tanpa perlu clone repo — jalur independen,
; tanpa Chrome Web Store.
Source: "..\..\extension\*"; DestDir: "{app}\extension"; Flags: recursesubdirs createallsubdirs ignoreversion; Excludes: "docs\*"
; Lisensi juga disalin ke tempat yang bisa ditemukan manusia tanpa membongkar
; _internal: MIT proyek ini + lisensi biner pihak ketiga yang dibundel.
Source: "..\LICENSE"; DestDir: "{app}\licenses"; Flags: ignoreversion
Source: "..\THIRD-PARTY-NOTICES.md"; DestDir: "{app}\licenses"; Flags: ignoreversion
Source: "..\licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion recursesubdirs

[InstallDelete]
; Upgrade harus sama dengan instalasi bersih: Inno menimpa file tapi tidak
; menganalisa folder, jadi sisa layout lama bisa hidup selamanya di _internal.
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Run]
Filename: "{app}\{#AppExe}"; Description: "Open {#AppName} now"; Flags: postinstall nowait skipifsilent
