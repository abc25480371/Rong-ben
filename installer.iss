[Setup]
AppName=容本
AppVersion=1.0
DefaultDirName={autopf}\容本
DefaultGroupName=容本
UninstallDisplayIcon={app}\容本.exe
OutputDir=installer
OutputBaseFilename=容本_安装程序
Compression=lzma2
SolidCompression=yes
SetupIconFile=assets\app.ico
PrivilegesRequired=admin

[Tasks]
Name="desktopicon"; Description="创建桌面快捷方式"; GroupDescription="附加图标:"; Flags=checked

[Files]
Source="dist\容本\*"; DestDir="{app}"; Flags=recursesubdirs createallsubdirs

[Icons]
Name="{group}\容本"; Filename="{app}\容本.exe"
Name="{commondesktop}\容本"; Filename="{app}\容本.exe"; Tasks=desktopicon

[Run]
Filename="{app}\容本.exe"; Description="立即启动容本"; Flags=nowait postinstall skipifsilent
