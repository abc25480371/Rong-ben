# 我的密码本 (Password Vault)

一个用 Python + Flet 写的本地密码管理软件，**一套代码同时构建 Windows 电脑版 和 Android 手机版**。
设计参考 GitHub 高星项目 KeePassXC（29.5k 星）：完全离线、本地加密、不联网。

## 功能

- 打开软件必须先输入**主密码**（首次使用需设置主密码）。
- 支持多个独立密码库；屏幕顶部点头像即可切换 / 锁定库，头像右边显示当前库名。
- 记录每个账户的：标题、账号、密码、登录网址、备注。
- 支持搜索（按标题 / 账号 / 备注 / 网址过滤）。
- 一键复制账号 / 密码；密码默认打码，点眼睛图标才显示。
- 内置**随机强密码生成器**（16 位，含大小写+数字+符号）。
- 新增 / 编辑 / 删除，删除前二次确认。
- 外观可自定义：主题色用 **RGB 色盘**任意调，左右两栏背景色分别设置，
  还可以选一张图片当背景并调节它的透明度（文字始终压在图片上层，不影响阅读）。
- 库可一键加密导出 / 明文导出（.txt 里密码是明文的，注意保存位置），
  导入时只需选中之前导出的文件，不用再取名和设密码。
- 所有数据用 **AES-256-GCM** 加密后才写入本地文件，主密码本身永不保存。

## 安全原理（和 KeePassXC 同级）

1. 主密码通过 **PBKDF2-HMAC-SHA256**（随机 salt + 48 万次迭代）派生 32 字节密钥。
2. 整个密码库 JSON 用 **AES-256-GCM** 加密；GCM 自带完整性校验，文件被篡改会直接拒绝解密。
3. 每次保存都换新的随机 nonce，避免重用。
4. 数据库文件位置：`用户目录/.pwvault/vault.dat`（例如 `C:\Users\你\.pwvault\vault.dat`）。
5. 全程不联网、不上传任何数据。

> 重要：主密码一旦忘记，没有任何办法找回（这正是它安全的原因）。请务必记牢，并定期备份 `vault.dat`。

---

## 一、电脑版（Windows）运行

### 方式 A：在 PyCharm 里运行（推荐你现在用的方式）

1. 用 PyCharm 打开本文件夹 `password_vault`。
2. 配置一个 Python 解释器（建议 Python 3.11 及以上）。
3. 打开终端，安装依赖：
   ```
   pip install -r requirements.txt
   ```
4. 右键 `main.py` → Run，即可打开窗口。
   （首次启动 Flet 会自动下载一次桌面运行时，需联网，耐心等几十秒。）

### 方式 B：命令行运行

```
cd password_vault
pip install -r requirements.txt
python main.py
```

### 打包成独立 exe（发给别人双击即用）

```
pip install flet
flet pack main.py --name "我的密码本" --product "PasswordVault"
```
打包产物在 `dist/` 目录下。

---

## 二、手机版（Android）打包成 APK

同一份 `main.py` 不需要改，Flet 可以直接打包成安卓安装包。前置条件：

1. 安装 **Flutter SDK**（需要 Android 工具链）。
2. 安装 **Android Studio**，并装好 Android SDK / 平台工具，接受许可：
   ```
   flutter doctor --android-licenses
   ```
3. 确保环境变量里能找到 Java（JDK 17）。

打包命令：
```
cd password_vault
flet build apk
```
产物在 `build\apk\` 目录下，把 `app-release.apk` 传到手机安装即可。

> 想在手机上实时调试：手机和电脑连同一 Wi-Fi，运行 `flet run --android`，手机装好 Flet 调试器后可直接预览。

iOS 同理用 `flet build ipa`（需 macOS + Xcode）。

---

## 文件说明

| 文件 | 作用 |
|------|------|
| `main.py` | 程序入口与全部界面（登录 / 列表 / 编辑） |
| `crypto.py` | 加密核心：PBKDF2 派生密钥 + AES-256-GCM 加解密 |
| `requirements.txt` | 依赖清单 |
| `test_logic.py` | 加密逻辑自测（可直接 `python test_logic.py`） |

## 自测

```
python test_logic.py     # 验证加解密、错误密码拒绝、篡改检测
```
