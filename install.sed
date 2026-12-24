[Version]
Class=IExpress
SEDVersion=3

[Options]
PackagePurpose=InstallApp
ShowInstallProgramWindow=0
HideExtractAnimation=1
UseLongFileName=1
InsideCompressed=0
CAB_FixedSize=0
CAB_ResvCodeSigning=0
RebootMode=N
InstallPrompt=%InstallPrompt%
DisplayLicense=%DisplayLicense%
FinishMessage=%FinishMessage%
TargetName=%TargetName%
FriendlyName=%FriendlyName%
AppLaunched=%AppLaunched%
PostInstallCmd=%PostInstallCmd%
AdminQuietInstCmd=
UserQuietInstCmd=
SourceFiles=SourceFiles

[Strings]
InstallPrompt=
DisplayLicense=
FinishMessage=安装完成！容本已启动。
TargetName=E:\App\我的密码本\dist\容本_安装程序.exe
FriendlyName=容本安装程序
AppLaunched=cmd /c install.bat
PostInstallCmd=<None>
FILE0=app\*
FILE1=install.bat

[SourceFiles]
SourceFiles0=E:\App\我的密码本\dist\容本\
[SourceFiles0]
%FILE0%=
SourceFiles1=E:\App\我的密码本\
[SourceFiles1]
%FILE1%=
