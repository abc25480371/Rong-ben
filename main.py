"""
我的密码本 (Password Vault)
===========================
一套代码同时跑 Windows 桌面 和 Android 手机（Flet 1.x）。
- 支持多个独立密码库（类似 QQ 多账号），每个库有自己的名字和密码；
- 登录界面参考微信/QQ：居中卡片、圆形头像选库、圆角输入框；
- 所有账号密码用 AES-256-GCM 加密后存于本地文件，全程不联网。

运行：python main.py
"""
from __future__ import annotations

import asyncio
import datetime
import json
import time
import ssl
from pathlib import Path

# 禁用 SSL 证书验证（防止虚拟机/旧系统根证书缺失导致启动失败）
ssl._create_default_https_context = ssl._create_unverified_context

# PyInstaller：把内置的 flet 客户端复制到缓存目录，避免运行时联网下载
import sys, os, ctypes, shutil
if getattr(sys, 'frozen', False):
    _mei = Path(sys._MEIPASS)
    # flet 客户端在 _internal/flet_desktop/app/flet
    _bundled_client = _mei / "flet_desktop" / "app" / "flet"
    if _bundled_client.exists():
        _cache_dir = Path.home() / ".flet" / "client" / "flet-desktop-full-1.0.5"
        if not _cache_dir.exists():
            _cache_dir.mkdir(parents=True, exist_ok=True)
            # 复制客户端文件
            for item in _bundled_client.iterdir():
                dst = _cache_dir / item.name
                if item.is_dir():
                    shutil.copytree(item, dst, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, dst)
            (_cache_dir / ".last-used").touch()
    # 把临时解压目录设为隐藏
    try:
        ctypes.windll.kernel32.SetFileAttributesW(str(_mei), 0x02)
    except Exception:
        pass

import flet as ft

from flet.controls.base_control import control
from flet.controls.services.service import Service

from crypto import (
    Entry,
    VaultError,
    create_vault,
    unlock_vault,
    encrypt_entries,
    generate_password,
    make_qr_png,
    build_text_qr,
    parse_text_qr,
    text_qr_byte_length,
    QR_TEXT_MAX_BYTES,
)


# 原生相机扫码扩展（Flutter 包 qr_scanner）尚未随 APK 打包：
# 此开关先置 False，近期打包仍走「粘贴文本」导入；待 Dart 扩展编译进
# APK 并在真机验证后，再改为 True 以启用「相机扫码」按钮。
NATIVE_SCANNER_ENABLED = False


@control("QrScanner")
class QrScanner(Service):
    """原生相机扫码服务。

    移动端由配套的 Flutter 扩展包 ``qr_scanner`` 提供实现：唤起相机识别
    二维码，把原始文本回传 Python。桌面端 / 未装载扩展时不构造本实例；
    调用方必须 try/except，并回退到「粘贴文本」导入。
    """

    async def scan(self) -> str | None:
        """唤起相机扫码。

        Returns:
            识别到的原始文本；用户取消或无结果时返回 ``None``。
        """
        result = await self._invoke_method("scan_qr", timeout=30)
        if isinstance(result, dict):
            return result.get("text") or None
        if isinstance(result, str):
            return result
        return None


# ---------- 数据目录（在 main() 里按平台初始化） ----------
BASE_DIR: Path | None = None
VAULTS_DIR: Path | None = None
LEGACY_FILE: Path | None = None


def setup_storage(page: ft.Page) -> None:
    """根据平台选择可写的数据目录。"""
    global BASE_DIR, VAULTS_DIR, LEGACY_FILE
    plat = str(page.platform)
    if "ANDROID" in plat or "IOS" in plat:
        # 移动平台：Path.home() 不可写，用 app 私有目录（cwd 通常是 files 目录）
        candidates = [Path.cwd() / ".pwvault"]
        import tempfile
        candidates.append(Path(tempfile.gettempdir()) / ".pwvault")
        base = None
        for c in candidates:
            try:
                c.mkdir(parents=True, exist_ok=True)
                t = c / ".wtest"
                t.write_bytes(b"x")
                t.unlink()
                base = c
                break
            except Exception:
                continue
        BASE_DIR = base or (Path.cwd() / ".pwvault")
    else:
        BASE_DIR = Path.home() / ".pwvault"
    VAULTS_DIR = BASE_DIR / "vaults"
    LEGACY_FILE = BASE_DIR / "vault.dat"
    VAULTS_DIR.mkdir(parents=True, exist_ok=True)

PRIMARY = ft.Colors.BLUE_600  # 主题色，会被用户选择覆盖
INPUT_BG = "#F2F3F7"

# 库头像可选颜色
AVATAR_COLORS = ["#5C6BC0", "#26A69A", "#66BB6A", "#FFA726",
                 "#EF5350", "#AB47BC", "#42A5F5", "#8D6E63"]
AVATAR_EMOJIS = ["🔐", "📝", "🏦", "💳", "🌐", "📧", "🎮", "🗝️", "⭐", "💼"]


def _avatar_cfg_path() -> Path:
    return BASE_DIR / "avatars.json"


def load_avatar_cfg() -> dict:
    try:
        import json
        return json.loads(_avatar_cfg_path().read_text("utf-8"))
    except Exception:
        return {}


def save_avatar_cfg(cfg: dict) -> None:
    try:
        import json
        _avatar_cfg_path().write_text(json.dumps(cfg, ensure_ascii=False), "utf-8")
    except Exception:
        pass

# 可选主题色（全部用 RGB 十六进制，方便与色盘互通）
THEME_COLORS = {
    "蓝": "#2196F3",
    "青": "#009688",
    "绿": "#43A047",
    "紫": "#8E24AA",
    "橙": "#FB8C00",
    "红": "#F4511E",
    "棕": "#8D6E63",
}
DEFAULT_THEME = "蓝"
DEFAULT_LEFT_BG = "#FFFFFF"
DEFAULT_RIGHT_BG = "#F7F8FA"

# 内容模板：名字 → [(字段名, 类型), ...]  类型: text / password / longtext
TEMPLATES = {
    "账号密码": [("账号", "text"), ("密码", "password"), ("登录网址", "text"), ("备注", "longtext")],
    "银行卡": [("卡号", "text"), ("开户银行", "text"), ("有效期", "text"), ("CVV", "password"), ("备注", "longtext")],
    "笔记备忘": [("内容", "longtext")],
    "自定义": [],
}
DEFAULT_TEMPLATE = "账号密码"


def load_settings() -> dict:
    """读取外观配置（主题色 / 左右背景色 / 背景图片与透明度）。"""
    cfg = {}
    try:
        cfg = json.loads((BASE_DIR / "config.json").read_text("utf-8"))
    except Exception:
        cfg = {}
    if not isinstance(cfg, dict):
        cfg = {}
    cfg.setdefault("theme", DEFAULT_THEME)
    cfg.setdefault("left_bg", DEFAULT_LEFT_BG)
    cfg.setdefault("right_bg", DEFAULT_RIGHT_BG)
    cfg.setdefault("bg_image", "")
    cfg.setdefault("bg_opacity", 0.35)
    return cfg


def save_settings(cfg: dict) -> None:
    try:
        (BASE_DIR / "config.json").write_text(
            json.dumps(cfg, ensure_ascii=False), "utf-8")
    except Exception:
        pass


def resolve_theme_color(value) -> str:
    """把保存值（老版本是「蓝」这类名字）换成十六进制颜色。"""
    if isinstance(value, str) and value in THEME_COLORS:
        return THEME_COLORS[value]
    if isinstance(value, str) and value.startswith("#") and len(value) == 7:
        return value
    return THEME_COLORS[DEFAULT_THEME]


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    """'#3F51B5' → (63, 81, 181)；解析失败给个默认蓝。"""
    try:
        v = value.lstrip("#")
        if len(v) == 3:
            v = "".join(ch * 2 for ch in v)
        if len(v) != 6:
            raise ValueError
        return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)
    except Exception:
        return 33, 150, 243


def rgb_to_hex(r: int, g: int, b: int) -> str:
    clamp = lambda n: max(0, min(255, int(round(n))))
    return f"#{clamp(r):02X}{clamp(g):02X}{clamp(b):02X}"


def readable_on(color: str) -> str:
    """在这个底色上用黑字还是白字更清楚。"""
    r, g, b = hex_to_rgb(color)
    lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255
    return "#1F2328" if lum > 0.6 else "#FFFFFF"


# RGB 色盘里的常用色
PRESET_COLORS = [
    "#E53935", "#D81B60", "#8E24AA", "#5E35B1", "#3949AB", "#1E88E5",
    "#039BE5", "#00897B", "#43A047", "#7CB342", "#FDD835", "#FB8C00",
    "#F4511E", "#6D4C41", "#546E7A", "#263238", "#FFFFFF", "#F5F5F5",
]


async def copy_to_clipboard(clipboard: "ft.Clipboard", text: str) -> None:
    """Flet 1.x 用 Clipboard 服务写系统剪贴板（page.set_clipboard 已移除）。"""
    try:
        await clipboard.set(text)
    except Exception:
        pass


def now_str() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def list_vault_names():
    """返回所有密码库名（去掉 .vault 后缀）。"""
    if not VAULTS_DIR.exists():
        return []
    return sorted(p.stem for p in VAULTS_DIR.glob("*.vault"))


def vault_path(name: str) -> Path:
    return VAULTS_DIR / f"{name}.vault"


def unique_vault_name(stem: str) -> str:
    """重名时自动加后缀，避免导入时覆盖已有的库。"""
    name = stem or "导入库"
    base = name
    i = 1
    while vault_path(name).exists():
        name = f"{base}_{i}"
        i += 1
    return name


def looks_like_vault(data: bytes) -> bool:
    """粗查是不是本程序导出的加密库（避免把别的文件塞进库目录）。"""
    try:
        obj = json.loads(data.decode("utf-8"))
    except Exception:
        return False
    return (isinstance(obj, dict) and isinstance(obj.get("kdf"), dict)
            and "nonce" in obj and "data" in obj)


# 明文导出的字段类型推断：名字里带这些词的按密码处理（清单与加密无关）
PASSWORD_LABEL_HINTS = ("密码", "口令", "密钥", "pin", "cvv", "password",
                        "passwd", "pwd", "secret", "token")


def guess_field_type(label: str, value: str) -> str:
    if "\n" in value:
        return "longtext"
    low = (label or "").lower()
    if any(k in low for k in PASSWORD_LABEL_HINTS):
        return "password"
    return "text"


def entries_to_text(entries) -> str:
    """把记录导出成人可读的 txt（密码照原样写出，不遮挡）。

    格式（缩进固定 2 空格，多行内容续行缩进 6 空格，便于再导入）：
    === 标题 ===
      账号: xxx
      密码: yyy
      备注: 第一行
          第二行
    """
    lines = []
    for en in entries:
        lines.append(f"=== {en.title} ===")
        for f in en.fields:
            label = f.get("label") or "未命名字段"
            value = f.get("value") or ""
            parts = value.split("\n")
            lines.append(f"  {label}: {parts[0]}")
            for extra in parts[1:]:
                lines.append(f"      {extra}")
        lines.append("")
    return "\n".join(lines)


def text_to_entries(text: str) -> list[Entry]:
    """解析 entries_to_text 生成的 txt；也兼容旧版把密码打成「•」的文件。"""
    entries: list[Entry] = []
    cur_title = None
    cur_fields: list[dict] = []
    cur_field = None

    def flush():
        nonlocal cur_title, cur_fields, cur_field
        if cur_title is not None:
            entries.append(Entry(title=cur_title, fields=cur_fields,
                                 updated=""))
        cur_title, cur_fields, cur_field = None, [], None

    for raw in text.splitlines():
        if cur_title is not None and raw.startswith("      "):
            # 多行内容的续行（空行在导出时就是 6 个空格，这里要保留）
            if cur_field is not None:
                cur_field["value"] += "\n" + raw[6:].rstrip()
                if cur_field["type"] == "text":
                    cur_field["type"] = "longtext"
            continue
        line = raw.rstrip()
        if line.startswith("=== ") and line.endswith(" ==="):
            flush()
            cur_title = line[4:-4].strip()
            continue
        if cur_title is None:
            continue
        if line.startswith("  "):
            body = line[2:]
            if ":" not in body:
                continue
            label, _, value = body.partition(":")
            label, value = label.strip(), value.strip()
            if value and set(value) == {"•"}:   # 旧版遮挡过的密码，恢复不了
                ftype, value = "password", ""
            else:
                ftype = guess_field_type(label, value)
            cur_field = {"label": label, "value": value, "type": ftype}
            cur_fields.append(cur_field)
    flush()
    return entries


