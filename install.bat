@echo off
chcp 65001 >nul
echo ================ 容本 安装程序 ================
echo.

set INSTALL_DIR=%PROGRAMFILES%\容本
set DESKTOP=%USERPROFILE%\Desktop

echo 正在安装到 %INSTALL_DIR% ...
if exist "%INSTALL_DIR%" rmdir /s /q "%INSTALL_DIR%"
xcopy /e /i /y "%~dp0app" "%INSTALL_DIR%" >nul

echo 正在创建桌面快捷方式 ...
powershell -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut('%DESKTOP%\容本.lnk'); $s.TargetPath = '%INSTALL_DIR%\容本.exe'; $s.IconLocation = '%INSTALL_DIR%\容本.exe,0'; $s.Save()"

echo 正在创建开始菜单快捷方式 ...
set STARTMENU=%APPDATA%\Microsoft\Windows\Start Menu\Programs\容本
if not exist "%STARTMENU%" mkdir "%STARTMENU%"
powershell -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut('%STARTMENU%\容本.lnk'); $s.TargetPath = '%INSTALL_DIR%\容本.exe'; $s.IconLocation = '%INSTALL_DIR%\容本.exe,0'; $s.Save()"

echo.
echo 安装完成！
echo.
echo 启动容本...
start "" "%INSTALL_DIR%\容本.exe"