def migrate_legacy():
    """把旧版单个 vault.dat 自动迁移成一个叫「主库」的库。"""
    if LEGACY_FILE.exists() and not VAULTS_DIR.exists():
        VAULTS_DIR.mkdir(parents=True, exist_ok=True)
        target = vault_path("主库")
        if not target.exists():
            target.write_bytes(LEGACY_FILE.read_bytes())


# ============================================================
# 主程序
# ============================================================
def main(page: ft.Page):
    global PRIMARY
    page.title = "容本"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.padding = 0
    setup_storage(page)
    settings = load_settings()
    PRIMARY = resolve_theme_color(settings.get("theme"))
    page.theme = ft.Theme(color_scheme_seed=PRIMARY)

    # 先判断手机端：手机上不该去设置「窗口尺寸」，那是桌面端的概念
    import os
    is_mobile = (
        page.platform in (ft.PagePlatform.ANDROID, ft.PagePlatform.IOS)
        or os.environ.get("FORCE_MOBILE") == "1"
        or (page.window.width or 1200) < 600
    )
    if not is_mobile:
        page.window.width = 960
        page.window.height = 640
        page.window.min_width = 720
        page.window.min_height = 520
    migrate_legacy()

    # 内存状态
    state = {
        "vault_name": "",      # 当前选中/解锁的库名
        "master": "",          # 解锁后密码（内存中，用于重加密）
        "entries": [],         # List[Entry]
        "show_secret": {},     # entry.id: {field_index: bool} 哪些密码字段可见
        "selected_id": "",     # 左栏当前选中的记录 id
        "multi": False,        # 是否处于多选模式
        "checked": [],         # 多选模式下勾选的记录 id
    }

    # 文件选择器 / 剪贴板（Flet 1.x 的 Service：构造时自动注册到页面，
    # 不能像旧版那样塞进 page.overlay，否则会渲染成红色 "Unknown control" 块）
    file_picker = ft.FilePicker()
    clipboard = ft.Clipboard()
    # 相机扫码服务：仅移动端且原生扩展已打包时构造；否则留空，回退粘贴导入
    qr_scanner = (
        QrScanner() if (is_mobile and NATIVE_SCANNER_ENABLED) else None
    )

    # ---------- 轻提示（底部居中悬浮小胶囊，自动淡入淡出） ----------
    def toast(msg: str):
        inner = ft.Container(
            content=ft.Row([
                ft.Icon(ft.Icons.CHECK_CIRCLE, color=ft.Colors.GREEN_400, size=18),
                ft.Text(msg, color=ft.Colors.WHITE, size=13),
            ], alignment=ft.MainAxisAlignment.CENTER, spacing=8, tight=True),
            bgcolor="#E6222222",
            padding=ft.Padding.symmetric(horizontal=22, vertical=12),
            border_radius=24,
        )
        # overlay 里的子控件是「定位」布局：用 left/right/bottom 让它横向铺满、贴底部
        holder = ft.Container(
            content=inner,
            alignment=ft.Alignment.CENTER,
            left=0, right=0, bottom=36,
            opacity=0,
            animate_opacity=200,
        )
        page.overlay.append(holder)
        page.update()
        holder.opacity = 1
        page.update()

        async def fade_out():
            try:
                await asyncio.sleep(1.6)
                holder.opacity = 0
                page.update()
                await asyncio.sleep(0.3)
                try:
                    page.overlay.remove(holder)
                except ValueError:
                    pass
                page.update()
            except Exception:
                # 窗口已经关闭时 page.update() 会失败，忽略即可
                pass

        asyncio.create_task(fade_out())

    # ---------- 外观：主题色 / 左右背景色 / 背景图片 ----------
    def bg_image_path() -> str:
        img = settings.get("bg_image") or ""
        return img if img and Path(img).exists() else ""

    def bg_opacity() -> float:
        try:
            v = float(settings.get("bg_opacity", 0.35))
        except (TypeError, ValueError):
            v = 0.35
        return max(0.0, min(1.0, v))

    def panel_bg(key: str, default: str) -> str:
        color = settings.get(key) or default
        if bg_image_path():
            # 有背景图时面板半透明：图片透出来，文字仍然清楚
            return ft.Colors.with_opacity(0.62, color)
        return color

    def apply_panel_colors():
        lp = state.get("_left_panel")
        rp = state.get("_right_panel")
        if lp is not None:
            lp.bgcolor = panel_bg("left_bg", DEFAULT_LEFT_BG)
        if rp is not None:
            rp.bgcolor = panel_bg("right_bg", DEFAULT_RIGHT_BG)
        page.update()

    def apply_bg_opacity(value: float):
        layer = state.get("_bg_layer")
        if layer is not None:
            layer.opacity = max(0.0, min(1.0, value))
            page.update()

    def set_background_image(path: str):
        settings["bg_image"] = path
        save_settings(settings)
        if state.get("vault_name"):
            view_vault()          # 重新构建 / 移除背景层
        else:
            page.update()

    def open_rgb_picker(title: str, initial: str, on_ok):
        """RGB 色盘：三个滑杆 + 常用色 + 直接填色值。"""
        r0, g0, b0 = hex_to_rgb(resolve_theme_color(initial))
        st = {"r": r0, "g": g0, "b": b0}
        preview = ft.Container(width=86, height=86, border_radius=14,
                               bgcolor=rgb_to_hex(r0, g0, b0),
                               border=ft.Border.all(1, "#D8DCE3"))
        hex_text = ft.Text(rgb_to_hex(r0, g0, b0), size=13,
                           weight=ft.FontWeight.BOLD)
        f_hex = ft.TextField(value=rgb_to_hex(r0, g0, b0), dense=True,
                             width=150, text_size=13, label="色值")
        sliders = {}

        def redraw():
            c = rgb_to_hex(st["r"], st["g"], st["b"])
            preview.bgcolor = c
            hex_text.value = c
            f_hex.value = c
            page.update()

        def make_slider(key: str, active: str):
            sl = ft.Slider(min=0, max=255, divisions=255, value=st[key],
                           label="{value}", active_color=active, expand=True)

            def on_change(e, k=key):
                st[k] = int(round(e.control.value or 0))
                redraw()

            sl.on_change = on_change
            sliders[key] = sl
            return sl

        rows = [
            ft.Row([ft.Text("R", size=13, width=52, color="#E53935"),
                    make_slider("r", "#E53935")]),
            ft.Row([ft.Text("G", size=13, width=52, color="#43A047"),
                    make_slider("g", "#43A047")]),
            ft.Row([ft.Text("B", size=13, width=52, color="#1E88E5"),
                    make_slider("b", "#1E88E5")]),
        ]

        def pick_preset(e, c):
            st["r"], st["g"], st["b"] = hex_to_rgb(c)
            for k, sl in sliders.items():
                sl.value = st[k]
            redraw()

        presets = ft.Row(
            [ft.Container(width=26, height=26, border_radius=6, bgcolor=c,
                          border=ft.Border.all(1, "#D8DCE3"),
                          on_click=lambda e, cc=c: pick_preset(e, cc))
             for c in PRESET_COLORS], spacing=8, wrap=True)

        def apply_hex(e=None):
            v = (f_hex.value or "").strip()
            if v and not v.startswith("#"):
                v = "#" + v
            st["r"], st["g"], st["b"] = hex_to_rgb(v)
            for k, sl in sliders.items():
                sl.value = st[k]
            redraw()

        f_hex.on_submit = apply_hex

        def ok(e):
            c = rgb_to_hex(st["r"], st["g"], st["b"])
            page.pop_dialog()
            on_ok(c)

        dlg = ft.AlertDialog(
            title=ft.Text(title),
            bgcolor=ft.Colors.WHITE,
            modal=True,
            content=ft.Container(
                width=300 if is_mobile else 340,
                content=ft.Column([
                    ft.Row([
                        preview,
                        ft.Container(width=16),
                        ft.Column([
                            hex_text,
                            ft.Text("拖 R/G/B 滑杆，或直接填色值", size=11,
                                    color=ft.Colors.GREY_500),
                        ], tight=True, spacing=4),
                    ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    ft.Container(height=4),
                    *rows,
                    ft.Row([f_hex]),
                    ft.Text("常用颜色", size=12, color=ft.Colors.GREY_600),
                    presets,
                ], tight=True, spacing=10),
            ),
            actions=[
                ft.TextButton(content=ft.Text("取消"),
                              on_click=lambda e: page.pop_dialog()),
                ft.FilledButton(content=ft.Text("确定"), on_click=ok),
            ],
        )
        page.show_dialog(dlg)

    # ---------- 持久化当前库 ----------
    def persist() -> bool:
        try:
            VAULTS_DIR.mkdir(parents=True, exist_ok=True)
            data = encrypt_entries(state["master"], state["entries"])
            vault_path(state["vault_name"]).write_bytes(data)
            return True
        except Exception:
            toast("保存失败，请检查磁盘空间或权限")
            return False

    # ---------- 导出 / 导入 ----------
    def _save_bytes(dialog_title: str, file_name: str, data: bytes,
                    ext: str):
        """让用户选保存位置并写入 data；返回保存路径（取消则为 None）。"""
        async def run():
            try:
                path = await file_picker.save_file(
                    dialog_title=dialog_title,
                    file_name=file_name,
                    file_type=ft.FilePickerFileType.CUSTOM,
                    allowed_extensions=[ext],
                    src_bytes=data,
                )
            except Exception as ex:
                toast(f"导出失败：{ex}")
                return None
            if not path:
                return None
            # 桌面端由 Flet 写入；这里兜底一次，保证文件内容确实落地
            try:
                p = Path(path)
                if not p.exists() or p.stat().st_size != len(data):
                    p.write_bytes(data)
            except Exception:
                pass
            return path
        return run()

    async def export_vault_encrypted(e=None):
        """导出加密库文件（.vault），用系统「另存为」对话框。"""
        name = state["vault_name"]
        if not name:
            return
        try:
            data = vault_path(name).read_bytes()
        except Exception:
            toast("读取密码库失败")
            return
        path = await _save_bytes("导出加密密码库", f"{name}.vault", data, "vault")
        if path:
            toast("已加密导出")

    async def export_vault_text(e=None):
        """导出明文 txt：多选有勾选时导出选中，否则整库；密码照原样写出。"""
        name = state["vault_name"]
        if not name:
            return
        entries = target_entries()
        if not entries:
            toast("库内暂无记录，无需导出")
            return
        data = entries_to_text(entries).encode("utf-8")
        suffix = f"选中{len(entries)}条" if (state["multi"] and state["checked"]) else "导出"
        path = await _save_bytes("导出明文文本", f"{name}_{suffix}.txt", data, "txt")
        if path:
            toast(f"已导出 {len(entries)} 条记录")

    async def export_selected_text(e=None):
        """把多选勾选的记录导出为明文 txt。"""
        entries = checked_entries()
        if not entries:
            toast("请先勾选要导出的记录")
            return
        name = state["vault_name"]
        data = entries_to_text(entries).encode("utf-8")
        path = await _save_bytes("导出选中记录",
                                 f"{name}_选中{len(entries)}条.txt", data, "txt")
        if path:
            toast(f"已导出 {len(entries)} 条记录")

    def export_selected_qr(e=None):
        """把多选勾选的记录走明文单码二维码导出。"""
        entries = checked_entries()
        if not entries:
            toast("请先勾选要导出的记录")
            return
        open_text_qr_export_dialog(entries=entries)

    def open_text_qr_export_dialog(e=None, entries=None):
        """明文单枚二维码导出：只含可读文本；多选有勾选时导出选中，超限则拒绝。"""
        name = state["vault_name"]
        if not name:
            return
        is_selected = state["multi"] and bool(state["checked"])
        if entries is None:
            entries = target_entries()
        count = len(entries)
        if count == 0:
            toast("暂无记录，无需导出")
            return
        scope = "选中记录" if is_selected else name
        text = entries_to_text(entries)
        payload = build_text_qr(text)
        nbytes = text_qr_byte_length(text)
        if nbytes > QR_TEXT_MAX_BYTES:
            toast(f"内容过多（{count} 条 / 约 {nbytes} 字节），单枚二维码上限约 "
                  f"{QR_TEXT_MAX_BYTES} 字节，请改用文件导出")
            return
        qr_dir = BASE_DIR / "qrcodes"
        qr_dir.mkdir(parents=True, exist_ok=True)
        p = qr_dir / "qr_text.png"
        try:
            for old in qr_dir.glob("qr_text*.png"):
                old.unlink()
        except Exception:
            pass
        # 纠错等级 L：容量最大，优先塞进更多文本
        if not make_qr_png(payload, p, box_size=8, ec_level="L"):
            toast("缺少二维码生成依赖（qrcode/Pillow）")
            return
        qr_image = ft.Image(src=str(p), width=240, height=240,
                            fit=ft.BoxFit.CONTAIN)
        note = ft.Text(
            f"共 {count} 条记录，约 {nbytes} 字节。用另一台设备扫码识别后，"
            f"在登录页「明文二维码导入」粘贴识别文本即可。",
            size=12, color=ft.Colors.GREY_500,
            text_align=ft.TextAlign.CENTER,
        )
        dlg = ft.AlertDialog(
            title=ft.Text(f"明文二维码 · {scope}"),
            bgcolor=ft.Colors.WHITE,
            modal=True,
            content=ft.Container(
                width=float("inf") if is_mobile else 340,
                content=ft.Column([
                    qr_image,
                    ft.Container(height=6),
                    note,
                ], tight=True, spacing=10,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            ),
            actions=[
                ft.TextButton(content=ft.Text("完成"),
                              on_click=lambda ev: page.pop_dialog()),
            ],
        )
        page.show_dialog(dlg)

    def _import_encrypted_bytes(data: bytes, stem: str) -> bool:
        """把加密库字节写入库目录（重名自动改名），成功返回 True。"""
        if not looks_like_vault(data):
            toast("这不是本程序导出的加密库内容")
            return False
        name = unique_vault_name(stem)
        try:
            VAULTS_DIR.mkdir(parents=True, exist_ok=True)
            vault_path(name).write_bytes(data)
        except Exception as ex:
            toast(f"导入失败：{ex}")
            return False
        selected_name["name"] = name
        rebuild_avatars()
        toast(f"已导入「{name}」，请输入它原来的密码解锁")
        return True

    async def import_vault_file(e=None):
        """导入库：选一个之前导出的文件就行，不用再取名字/设置密码。

        - .vault（加密导出）：直接复制进库目录，用该库原来的密码解锁；
        - .txt（明文导出）：需要给新库设一个密码（要重新加密），随后弹一个小框填写。
        """
        try:
            files = await file_picker.pick_files(
                dialog_title="选择要导入的密码库文件（.vault 或 .txt）",
                allow_multiple=False,
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["vault", "txt"],
            )
        except Exception as ex:
            toast(f"打开文件失败：{ex}")
            return
        if not files:
            return
        src = files[0].path
        if not src:
            toast("未获取到文件路径")
            return
        suffix = Path(src).suffix.lower()
        if suffix == ".vault":
            try:
                data = Path(src).read_bytes()
            except Exception as ex:
                toast(f"读取文件失败：{ex}")
                return
            _import_encrypted_bytes(data, Path(src).stem)
        elif suffix == ".txt":
            _import_text_with_password(src)
        else:
            toast("只支持 .vault 或 .txt 文件")

    def open_qr_import_dialog(e=None):
        """录入扫码识别出的明文文本，解析成记录后设新密码入库。

        移动端优先「相机扫码」（由原生扩展回传文本）；其余情况用系统
        相机/微信扫码得到文本后，整段粘贴到下方文本框，点「导入」。
        """
        emsg = ft.Text("", color=ft.Colors.RED_400, size=12)
        f_text = ft.TextField(
            label="粘贴扫码识别到的文本",
            multiline=True, min_lines=4, max_lines=8,
            dense=True, border=ft.OutlineInputBorder(border_radius=ft.BorderRadius(8, 8, 8, 8)),
        )

        def ingest(raw: str):
            body = parse_text_qr(raw)
            if body is None:
                emsg.value = "格式不对：请粘贴明文二维码识别出的完整文本"
                page.update()
                return
            entries = text_to_entries(body)
            if not entries:
                emsg.value = "识别到的文本里没有可导入的记录"
                page.update()
                return
            page.pop_dialog()
            _import_plaintext_entries(entries, "二维码导入库")

        def do_import(ev):
            ingest(f_text.value or "")

        async def do_scan(ev):
            if qr_scanner is None:
                emsg.value = "当前环境不支持相机扫码，请粘贴文本"
                page.update()
                return
            try:
                result = await qr_scanner.scan()
            except Exception as ex:
                emsg.value = f"扫码不可用：{ex}"
                page.update()
                return
            if not result:
                # 用户取消扫描，保留弹窗
                return
            f_text.value = result
            ingest(result)

        content_controls = []
        if qr_scanner is not None:
            content_controls.append(
                ft.FilledButton(
                    icon=ft.Icons.QR_CODE_SCANNER,
                    content="相机扫码",
                    on_click=do_scan,
                )
            )
            content_controls.append(
                ft.Text("也可用系统相机/微信扫码后，把识别到的文本粘贴到下方。",
                        size=12, color=ft.Colors.GREY_500),
            )
        else:
            content_controls.append(
                ft.Text("用相机/微信扫码后，把识别到的文本整段粘贴进来。",
                        size=12, color=ft.Colors.GREY_500),
            )
        content_controls += [f_text, emsg]

        dlg = ft.AlertDialog(
            title=ft.Text("明文二维码导入"),
            bgcolor=ft.Colors.WHITE,
            modal=True,
            content=ft.Container(
                width=float("inf") if is_mobile else 380,
                content=ft.Column(content_controls, tight=True, spacing=10),
            ),
            actions=[
                ft.TextButton(content=ft.Text("取消"),
                              on_click=lambda ev: page.pop_dialog()),
                ft.FilledButton(content=ft.Text("导入"), on_click=do_import),
            ],
        )
        page.show_dialog(dlg)

    def _import_plaintext_entries(entries, stem: str):
        """明文记录要重新加密才能入库，所以只问一次新密码。"""
        if not entries:
            toast("没有找到可导入的记录")
            return

        f_pw = ft.TextField(label="给导入的库设置密码", password=True,
                            can_reveal_password=True, autofocus=True)
        emsg = ft.Text("", color=ft.Colors.RED_400, size=12)

        async def do_import(ev=None):
            pw = f_pw.value or ""
            if len(pw) < 6:
                emsg.value = "密码至少 6 位"
                page.update()
                return
            name = unique_vault_name(stem)
            try:
                data = await asyncio.to_thread(encrypt_entries, pw, entries)
                VAULTS_DIR.mkdir(parents=True, exist_ok=True)
                vault_path(name).write_bytes(data)
            except Exception as ex:
                emsg.value = f"写入失败：{ex}"
                page.update()
                return
            page.pop_dialog()
            selected_name["name"] = name
            rebuild_avatars()
            toast(f"已导入「{name}」共 {len(entries)} 条")

        f_pw.on_submit = do_import
        dlg = ft.AlertDialog(
            title=ft.Text("导入明文备份"),
            bgcolor=ft.Colors.WHITE,
            modal=True,
            content=ft.Container(
                width=float("inf") if is_mobile else 380,
                content=ft.Column([
                    ft.Text(f"共 {len(entries)} 条记录，"
                            f"请给新库「{stem}」设置密码：", size=13),
                    f_pw, emsg,
                ], tight=True, spacing=10),
            ),
            actions=[
                ft.TextButton(content=ft.Text("取消"),
                              on_click=lambda e: page.pop_dialog()),
                ft.FilledButton(content=ft.Text("导入"), on_click=do_import),
            ],
        )
        page.show_dialog(dlg)

    def _import_text_with_password(src_path: str):
        """明文备份文件：读文本 → 解析记录 → 走设新密码入库。"""
        try:
            text = Path(src_path).read_text("utf-8")
        except Exception:
            try:
                text = Path(src_path).read_text("gbk")
            except Exception as ex:
                toast(f"读取文本失败：{ex}")
                return
        entries = text_to_entries(text)
        _import_plaintext_entries(entries, Path(src_path).stem)

    # ============================================================
    # 登录 / 选库界面（微信/QQ 风格居中卡片）
    # ============================================================
    vault_row = ft.Row(spacing=18, alignment=ft.MainAxisAlignment.CENTER,
                       wrap=True, run_spacing=10)
    selected_name = {"name": ""}
    unlock_box_ref = {"box": None}

    def confirm_delete_vault(name):
        f_pw = ft.TextField(
            label="请输入该库的密码以确认删除", password=True,
            can_reveal_password=True, dense=True,
            border=ft.OutlineInputBorder(border_radius=ft.BorderRadius(8,8,8,8)),
        )
        emsg = ft.Text("", color=ft.Colors.RED_400, size=12)

        def do_delete(e):
            p = vault_path(name)
            try:
                data = p.read_bytes()
            except Exception:
                page.pop_dialog()
                toast("读取库失败")
                return
            # 用输入的密码尝试解密，成功才允许删
            try:
                unlock_vault(f_pw.value or "", data)
            except VaultError:
                emsg.value = "密码错误，无法删除"
                page.update()
                return
            p.unlink()
            if selected_name["name"] == name:
                selected_name["name"] = ""
            page.pop_dialog()
            toast(f"已删除库「{name}」")
            rebuild_avatars()

        dlg = ft.AlertDialog(
            title=ft.Text("删除密码库"),
            bgcolor=ft.Colors.WHITE,
            content=ft.Container(
                width=float("inf") if is_mobile else 360,
                content=ft.Column([
                    ft.Text(f"确定删除「{name}」吗？\n库内所有记录将永久丢失，此操作不可恢复！", size=13),
                    ft.Container(height=8),
                    f_pw, emsg,
                ], tight=True, spacing=10),
            ),
            actions=[
                ft.TextButton(content=ft.Text("取消"), on_click=lambda e: page.pop_dialog()),
                ft.FilledButton(content=ft.Text("永久删除"),
                                bgcolor=ft.Colors.RED_500, on_click=do_delete),
            ],
        )
        f_pw.on_submit = do_delete
        page.show_dialog(dlg)

    def avatar_for(name: str):
        """圆形头像：颜色+emoji/首字母，右上角红叉删除，左下铅笔换头像。"""
        cfg = load_avatar_cfg().get(name, {})
        color = cfg.get("color", PRIMARY)
        emoji = cfg.get("emoji", "")
        img = cfg.get("image", "")
        letter = (name[0] if name else "?").upper()

        def choose(e):
            selected_name["name"] = name
            rebuild_avatars()

        def del_this(e):
            confirm_delete_vault(name)

        def edit_style(e):
            open_avatar_dialog(name)

        is_sel = (selected_name["name"] == name)
        if img and Path(img).exists():
            inner = ft.Image(src=img, width=58, height=58, fit=ft.BoxFit.COVER,
                             border_radius=30)
        else:
            inner = ft.Text(emoji or letter, size=22,
                            color=readable_on(color), weight=ft.FontWeight.BOLD)
        circle = ft.Container(
            width=58, height=58,
            border_radius=30,
            bgcolor=ft.Colors.TRANSPARENT if img else color,
            alignment=ft.Alignment.CENTER,
            content=inner,
            border=(ft.Border.all(3, ft.Colors.WHITE) if is_sel
                    else ft.Border.all(3, ft.Colors.TRANSPARENT)),
            on_click=choose,
        )
        # 选中时外圈加个淡色底
        sel_bg = ft.Container(
            width=70, height=70, border_radius=35,
            bgcolor=(ft.Colors.with_opacity(0.12, PRIMARY) if is_sel
                     else ft.Colors.TRANSPARENT),
            border=(ft.Border.all(2, PRIMARY) if is_sel
                    else ft.Border.all(2, ft.Colors.TRANSPARENT)),
            alignment=ft.Alignment.CENTER,
            content=circle,
        )
        # 手机端小红叉/小铅笔太难点：给它们套一个更大的透明点击区
        del_dot = ft.Container(
            width=20, height=20, border_radius=10,
            bgcolor=ft.Colors.RED_500,
            alignment=ft.Alignment.CENTER,
            content=ft.Icon(ft.Icons.CLOSE, size=13, color=ft.Colors.WHITE),
        )
        del_btn = ft.Container(
            width=38 if is_mobile else 20,
            height=38 if is_mobile else 20,
            alignment=ft.Alignment.CENTER,
            content=del_dot,
            on_click=del_this,
        )
        edit_dot = ft.Container(
            width=18, height=18, border_radius=9,
            bgcolor=ft.Colors.WHITE, border=ft.Border.all(1, ft.Colors.GREY_300),
            alignment=ft.Alignment.CENTER,
            content=ft.Icon(ft.Icons.EDIT, size=11, color=ft.Colors.GREY_600),
        )
        edit_btn = ft.Container(
            width=36 if is_mobile else 18,
            height=36 if is_mobile else 18,
            alignment=ft.Alignment.CENTER,
            content=edit_dot,
            on_click=edit_style,
        )
        corner = -9 if is_mobile else 0
        avatar_stack = ft.Stack([
            sel_bg,
            ft.Container(del_btn, right=corner, top=corner),
            ft.Container(edit_btn, left=corner, bottom=corner),
        ])
        return ft.Column(
            [avatar_stack, ft.Text(name, size=11,
                             color=PRIMARY if is_sel else ft.Colors.GREY_600)],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=4,
        )

    def rebuild_avatars():
        vault_row.controls.clear()
        names = list_vault_names()
        if names and not selected_name["name"]:
            selected_name["name"] = names[0]
        for n in names:
            vault_row.controls.append(avatar_for(n))
        # 新建库按钮（小尺寸，默认虚化，hover 时恢复）
        add_btn = ft.Container(
            width=44, height=44, border_radius=22,
            bgcolor=ft.Colors.TRANSPARENT,
            border=ft.Border.all(2, ft.Colors.GREY_300),
            alignment=ft.Alignment.CENTER,
            content=ft.Icon(ft.Icons.ADD, color=ft.Colors.GREY_500, size=20),
            on_click=lambda e: open_new_vault_dialog(),
            opacity=0.3,
        )
        def add_btn_hover(e):
            add_btn.opacity = 1.0 if e.data == "true" else 0.3
            page.update()
        add_btn.on_hover = add_btn_hover
        vault_row.controls.append(
            ft.Column([add_btn], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=4)
        )
        # 有选中库才显示密码框和解锁按钮
        box = unlock_box_ref["box"]
        if box is not None:
            box.visible = bool(selected_name["name"])
        # 检查当前选中库的冷却状态
        cur = selected_name["name"]
        rec = fail_counts.get(cur, [0, 0])
        now = time.time()
        if rec[1] > now:
            # 当前库在冷却，启动倒计时
            unlock_btn.disabled = True
            asyncio.create_task(run_cooldown(cur, rec[1]))
        else:
            unlock_btn.disabled = False
            unlock_btn.content = ft.Text("解 锁", size=15)
        page.update()

    def open_avatar_dialog(name: str):
        cfg = load_avatar_cfg().get(name, {})
        cur_color = cfg.get("color", PRIMARY)
        cur_emoji = cfg.get("emoji", "")
        cur_image = cfg.get("image", "")
        letter = (name[0] if name else "?").upper()
        edited_name = {"value": name}   # 经铅笔改名后的新库名

        # 预览圆
        preview = ft.Container(
            width=80, height=80, border_radius=40,
            bgcolor=ft.Colors.TRANSPARENT if cur_image and Path(cur_image).exists() else cur_color,
            alignment=ft.Alignment.CENTER,
            content=(ft.Image(src=cur_image, width=80, height=80,
                              fit=ft.BoxFit.COVER, border_radius=40)
                     if cur_image and Path(cur_image).exists()
                     else ft.Text(cur_emoji or letter, size=32,
                                  color=readable_on(cur_color),
                                  weight=ft.FontWeight.BOLD)),
        )

        def refresh_preview():
            if cur_image and Path(cur_image).exists():
                preview.bgcolor = ft.Colors.TRANSPARENT
                preview.content = ft.Image(src=cur_image, width=80, height=80,
                                           fit=ft.BoxFit.COVER, border_radius=40)
            else:
                preview.bgcolor = cur_color
                preview.content = ft.Text(cur_emoji or letter, size=32,
                                          color=readable_on(cur_color),
                                          weight=ft.FontWeight.BOLD)
            page.update()

        color_row = ft.Row(spacing=8, wrap=True)
        for c in AVATAR_COLORS:
            def pick_color(e, col=c):
                nonlocal cur_color
                cur_color = col
                cur_image = ""  # 选颜色就清掉图片
                for it in color_row.controls:
                    it.border = (ft.Border.all(3, PRIMARY) if it.bgcolor == col
                                 else ft.Border.all(2, ft.Colors.GREY_300))
                refresh_preview()
            color_row.controls.append(
                ft.Container(width=32, height=32, border_radius=16, bgcolor=c,
                             border=ft.Border.all(3, PRIMARY) if c == cur_color
                                   else ft.Border.all(2, ft.Colors.GREY_300),
                             alignment=ft.Alignment.CENTER, on_click=pick_color)
            )

        emoji_row = ft.Row(spacing=6, wrap=True)
        for em in AVATAR_EMOJIS:
            def pick_emoji(e, e_=em):
                nonlocal cur_emoji, cur_image
                cur_emoji = e_
                cur_image = ""  # 选 emoji 就清掉图片
                for it in emoji_row.controls:
                    it.bgcolor = PRIMARY if it.data == e_ else ft.Colors.TRANSPARENT
                refresh_preview()
            emoji_row.controls.append(
                ft.Container(content=ft.Text(em, size=20), data=em,
                             padding=6, border_radius=8, on_click=pick_emoji,
                             bgcolor=PRIMARY if em == cur_emoji else ft.Colors.TRANSPARENT)
            )

        # 关闭对话框
        def close_overlay():
            page.pop_dialog()

        # ---- 点铅笔就地改名（二级小弹窗）----
        name_title = ft.Text(name, size=16, weight=ft.FontWeight.W_500,
                             color=ft.Colors.GREY_800)

        def open_rename_dialog(e):
            f_name = ft.TextField(label="库名称", value=edited_name["value"],
                                  autofocus=True, dense=True)
            emsg = ft.Text("", color=ft.Colors.RED_400, size=12)

            def do_rename(ev):
                new_name = (f_name.value or "").strip()
                if not new_name:
                    emsg.value = "库名称不能为空"
                    page.update()
                    return
                if any(ch in new_name for ch in '\\/:*?"<>|'):
                    emsg.value = "名称不能包含 \\ / : * ? \" < > | 字符"
                    page.update()
                    return
                if new_name != edited_name["value"] and vault_path(new_name).exists():
                    emsg.value = "已存在同名库"
                    page.update()
                    return
                edited_name["value"] = new_name
                name_title.value = new_name
                page.pop_dialog()
                page.update()

            dlg = ft.AlertDialog(
                title=ft.Text("修改库名称"),
                bgcolor=ft.Colors.WHITE,
                modal=True,
                content=ft.Container(
                    width=float("inf") if is_mobile else 320,
                    content=ft.Column([f_name, emsg], tight=True, spacing=10),
                ),
                actions=[
                    ft.TextButton(content=ft.Text("取消"),
                                  on_click=lambda ev: page.pop_dialog()),
                    ft.FilledButton(content=ft.Text("确定"), on_click=do_rename),
                ],
            )
            f_name.on_submit = do_rename
            page.show_dialog(dlg)

        rename_btn = ft.IconButton(
            icon=ft.Icons.EDIT_OUTLINED, icon_size=18,
            icon_color=PRIMARY, tooltip="修改库名称",
            on_click=open_rename_dialog,
        )

        async def choose_image(e):
            nonlocal cur_image
            try:
                files = await file_picker.pick_files(
                    dialog_title="选择头像图片",
                    file_type=ft.FilePickerFileType.IMAGE,
                    allow_multiple=False)
            except Exception as ex:
                toast(f"打开图库失败：{ex}")
                return
            if not files:
                return
            src = files[0].path
            if not src:
                toast("未获取到图片路径")
                return
            try:
                import shutil, time
                av_dir = BASE_DIR / "avatars"
                av_dir.mkdir(parents=True, exist_ok=True)
                # 删掉该库旧头像，避免缓存
                for old in av_dir.glob(f"{name}.*"):
                    try:
                        old.unlink()
                    except Exception:
                        pass
                ext = Path(src).suffix.lower().lstrip(".")
                if ext not in ("png", "jpg", "jpeg", "webp"):
                    ext = "png"
                # 文件名带时间戳，强制刷新缓存
                dst = av_dir / f"{name}_{int(time.time())}.{ext}"
                shutil.copy(src, dst)
                cur_image = str(dst)
                refresh_preview()
                toast("已选好图，点保存生效")
            except Exception as ex:
                toast(f"保存图片失败：{ex}")

        def rename_vault(old: str, new: str) -> bool:
            """把库从 old 改名为 new：迁移库文件、头像图片、头像配置与冷却记录。
            头像的颜色 / emoji / 图片本身保持不变，仅随库名同步迁移文件与路径。"""
            old_p = vault_path(old)
            new_p = vault_path(new)
            if not old_p.exists():
                return False
            old_p.rename(new_p)
            # 迁移头像图片（文件名形如「旧库名_时间戳.ext」），保留原头像设置
            av_dir = BASE_DIR / "avatars"
            renamed_img = ""
            if av_dir.exists():
                for f in list(av_dir.glob(f"{old}_*.*")):
                    suffix = f.stem.split("_", 1)[1] if "_" in f.stem else f.stem
                    dst = av_dir / f"{new}_{suffix}{f.suffix.lower()}"
                    f.rename(dst)
                    renamed_img = str(dst)
                # 兼容旧版：无时间戳的「旧库名.ext」
                for f in list(av_dir.glob(f"{old}.*")):
                    dst = av_dir / f"{new}{f.suffix.lower()}"
                    f.rename(dst)
                    renamed_img = str(dst)
            # 迁移头像配置（原样保留颜色 / emoji），仅更新图片路径
            all_cfg = load_avatar_cfg()
            if old in all_cfg:
                cfg = all_cfg.pop(old)
                if renamed_img:
                    cfg["image"] = renamed_img
                all_cfg[new] = cfg
                save_avatar_cfg(all_cfg)
            # 迁移错误冷却记录
            if old in fail_counts:
                fail_counts[new] = fail_counts.pop(old)
                save_lockout()
            return True

        def save(e):
            new_name = edited_name["value"].strip()
            if not new_name:
                toast("库名称不能为空")
                return
            if any(ch in new_name for ch in '\\/:*?"<>|'):
                toast("名称不能包含 \\ / : * ? \" < > | 字符")
                return
            renamed = False
            if new_name != name:
                if vault_path(new_name).exists():
                    toast("已存在同名库")
                    return
                try:
                    rename_vault(name, new_name)
                    renamed = True
                except Exception:
                    toast("重命名失败，请重试")
                    return
            all_cfg = load_avatar_cfg()
            if not renamed:
                # 未改名：保存本次在弹窗里选择的头像设置；改名时头像已原样保留在 rename_vault 中
                all_cfg[name] = {
                    "color": cur_color,
                    "emoji": cur_emoji,
                    "image": cur_image,
                }
            save_avatar_cfg(all_cfg)
            if renamed:
                if selected_name["name"] == name:
                    selected_name["name"] = new_name
            close_overlay()
            toast("已保存")
            rebuild_avatars()

        dlg = ft.AlertDialog(
            title=ft.Row([
                name_title,
                rename_btn,
            ], tight=True, spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            bgcolor=ft.Colors.WHITE,
            modal=True,
            content=ft.Container(
                width=float("inf") if is_mobile else 380,
                content=ft.Column([
                    ft.Row([
                        preview,
                        ft.Container(width=16),
                        ft.Text("预览", size=13, color=ft.Colors.GREY_500),
                    ], alignment=ft.MainAxisAlignment.CENTER,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    ft.Container(height=14),
                    ft.Container(
                        width=float("inf"),
                        padding=ft.Padding.symmetric(vertical=12, horizontal=10),
                        border_radius=10,
                        bgcolor="#F2F3F7",
                        border=ft.Border.all(1, "#D8DCE3"),
                        alignment=ft.Alignment.CENTER,
                        content=ft.Row([
                            ft.Icon(ft.Icons.IMAGE, size=18, color=PRIMARY),
                            ft.Text("从图片选择", size=13, color=ft.Colors.GREY_700),
                        ], alignment=ft.MainAxisAlignment.CENTER, spacing=6, tight=True),
                        on_click=choose_image,
                    ),
                    ft.Container(height=10),
                    ft.Text("颜色", size=13, color=ft.Colors.GREY_600),
                    color_row,
                    ft.Container(height=10),
                    ft.Text("图标（不选则用库名首字）", size=13, color=ft.Colors.GREY_600),
                    emoji_row,
                ], tight=True, spacing=0),
            ),
            actions=[
                ft.TextButton(content=ft.Text("取消"), on_click=lambda e: close_overlay()),
                ft.FilledButton(content=ft.Text("保存"), on_click=save),
            ],
        )
        page.show_dialog(dlg)

    pw_field = ft.TextField(
        hint_text="输入密码",
        password=True, can_reveal_password=True,
        prefix_icon=ft.Icons.LOCK_OUTLINE,
        filled=True, bgcolor=INPUT_BG,
        border=ft.OutlineInputBorder(border_radius=ft.BorderRadius(12,12,12,12)),
        height=52, text_size=15,
    )
    err_text = ft.Text("", color=ft.Colors.RED_400, size=12)
    vault_label = ft.Text("", size=13, color=ft.Colors.GREY_600)
    # 错误计数和冷却时间持久化到文件，关闭重开不重置
    lockout_file = VAULTS_DIR / "lockout.json"
    try:
        fail_counts = json.loads(lockout_file.read_text("utf-8")) if lockout_file.exists() else {}
    except Exception:
        fail_counts = {}
    # 清理已过期的冷却
    _now = time.time()
    fail_counts = {k: v for k, v in fail_counts.items() if v[1] > _now or v[0] >= 5}

    def save_lockout():
        try:
            lockout_file.write_text(json.dumps(fail_counts), "utf-8")
        except Exception:
            pass
    unlock_btn = ft.FilledButton(
        content=ft.Text("解 锁", size=15),
        width=float("inf"), height=48,
    )

    async def do_unlock(e=None):
        name = selected_name["name"]
        if not name:
            err_text.value = "请先选择或新建一个密码库"
            page.update()
            return
        # 检查冷却
        rec = fail_counts.get(name, [0, 0])
        now = time.time()
        if rec[1] > now:
            return
        pw = pw_field.value or ""
        err_text.value = "正在验证密码…"
        page.update()
        await asyncio.sleep(0.05)

        try:
            data = await asyncio.to_thread(vault_path(name).read_bytes)
            entries = await asyncio.to_thread(unlock_vault, pw, data)
        except VaultError:
            rec[0] += 1
            if rec[0] >= 5:
                # 冷却阶梯：10s → 30s → 60s → 120s → 5min → 60min
                cooldowns = [10, 30, 60, 120, 300, 3600]
                idx = min(rec[0] - 5, len(cooldowns) - 1)
                cooldown = cooldowns[idx]
                rec[1] = now + cooldown
                err_text.value = ""
                fail_counts[name] = rec
                save_lockout()
                await run_cooldown(name, rec[1])
            else:
                remain_try = 5 - rec[0]
                err_text.value = f"密码错误，还可尝试 {remain_try} 次"
                fail_counts[name] = rec
                save_lockout()
            page.update()
            return
        except Exception:
            err_text.value = "读取密码库失败"
            page.update()
            return
        # 成功，清零
        fail_counts.pop(name, None)
        save_lockout()
        unlock_btn.disabled = False
        unlock_btn.content = ft.Text("解 锁", size=15)
        state["vault_name"] = name
        state["master"] = pw
        state["entries"] = entries
        state["show_secret"] = {}
        state["selected_id"] = ""
        state["multi"] = False
        state["checked"] = []
        view_vault()

    async def run_cooldown(name, until):
        """冷却期间禁用按钮并显示倒计时，不影响输入框。切库时自动让位。"""
        unlock_btn.disabled = True
        while True:
            remain = int(until - time.time())
            if remain <= 0:
                break
            # 如果用户切换了库，且切到的不是当前冷却的库，停止倒计时
            if selected_name["name"] != name:
                unlock_btn.disabled = False
                unlock_btn.content = ft.Text("解 锁", size=15)
                page.update()
                return
            if remain >= 60:
                m, s = divmod(remain, 60)
                unlock_btn.content = ft.Text(f"请等待 {m}分{s}秒", size=15)
            else:
                unlock_btn.content = ft.Text(f"请等待 {remain} 秒", size=15)
            page.update()
            await asyncio.sleep(1)
        unlock_btn.disabled = False
        unlock_btn.content = ft.Text("解 锁", size=15)
        err_text.value = ""
        page.update()

    unlock_btn.on_click = do_unlock
    pw_field.on_submit = do_unlock

    def open_new_vault_dialog(e=None):
        f_name = ft.TextField(label="密码库名称（如：工作 / 生活）", autofocus=True)
        f_pw1 = ft.TextField(label="设置密码", password=True, can_reveal_password=True)
        f_pw2 = ft.TextField(label="确认密码", password=True, can_reveal_password=True)
        emsg = ft.Text("", color=ft.Colors.RED_400, size=12)

        async def create(ev):
            name = (f_name.value or "").strip()
            if not name:
                emsg.value = "请填写库名称"
                page.update()
                return
            if vault_path(name).exists():
                emsg.value = "已存在同名库"
                page.update()
                return
            if len(f_pw1.value or "") < 6:
                emsg.value = "密码至少 6 位"
                page.update()
                return
            if f_pw1.value != f_pw2.value:
                emsg.value = "两次密码不一致"
                page.update()
                return
            pw = f_pw1.value
            # 立即禁用按钮并显示转圈，先渲染一次
            create_btn.disabled = True
            create_btn.content = ft.Row([
                ft.ProgressRing(width=14, height=14, stroke_width=2),
                ft.Text("创建中…"),
            ], tight=True, spacing=8)
            page.update()
            await asyncio.sleep(0.05)  # 让转圈先画出来

            try:
                VAULTS_DIR.mkdir(parents=True, exist_ok=True)
                data = await asyncio.to_thread(create_vault, pw)
                await asyncio.to_thread(vault_path(name).write_bytes, data)
                page.pop_dialog()
                selected_name["name"] = name
                pw_field.value = ""
                err_text.value = ""
                rebuild_avatars()
                toast(f"已创建库「{name}」，请输入密码解锁")
            except Exception:
                create_btn.disabled = False
                create_btn.content = ft.Text("创建")
                emsg.value = "创建失败，请重试"
                page.update()

        f_pw2.on_submit = create
        create_btn = ft.FilledButton(content=ft.Text("创建"), on_click=create)
        dlg = ft.AlertDialog(
            title=ft.Text("新建密码库"),
            bgcolor=ft.Colors.WHITE,
            modal=True,
            content=ft.Container(
                width=float("inf") if is_mobile else 420,
                content=ft.Column([f_name, f_pw1, f_pw2, emsg],
                                  tight=True, spacing=12),
            ),
            actions=[
                ft.TextButton(content=ft.Text("取消"),
                              on_click=lambda e: page.pop_dialog()),
                create_btn,
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        page.show_dialog(dlg)

    def view_login():
        page.appbar = None
        page.floating_action_button = None
        # 先清空上一界面的正文并立即同步给客户端，确保旧控件（含旧顶栏/旧登录卡片头像）
        # 在挂载新登录页之前被卸载，避免安卓端残留出重复头像
        page.clean()
        pw_field.value = ""
        err_text.value = ""
        search_box.value = ""
        names = list_vault_names()
        selected_name["name"] = names[0] if names else ""

        unlock_box = ft.Container(
            content=ft.Column([
                pw_field,
                err_text,
                ft.Container(height=8),
                unlock_btn,
            ], tight=True, spacing=0),
            visible=bool(selected_name["name"]),
        )
        unlock_box_ref["box"] = unlock_box

        login_card = ft.Container(
            width=float("inf") if is_mobile else 360,
            padding=ft.Padding.symmetric(
                horizontal=22 if is_mobile else 30,
                vertical=28 if is_mobile else 36),
            bgcolor=ft.Colors.WHITE,
            border_radius=20,
            border=ft.Border.all(1, ft.Colors.GREY_200),
            content=ft.Column(
                [
                    # 圆形 logo
                    ft.Container(
                        width=80, height=80,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Image(src="assets/logo.png", width=80, height=80,
                                         fit=ft.BoxFit.CONTAIN),
                    ),
                    ft.Container(height=6),
                    ft.Text("容本", size=21, weight=ft.FontWeight.BOLD),
                    ft.Text("选择库并输入密码解锁", size=13, color=ft.Colors.GREY_500),
                    ft.Container(height=18),
                    vault_row,
                    ft.Container(height=8),
                    ft.TextButton(content=ft.Text("从文件导入库", size=13),
                                  icon=ft.Icons.FOLDER_OPEN,
                                  on_click=import_vault_file),
                    ft.TextButton(content=ft.Text("明文二维码导入", size=13),
                                  icon=ft.Icons.QR_CODE_2,
                                  on_click=open_qr_import_dialog),
                    ft.Container(height=10),
                    unlock_box,
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=0,
                tight=True,
            ),
        )

        if is_mobile:
            # 手机上键盘弹起会压缩可视区：整页可滚动，保证密码框和按钮都能看到
            try:
                vh = page.height or page.window.height or 780
            except Exception:
                vh = 780
            # 屏幕够高时让卡片大致居中，否则就贴着顶部（滚动即可）
            gap = max(10, min(150, int((vh - 540) / 2)))
            page.add(ft.Container(
                expand=True,
                bgcolor="#EEF1F6",
                padding=ft.Padding.symmetric(horizontal=14, vertical=10),
                content=ft.Column([
                    ft.Container(height=gap),
                    login_card,
                    ft.Container(height=24),
                ], expand=True, scroll=ft.ScrollMode.AUTO,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            ))
        else:
            page.add(
                ft.Container(
                    expand=True,
                    alignment=ft.Alignment.CENTER,
                    bgcolor="#EEF1F6",
                    padding=20,
                    content=login_card,
                )
            )
        rebuild_avatars()

    # ============================================================
    # 密码库主界面
    # ============================================================
    # ---- 左右双栏（微信风格：左列表 + 右详情）----
    sidebar_list = ft.Column(spacing=0, scroll=ft.ScrollMode.AUTO, expand=True)
    detail_area = ft.Container(expand=True)
    search_box = ft.TextField(
        hint_text="搜索标题 / 内容",
        prefix_icon=ft.Icons.SEARCH,
        dense=True,
        bgcolor="#F0F2F5",
        border=ft.OutlineInputBorder(border_radius=ft.BorderRadius(10,10,10,10)),
        content_padding=ft.Padding.symmetric(horizontal=12, vertical=8),
        on_change=lambda e: refresh_sidebar(),
    )

    # ---- 多选操作条（仅多选模式显示）----
    multi_count = ft.Text("已选 0", size=12, color=ft.Colors.GREY_700)
    select_all_btn = ft.IconButton(
        ft.Icons.CHECK_BOX_OUTLINE_BLANK, tooltip="全选 / 取消全选",
        icon_color=PRIMARY, icon_size=20, width=38, height=38,
        on_click=lambda e: toggle_select_all())

    def _multi_action(icon, tip, color, handler):
        return ft.IconButton(icon, tooltip=tip, icon_color=color,
                             icon_size=20, width=38, height=38, on_click=handler)

    multi_bar = ft.Container(
        visible=False,
        padding=ft.Padding.symmetric(horizontal=12, vertical=2),
        content=ft.Row([
            ft.Row([select_all_btn, multi_count], spacing=2, tight=True),
            ft.Row([
                _multi_action(ft.Icons.DESCRIPTION_OUTLINED, "导出选中为文本",
                              PRIMARY, export_selected_text),
                _multi_action(ft.Icons.QR_CODE_2, "导出选中为二维码",
                              PRIMARY, export_selected_qr),
                _multi_action(ft.Icons.DELETE_OUTLINE, "删除选中",
                              ft.Colors.RED_500, lambda e: delete_selected(e)),
                _multi_action(ft.Icons.CLOSE, "退出多选",
                              ft.Colors.GREY_600, lambda e: exit_multi()),
            ], spacing=0, tight=True),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, spacing=6,
            wrap=True, run_spacing=0,
            vertical_alignment=ft.CrossAxisAlignment.CENTER),
    )

    def get_selected():
        sid = state.get("selected_id", "")
        for e in state["entries"]:
            if e.id == sid:
                return e
        return None

    def filtered_entries():
        """按搜索框关键字过滤后的当前记录列表。"""
        kw = (search_box.value or "").strip().lower()
        items = state["entries"]
        if kw:
            def hay(e):
                parts = [e.title or ""]
                for f in e.fields:
                    parts.append(f.get("label", ""))
                    parts.append(f.get("value", ""))
                return " ".join(parts).lower()
            items = [e for e in items if kw in hay(e)]
        return items

    def checked_entries():
        ids = set(state["checked"])
        return [e for e in state["entries"] if e.id in ids]

    def target_entries():
        """多选且存在勾选时返回勾选项，否则返回整库。"""
        if state["multi"] and state["checked"]:
            return checked_entries()
        return list(state["entries"])

    def enter_multi(entry_id: str | None = None):
        state["multi"] = True
        state["checked"] = [entry_id] if entry_id else []
        # 手机端：确保停在列表视图，隐藏详情返回键
        if is_mobile and state.get("_left_panel") is not None:
            state["_left_panel"].visible = True
            state["_right_panel"].visible = False
            if page.appbar is not None:
                page.appbar.leading = ft.Container(visible=False)
        refresh_sidebar()

    def exit_multi():
        state["multi"] = False
        state["checked"] = []
        refresh_sidebar()

    def toggle_check(entry_id: str):
        if entry_id in state["checked"]:
            state["checked"].remove(entry_id)
        else:
            state["checked"].append(entry_id)
        refresh_sidebar()

    def toggle_select_all():
        items = filtered_entries()
        ids = [e.id for e in items]
        if ids and len(state["checked"]) >= len(ids):
            state["checked"] = []
        else:
            state["checked"] = ids
        refresh_sidebar()

    def delete_selected(e=None):
        entries = checked_entries()
        if not entries:
            toast("请先勾选要删除的记录")
            return
        n = len(entries)

        def confirm(ev):
            ids = {x.id for x in entries}
            state["entries"] = [x for x in state["entries"] if x.id not in ids]
            if state.get("selected_id") in ids:
                state["selected_id"] = ""
            persist()
            page.pop_dialog()
            exit_multi()
            toast(f"已删除 {n} 条记录")

        dlg = ft.AlertDialog(
            title=ft.Text("删除选中记录"),
            bgcolor=ft.Colors.WHITE,
            content=ft.Text(f"确定删除选中的 {n} 条记录吗？此操作不可恢复。"),
            actions=[
                ft.TextButton(content=ft.Text("取消"),
                              on_click=lambda ev: page.pop_dialog()),
                ft.FilledButton(content=ft.Text("删除"),
                                bgcolor=ft.Colors.RED_500, on_click=confirm),
            ],
        )
        page.show_dialog(dlg)

    def make_sidebar_item(entry: Entry):
        in_multi = state["multi"]
        is_checked = entry.id in state["checked"]
        sel = (state.get("selected_id") == entry.id)
        letter = (entry.title or "?")[0:1].upper()

        def choose(e):
            if in_multi:
                toggle_check(entry.id)
                return
            state["selected_id"] = entry.id
            # 手机端：切换到详情视图
            if is_mobile:
                state["_left_panel"].visible = False
                state["_right_panel"].visible = True
                page.appbar.leading = ft.IconButton(
                    ft.Icons.ARROW_BACK, icon_color=readable_on(PRIMARY),
                    on_click=back_to_list)
            refresh_sidebar()

        def long_press(e):
            if not in_multi:
                enter_multi(entry.id)
            else:
                toggle_check(entry.id)

        if in_multi:
            lead = ft.Container(
                width=28, height=28, alignment=ft.Alignment.CENTER,
                content=ft.Icon(
                    ft.Icons.CHECK_BOX if is_checked else ft.Icons.CHECK_BOX_OUTLINE_BLANK,
                    size=24, color=PRIMARY if is_checked else ft.Colors.GREY_400),
            )
        else:
            lead = ft.Container(
                width=42, height=42, border_radius=21,
                bgcolor=PRIMARY, alignment=ft.Alignment.CENTER,
                content=ft.Text(letter, color=readable_on(PRIMARY),
                                weight=ft.FontWeight.BOLD, size=16),
            )
        highlight = is_checked or sel
        body = ft.Container(
            bgcolor=(ft.Colors.with_opacity(0.14, PRIMARY) if highlight
                     else ft.Colors.TRANSPARENT),
            padding=ft.Padding.symmetric(horizontal=12, vertical=10),
            content=ft.Row([
                lead,
                ft.Column([
                    ft.Text(entry.title or "(未命名)", size=14,
                             weight=ft.FontWeight.BOLD if highlight else ft.FontWeight.NORMAL,
                             max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(entry.first_value(), size=12,
                            color=ft.Colors.GREY_500,
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=2, expand=True),
            ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        )
        return ft.GestureDetector(
            content=body,
            on_tap=choose,
            on_long_press_start=long_press,
        )

    def build_detail():
        entry = get_selected()
        if not entry:
            detail_area.content = ft.Container(
                alignment=ft.Alignment.CENTER, expand=True,
                content=ft.Column([
                    ft.Icon(ft.Icons.PEOPLE_OUTLINE, size=64, color=ft.Colors.GREY_300),
                    ft.Text("从左侧选择一条记录查看详情", color=ft.Colors.GREY_400, size=14),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=12),
            )
            return

        shown_map = state["show_secret"].get(entry.id, {})

        def make_field_row(idx, f):
            label = f.get("label", f"字段{idx+1}")
            value = f.get("value", "")
            ftype = f.get("type", "text")
            secret = (ftype == "password")
            visible = shown_map.get(idx, False)

            async def copy(e):
                await copy_to_clipboard(clipboard, value)
                toast(f"{label}已复制")

            def toggle(e):
                shown_map[idx] = not visible
                state["show_secret"][entry.id] = shown_map
                build_detail()
                page.update()

            shown_val = value if (not secret or visible) else "•" * min(len(value) or 6, 12)
            right = ft.Row([], spacing=0, tight=True)
            if secret:
                right.controls.append(ft.IconButton(
                    icon=ft.Icons.VISIBILITY_OFF if visible else ft.Icons.VISIBILITY,
                    icon_size=18, tooltip="显示/隐藏", on_click=toggle))
            right.controls.append(ft.IconButton(
                icon=ft.Icons.CONTENT_COPY, icon_size=18, tooltip=f"复制{label}",
                on_click=copy))
            return ft.Container(
                padding=ft.Padding.symmetric(
                    vertical=10, horizontal=14 if is_mobile else 20),
                content=ft.Row([
                    ft.Text(label, size=13, color=ft.Colors.GREY_500,
                            width=70 if is_mobile else 90),
                    ft.Text(shown_val or "—", size=14, expand=True,
                            font_family="monospace" if secret else None,
                            selectable=True),
                    right,
                ], vertical_alignment=ft.CrossAxisAlignment.START),
            )

        def edit(e):
            open_editor(entry)

        def delete(e):
            def confirm(ev):
                state["entries"] = [x for x in state["entries"] if x.id != entry.id]
                if state.get("selected_id") == entry.id:
                    state["selected_id"] = ""
                persist()
                page.pop_dialog()
                toast("已删除")
                if is_mobile:
                    back_to_list()
                else:
                    refresh_sidebar()
            dlg = ft.AlertDialog(
                title=ft.Text("删除记录"),
                bgcolor=ft.Colors.WHITE,
                content=ft.Text(f"确定删除「{entry.title}」吗？此操作不可恢复。"),
                actions=[
                    ft.TextButton(content=ft.Text("取消"), on_click=lambda e: page.pop_dialog()),
                    ft.FilledButton(content=ft.Text("删除"), on_click=confirm),
                ],
            )
            page.show_dialog(dlg)

        letter = (entry.title or "?")[0:1].upper()
        field_rows = []
        for i, f in enumerate(entry.fields):
            field_rows.append(make_field_row(i, f))
            field_rows.append(ft.Divider(height=1))
        if field_rows:
            field_rows.pop()  # 去掉最后一条分割线

        detail_area.content = ft.Container(
            expand=True,
            content=ft.Column([
                # 头部：大头像 + 标题 + 操作
                ft.Container(
                    padding=ft.Padding.symmetric(
                        horizontal=14 if is_mobile else 20, vertical=18),
                    content=ft.Row([
                        ft.Container(
                            width=48 if is_mobile else 56,
                            height=48 if is_mobile else 56,
                            border_radius=24 if is_mobile else 28,
                            bgcolor=PRIMARY, alignment=ft.Alignment.CENTER,
                            content=ft.Text(letter, color=readable_on(PRIMARY),
                                            weight=ft.FontWeight.BOLD,
                                            size=20 if is_mobile else 24),
                        ),
                        ft.Column([
                            ft.Text(entry.title or "(未命名)",
                                     size=18 if is_mobile else 20,
                                     weight=ft.FontWeight.BOLD,
                                     max_lines=2,
                                     overflow=ft.TextOverflow.ELLIPSIS),
                            ft.Text(f"更新于 {entry.updated or '—'}", size=12,
                                    color=ft.Colors.GREY_500),
                        ], spacing=2, expand=True),
                        ft.IconButton(icon=ft.Icons.EDIT, tooltip="编辑", on_click=edit),
                        ft.IconButton(icon=ft.Icons.DELETE_OUTLINE, tooltip="删除",
                                      icon_color=ft.Colors.RED_400, on_click=delete),
                    ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ),
                ft.Divider(height=1),
                *field_rows,
                ft.Container(height=10),
            ], spacing=0, scroll=ft.ScrollMode.AUTO),
        )

    def refresh_sidebar():
        items = filtered_entries()
        # 若当前选中项被筛掉，清空选中
        if state.get("selected_id") and not any(e.id == state["selected_id"] for e in items):
            state["selected_id"] = ""
        # 多选条状态
        multi_bar.visible = state["multi"]
        multi_count.value = f"已选 {len(state['checked'])}"
        all_sel = bool(items) and len(state["checked"]) >= len(items)
        select_all_btn.icon = (ft.Icons.CHECK_BOX if all_sel
                               else ft.Icons.CHECK_BOX_OUTLINE_BLANK)
        sidebar_list.controls.clear()
        if not items:
            sidebar_list.controls.append(
                ft.Container(
                    padding=30, alignment=ft.Alignment.CENTER,
                    content=ft.Column([
                        ft.Icon(ft.Icons.INBOX_OUTLINED, size=40, color=ft.Colors.GREY_400),
                        ft.Text("暂无记录，点右下角 + 添加", size=12, color=ft.Colors.GREY_500),
                    ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=8),
                )
            )
        else:
            for e in items:
                sidebar_list.controls.append(make_sidebar_item(e))
        build_detail()
        page.update()

    def open_editor(entry: Entry | None = None):
        is_new = entry is None
        entry = entry or Entry()
        f_title = ft.TextField(label="标题（如：微信 / 银行卡 / 邮箱）",
                               value=entry.title,
                               prefix_icon=ft.Icons.LABEL_OUTLINE, autofocus=is_new)

        # 字段行容器
        fields_column = ft.Column(spacing=8, tight=True)

        def make_field_row(label="", value="", ftype="text"):
            f_type = {"v": ftype}
            if is_mobile:
                f_label = ft.TextField(
                    hint_text="字段名", value=label, dense=True, expand=True,
                    filled=False, read_only=True,
                    text_size=13, text_style=ft.TextStyle(color=ft.Colors.GREY_700, weight=ft.FontWeight.W_500),
                    border=ft.InputBorder.NONE,
                    content_padding=ft.Padding.symmetric(horizontal=4, vertical=4),
                )
                edit_label_btn = ft.IconButton(
                    icon=ft.Icons.EDIT_OUTLINED, icon_size=16,
                    icon_color=ft.Colors.GREY_500, tooltip="编辑字段名",
                )
                def toggle_edit_label(e):
                    f_label.read_only = not f_label.read_only
                    if not f_label.read_only:
                        f_label.focus()
                    edit_label_btn.icon = ft.Icons.EDIT_OUTLINED if f_label.read_only else ft.Icons.CHECK
                    edit_label_btn.icon_color = ft.Colors.GREY_500 if f_label.read_only else PRIMARY
                    page.update()
                edit_label_btn.on_click = toggle_edit_label
            else:
                f_label = ft.TextField(
                    hint_text="字段名", value=label, width=120, dense=True,
                    filled=True, bgcolor=INPUT_BG,
                    border=ft.OutlineInputBorder(border_radius=ft.BorderRadius(8,8,8,8)),
                    content_padding=ft.Padding.symmetric(horizontal=10, vertical=8),
                )
            f_value = ft.TextField(
                hint_text="内容", value=value, dense=True, expand=True,
                filled=True, bgcolor=INPUT_BG,
                border=ft.OutlineInputBorder(border_radius=ft.BorderRadius(8,8,8,8)),
                content_padding=ft.Padding.symmetric(horizontal=10, vertical=8),
            )

            type_icon = ft.IconButton(icon=ft.Icons.TEXT_FIELDS, icon_size=18,
                                      tooltip="类型：点按切换 短文本/密码/长文本")
            del_btn = ft.IconButton(
                icon=ft.Icons.CLOSE, icon_size=18, icon_color=ft.Colors.RED_400,
                tooltip="删除此字段",
            )
            if is_mobile:
                row = ft.Column([
                    ft.Row([f_label, edit_label_btn, type_icon, del_btn], spacing=2,
                           vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    f_value,
                ], spacing=2, tight=True)
            else:
                row = ft.Row([f_label, f_value, type_icon, del_btn],
                             spacing=6, vertical_alignment=ft.CrossAxisAlignment.START)
            row._f_label = f_label
            row._f_value = f_value
            row._f_type = f_type

            def open_gen(e):
                f_len = ft.TextField(label="长度", value="16", width=90, dense=True,
                                     keyboard_type=ft.KeyboardType.NUMBER)
                cb_upper = ft.Checkbox(label="大写字母 A-Z", value=True)
                cb_lower = ft.Checkbox(label="小写字母 a-z", value=True)
                cb_digits = ft.Checkbox(label="数字 0-9", value=True)
                cb_symbols = ft.Checkbox(label="符号 !@#$", value=True)

                def do_gen(ev):
                    try:
                        n = int(f_len.value or 16)
                    except ValueError:
                        n = 16
                    f_value.value = generate_password(
                        n,
                        use_upper=bool(cb_upper.value),
                        use_lower=bool(cb_lower.value),
                        use_digits=bool(cb_digits.value),
                        use_symbols=bool(cb_symbols.value))
                    page.pop_dialog()
                    page.update()

                dlg = ft.AlertDialog(
                    title=ft.Text("随机生成密码"),
                    bgcolor=ft.Colors.WHITE,
                    content=ft.Container(
                        width=float("inf") if is_mobile else 300,
                        content=ft.Column([
                            f_len,
                            cb_upper, cb_lower, cb_digits, cb_symbols,
                        ], tight=True, spacing=6),
                    ),
                    actions=[
                        ft.TextButton(content=ft.Text("取消"), on_click=lambda e: page.pop_dialog()),
                        ft.FilledButton(content=ft.Text("生成"), on_click=do_gen),
                    ],
                )
                page.show_dialog(dlg)

            def apply_type():
                t = f_type["v"]

                def toggle_eye(e):
                    f_value.password = not f_value.password
                    f_value.can_reveal_password = not f_value.can_reveal_password
                    eye_btn.icon = (ft.Icons.VISIBILITY_OFF if f_value.password
                                    else ft.Icons.VISIBILITY)
                    page.update()

                eye_btn = ft.IconButton(
                    icon=ft.Icons.VISIBILITY_OFF, icon_size=18,
                    tooltip="显示/隐藏", on_click=toggle_eye)
                gen_suffix = ft.IconButton(icon=ft.Icons.PASSWORD, icon_size=18,
                                           tooltip="随机生成", on_click=open_gen)
                if t == "password":
                    f_value.password = True
                    f_value.can_reveal_password = True
                    f_value.multiline = True
                    f_value.min_lines = 1
                    f_value.max_lines = 2
                    f_value.hint_text = "密码"
                    f_value.suffix_icon = eye_btn
                    f_label.suffix_icon = gen_suffix
                    type_icon.icon = ft.Icons.KEY
                    type_icon.selected = True
                elif t == "longtext":
                    f_value.password = False
                    f_value.can_reveal_password = False
                    f_value.multiline = True
                    f_value.min_lines = 4
                    f_value.max_lines = None
                    f_value.hint_text = "长文本（可写多行，如备注/笔记）"
                    f_value.suffix_icon = None
                    f_label.suffix_icon = None
                    type_icon.icon = ft.Icons.DESCRIPTION
                    type_icon.selected = True
                else:
                    f_value.password = False
                    f_value.can_reveal_password = False
                    f_value.multiline = True
                    f_value.min_lines = 1
                    f_value.max_lines = 2
                    f_value.hint_text = "内容"
                    f_value.suffix_icon = None
                    f_label.suffix_icon = None
                    type_icon.icon = ft.Icons.TEXT_FIELDS
                    type_icon.selected = False
                page.update()

            def cycle_type(e):
                order = ["text", "password", "longtext"]
                cur = f_type["v"] if f_type["v"] in order else "text"
                f_type["v"] = order[(order.index(cur) + 1) % 3]
                apply_type()

            type_icon.on_click = cycle_type
            del_btn.on_click = lambda e: remove_row(row)
            apply_type()
            return row

        def add_row(label="", value="", ftype="text"):
            fields_column.controls.append(make_field_row(label, value, ftype))
            page.update()

        def remove_row(row):
            try:
                fields_column.controls.remove(row)
            except ValueError:
                pass
            page.update()

        # 初始化字段
        if entry.fields:
            for f in entry.fields:
                add_row(f.get("label", ""), f.get("value", ""), f.get("type", "text"))
        else:
            for label, ftype in TEMPLATES[DEFAULT_TEMPLATE]:
                add_row(label, "", ftype)

        # 模板选择
        def apply_template(e):
            name = dd_template.value or DEFAULT_TEMPLATE
            fields_column.controls.clear()
            for label, ftype in TEMPLATES[name]:
                add_row(label, "", ftype)
            page.update()

        dd_template = ft.Dropdown(
            label="模板", value=DEFAULT_TEMPLATE, width=float("inf") if is_mobile else 200, dense=True,
            options=[ft.dropdown.Option(name) for name in TEMPLATES],
            on_select=apply_template,
            expand=is_mobile,
        )

        def add_blank(e):
            add_row("", "", "text")

        def gen_for_last_password(e):
            for row in reversed(fields_column.controls):
                if row._f_type["v"] == "password":
                    row._f_value.value = generate_password(16)
                    page.update()
                    return
            toast("请先把某个字段切到「密码」类型（钥匙图标）")

        def save(e):
            title = (f_title.value or "").strip()
            if not title:
                toast("请填写标题")
                return
            collected = []
            for row in fields_column.controls:
                lbl = (row._f_label.value or "").strip()
                val = row._f_value.value or ""
                if not lbl and not val:
                    continue
                collected.append({
                    "label": lbl or "未命名字段",
                    "value": val,
                    "type": row._f_type["v"],
                })
            entry.title = title
            entry.fields = collected
            entry.updated = now_str()
            if is_new:
                state["entries"].append(entry)
                state["selected_id"] = entry.id
            else:
                for i, x in enumerate(state["entries"]):
                    if x.id == entry.id:
                        state["entries"][i] = entry
            if not persist():
                return
            close_overlay()
            toast("已保存")
            if is_mobile:
                # 保存后进入该记录详情视图，并显示返回列表的返回键
                state["_left_panel"].visible = False
                state["_right_panel"].visible = True
                if page.appbar is not None:
                    page.appbar.leading = ft.IconButton(
                        ft.Icons.ARROW_BACK, icon_color=readable_on(PRIMARY),
                        on_click=back_to_list)
            refresh_sidebar()

        card = ft.Container(
            width=float("inf") if is_mobile else 460,
            height=None if is_mobile else 560,
            content=ft.Column([
                f_title,
                dd_template,
                ft.Container(height=4),
                fields_column,
                ft.Container(
                    width=float("inf"),
                    padding=ft.Padding.symmetric(vertical=12),
                    border_radius=10,
                    bgcolor="#F2F3F7",
                    border=ft.Border.all(1, "#D8DCE3"),
                    alignment=ft.Alignment.CENTER,
                    content=ft.Row([
                        ft.Icon(ft.Icons.ADD, size=18, color=ft.Colors.GREY_500),
                        ft.Text("添加字段", size=13, color=ft.Colors.GREY_600),
                    ], alignment=ft.MainAxisAlignment.CENTER, spacing=6, tight=True),
                    on_click=add_blank,
                ),
            ], tight=True, spacing=10,
                # 手机上让整个对话框滚动（含标题/按钮），键盘弹起也不会被切掉
                scroll=None if is_mobile else ft.ScrollMode.AUTO),
        )

        def close_overlay():
            page.pop_dialog()

        dlg = ft.AlertDialog(
            title=ft.Text("添加内容" if is_new else "编辑内容"),
            bgcolor=ft.Colors.WHITE,
            modal=True,
            scrollable=is_mobile,
            content=card,
            actions=[
                ft.TextButton(content=ft.Text("取消"), on_click=lambda e: close_overlay()),
                ft.FilledButton(content=ft.Text("保存"), on_click=save),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        page.show_dialog(dlg)

    def open_theme_dialog(e=None):
        """主题与背景设置：主题色 / 左右背景色 / 背景图片与透明度。"""
        def chip(color):
            return ft.Container(width=34, height=34, border_radius=9,
                                bgcolor=color, border=ft.Border.all(1, "#D8DCE3"))

        theme_chip = chip(PRIMARY)
        theme_hex = ft.Text(PRIMARY.upper(), size=12, color=ft.Colors.GREY_600)
        left_chip = chip(settings.get("left_bg") or DEFAULT_LEFT_BG)
        left_hex = ft.Text((settings.get("left_bg") or DEFAULT_LEFT_BG).upper(),
                           size=12, color=ft.Colors.GREY_600)
        right_chip = chip(settings.get("right_bg") or DEFAULT_RIGHT_BG)
        right_hex = ft.Text((settings.get("right_bg") or DEFAULT_RIGHT_BG).upper(),
                            size=12, color=ft.Colors.GREY_600)

        def set_theme(c):
            global PRIMARY
            PRIMARY = c
            settings["theme"] = c
            save_settings(settings)
            theme_chip.bgcolor = c
            theme_hex.value = c.upper()
            page.theme = ft.Theme(color_scheme_seed=c)
            if state.get("vault_name"):
                view_vault()
            else:
                page.update()

        def set_left(c):
            settings["left_bg"] = c
            save_settings(settings)
            left_chip.bgcolor = c
            left_hex.value = c.upper()
            apply_panel_colors()

        def set_right(c):
            settings["right_bg"] = c
            save_settings(settings)
            right_chip.bgcolor = c
            right_hex.value = c.upper()
            apply_panel_colors()

        def color_row(label, chip_, hex_, on_pick):
            return ft.Row([
                chip_,
                ft.Column([ft.Text(label, size=13), hex_],
                          spacing=0, tight=True, expand=True),
                ft.TextButton(content=ft.Text("调整"), on_click=on_pick),
            ], vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=12)

        img_state = ft.Text(Path(bg_image_path()).name if bg_image_path() else "未设置",
                            size=12, color=ft.Colors.GREY_600)
        opacity_label = ft.Text(f"{int(bg_opacity() * 100)}%", size=12,
                                color=ft.Colors.GREY_600)
        opacity_slider = ft.Slider(min=0, max=1, divisions=20, value=bg_opacity(),
                                   label=None, active_color=PRIMARY, expand=True)

        def on_opacity(e):
            v = float(e.control.value or 0)
            settings["bg_opacity"] = v
            opacity_label.value = f"{int(v * 100)}%"
            apply_bg_opacity(v)

        def on_opacity_end(e):
            save_settings(settings)

        opacity_slider.on_change = on_opacity
        opacity_slider.on_change_end = on_opacity_end

        async def choose_bg(e=None):
            try:
                files = await file_picker.pick_files(
                    dialog_title="选择背景图片",
                    file_type=ft.FilePickerFileType.IMAGE,
                    allow_multiple=False)
            except Exception as ex:
                toast(f"选择图片失败：{ex}")
                return
            if not files:
                return
            src = files[0].path
            if not src:
                toast("未获取到图片路径")
                return
            try:
                import shutil, time
                bg_dir = BASE_DIR / "backgrounds"
                bg_dir.mkdir(parents=True, exist_ok=True)
                ext = Path(src).suffix.lower().lstrip(".") or "png"
                if ext not in ("png", "jpg", "jpeg", "webp", "bmp", "gif"):
                    ext = "png"
                dst = bg_dir / f"bg_{int(time.time())}.{ext}"
                shutil.copy(src, dst)
                for old in bg_dir.glob("bg_*"):
                    if old.name != dst.name:
                        try:
                            old.unlink()
                        except Exception:
                            pass
            except Exception as ex:
                toast(f"保存图片失败：{ex}")
                return
            img_state.value = dst.name
            set_background_image(str(dst))
            toast("背景图片已设置")

        def clear_bg(e=None):
            img_state.value = "未设置"
            set_background_image("")
            toast("已清除背景图片")

        def reset_all(e=None):
            global PRIMARY
            PRIMARY = THEME_COLORS[DEFAULT_THEME]
            settings.update({
                "theme": DEFAULT_THEME,
                "left_bg": DEFAULT_LEFT_BG,
                "right_bg": DEFAULT_RIGHT_BG,
                "bg_image": "",
                "bg_opacity": 0.35,
            })
            save_settings(settings)
            page.theme = ft.Theme(color_scheme_seed=PRIMARY)
            page.pop_dialog()
            toast("已恢复默认外观")
            if state.get("vault_name"):
                view_vault()
            else:
                page.update()

        dlg = ft.AlertDialog(
            title=ft.Text("主题与背景"),
            bgcolor=ft.Colors.WHITE,
            modal=True,
            content=ft.Container(
                width=float("inf") if is_mobile else 410,
                content=ft.Column([
                    color_row("主题色（标题栏 / 按钮）", theme_chip, theme_hex,
                              lambda e: open_rgb_picker("主题色", PRIMARY, set_theme)),
                    ft.Divider(height=1),
                    color_row("左侧背景色", left_chip, left_hex,
                              lambda e: open_rgb_picker(
                                  "左侧背景色",
                                  settings.get("left_bg") or DEFAULT_LEFT_BG,
                                  set_left)),
                    color_row("右侧背景色", right_chip, right_hex,
                              lambda e: open_rgb_picker(
                                  "右侧背景色",
                                  settings.get("right_bg") or DEFAULT_RIGHT_BG,
                                  set_right)),
                    ft.Divider(height=1),
                    ft.Row([
                        ft.Column([ft.Text("背景图片", size=13), img_state],
                                  spacing=0, tight=True, expand=True),
                        ft.TextButton(content=ft.Text("选择图片"),
                                      icon=ft.Icons.IMAGE, on_click=choose_bg),
                        ft.TextButton(content=ft.Text("清除"), on_click=clear_bg),
                    ], vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=6),
                    ft.Row([
                        ft.Text("图片透明度", size=13, width=88),
                        opacity_slider, opacity_label,
                    ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    ft.Text("提示：左右背景用浅色、图片透明度调低，记录看着更清楚。",
                            size=11, color=ft.Colors.GREY_500),
                ], tight=True, spacing=12),
            ),
            actions=[
                ft.TextButton(content=ft.Text("恢复默认"), on_click=reset_all),
                ft.FilledButton(content=ft.Text("完成"),
                                on_click=lambda e: page.pop_dialog()),
            ],
        )
        page.show_dialog(dlg)

    def lock(e):
        state["master"] = ""
        state["entries"] = []
        state["vault_name"] = ""
        state["multi"] = False
        state["checked"] = []
        view_login()

    def view_vault():
        # 先显式卸载上一界面的顶栏/悬浮按钮/正文，并立即同步给客户端，
        # 避免安卓端旧控件（旧顶栏头像或登录卡片头像）残留形成重复头像
        page.appbar = None
        page.floating_action_button = None
        page.clean()
        sidebar_list.controls.clear()
        # 左上角库头像
        vcfg = load_avatar_cfg().get(state["vault_name"], {})
        vimg = vcfg.get("image", "")
        vcolor = vcfg.get("color", PRIMARY)
        vemoji = vcfg.get("emoji", "")
        vletter = (state["vault_name"][0] if state["vault_name"] else "?").upper()
        if vimg and Path(vimg).exists():
            av_inner = ft.Image(src=vimg, width=30, height=30,
                                fit=ft.BoxFit.COVER, border_radius=15)
        else:
            av_inner = ft.Text(vemoji or vletter, size=14,
                               color=readable_on(vcolor),
                               weight=ft.FontWeight.BOLD)
        on_bar = readable_on(PRIMARY)   # 浅色主题时标题栏用深色字，免得看不清
        appbar_avatar = ft.Container(
            width=30, height=30, border_radius=15,
            bgcolor=ft.Colors.TRANSPARENT if vimg else vcolor,
            alignment=ft.Alignment.CENTER, content=av_inner,
            on_click=lambda e: lock(e),
            tooltip="点击头像切换 / 锁定密码库",
        )
        page.appbar = ft.AppBar(
            # 头像右边直接显示当前库名字；点头像就回到选库界面（不再单独放锁图标）
            # 主列表界面不显示返回键：Flet 会为可返回历史自动补默认箭头，这里强制隐藏
            leading=ft.Container(visible=False),
            title=ft.Row([
                appbar_avatar,
                ft.Text(state["vault_name"] or "我的密码本", size=16,
                        color=on_bar, weight=ft.FontWeight.W_500,
                        overflow=ft.TextOverflow.ELLIPSIS, max_lines=1),
            ], tight=True, spacing=10,
                vertical_alignment=ft.CrossAxisAlignment.CENTER),
            bgcolor=PRIMARY,
            color=on_bar,
            actions=[
                ft.IconButton(ft.Icons.CHECKLIST, tooltip="多选",
                              icon_color=on_bar,
                              on_click=lambda e: exit_multi() if state["multi"] else enter_multi()),
                ft.IconButton(ft.Icons.PALETTE_OUTLINED, tooltip="主题与背景",
                              icon_color=on_bar, on_click=open_theme_dialog),
                ft.PopupMenuButton(
                    icon=ft.Icons.UPLOAD_FILE,
                    tooltip="导出",
                    icon_color=on_bar,
                    items=[
                        ft.PopupMenuItem(content=ft.Text("加密导出 (.vault)"),
                                         icon=ft.Icons.SHIELD_OUTLINED,
                                         on_click=export_vault_encrypted),
                        ft.PopupMenuItem(content=ft.Text("明文导出 (.txt，密码可见)"),
                                         icon=ft.Icons.DESCRIPTION_OUTLINED,
                                         on_click=export_vault_text),
                        ft.PopupMenuItem(content=ft.Text("明文二维码（单码，文本）"),
                                         icon=ft.Icons.QR_CODE_2,
                                         on_click=open_text_qr_export_dialog),
                    ],
                ),
            ],
        )
        page.floating_action_button = ft.FloatingActionButton(
            icon=ft.Icons.ADD, bgcolor=PRIMARY, foreground_color=on_bar,
            on_click=lambda e: open_editor(None),
        )
        left_color = panel_bg("left_bg", DEFAULT_LEFT_BG)
        right_color = panel_bg("right_bg", DEFAULT_RIGHT_BG)
        # 左栏：搜索 + 多选条 + 记录列表
        if is_mobile:
            left_panel = ft.Container(
                expand=True, bgcolor=left_color,
                content=ft.Column([
                    ft.Container(search_box, padding=ft.Padding.symmetric(horizontal=12, vertical=10)),
                    multi_bar,
                    ft.Divider(height=1),
                    ft.Container(sidebar_list, expand=True,
                                 padding=ft.Padding.symmetric(vertical=4)),
                ], spacing=0, expand=True),
            )
        else:
            left_panel = ft.Container(
                width=280, bgcolor=left_color,
                border=ft.Border(right=ft.BorderSide(1, "#E2E5EA")),
                content=ft.Column([
                    ft.Container(search_box, padding=ft.Padding.symmetric(horizontal=12, vertical=10)),
                    multi_bar,
                    ft.Divider(height=1),
                    ft.Container(sidebar_list, expand=True,
                                 padding=ft.Padding.symmetric(vertical=4)),
                ], spacing=0, expand=True,
                   horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
            )
        # 右栏：详情
        right_panel = ft.Container(detail_area, expand=True, bgcolor=right_color,
                                   visible=not is_mobile)
        state["_left_panel"] = left_panel
        state["_right_panel"] = right_panel

        # 可拖拽分栏条（仅桌面端）
        drag_handle = ft.Container()
        if not is_mobile:
            def on_drag_start(e):
                state["_drag_start_x"] = e.global_position.x
                state["_drag_start_w"] = state["_left_panel"].width or 280
            def on_drag(e):
                sx = state.get("_drag_start_x", e.global_position.x)
                sw = state.get("_drag_start_w", 280)
                dx = e.global_position.x - sx
                new_w = max(180, min(500, sw + dx))
                state["_left_panel"].width = new_w
                page.update()
            drag_handle = ft.GestureDetector(
                content=ft.Container(
                    width=12, bgcolor="#E2E5EA",
                    alignment=ft.Alignment.CENTER,
                ),
                on_pan_start=on_drag_start,
                on_pan_update=on_drag,
                mouse_cursor=ft.MouseCursor.RESIZE_LEFT_RIGHT,
            )

        main_row = ft.Row([left_panel, drag_handle, right_panel],
                          expand=True, spacing=0)
        bg_img = bg_image_path()
        state["_bg_layer"] = None
        if bg_img:
            # 背景图片单独一层，调透明度只影响图片，不影响上面的文字
            layer = ft.Container(
                left=0, top=0, right=0, bottom=0,
                opacity=bg_opacity(),
                image=ft.DecorationImage(src=bg_img, fit=ft.BoxFit.COVER),
            )
            state["_bg_layer"] = layer
            page.add(ft.Stack([
                ft.Container(left=0, top=0, right=0, bottom=0,
                             bgcolor=DEFAULT_LEFT_BG),
                layer,
                ft.Container(left=0, top=0, right=0, bottom=0, content=main_row),
            ], expand=True))
        else:
            page.add(main_row)
        refresh_sidebar()

    def back_to_list(e=None):
        state["selected_id"] = ""
        state["_left_panel"].visible = True
        state["_right_panel"].visible = False
        detail_area.content = ft.Container()
        # 回到主列表后移除返回键，避免出现点击无效的返回箭头
        if is_mobile and page.appbar is not None:
            page.appbar.leading = ft.Container(visible=False)
        refresh_sidebar()

    # ---------- 启动 ----------
    view_login()


if __name__ == "__main__":
    ft.run(main)
