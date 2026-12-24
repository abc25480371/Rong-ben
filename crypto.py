"""
加密核心模块
============
设计参考 KeePassXC 的离线加密思路：
- 主密码从不落地，仅在内存中使用；
- 用 PBKDF2-HMAC-SHA256（随机 salt + 高迭代次数）从主密码派生 32 字节密钥；
- 用 AES-256-GCM 加密整个密码库 JSON（GCM 自带完整性校验，篡改即解密失败）；
- 每次保存都生成新的随机 nonce，避免重用。

文件格式（明文外壳是 JSON，里面 data 字段是密文）：
{
  "version": 1,
  "kdf": {"salt": "<base64>", "iterations": 480000},
  "nonce": "<base64>",
  "data":  "<base64  AES-256-GCM 密文>"
}
解密后得到的明文 JSON 内含固定魔数 magic，用来判断主密码是否正确。
"""

from __future__ import annotations

import base64
import json
import os
import secrets
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import List

from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# 与 KeePass 现代版本同量级的迭代次数，暴力破解成本很高
ITERATIONS = 480_000
MAGIC = "PWVAULT_OK_v1"


class VaultError(Exception):
    """加解密相关错误（主密码错误、文件损坏等）。"""


def _b64e(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _b64d(s: str) -> bytes:
    return base64.b64decode(s.encode("ascii"))


def derive_key(master_password: str, salt: bytes, iterations: int = ITERATIONS) -> bytes:
    """从主密码派生 32 字节 AES-256 密钥。"""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=iterations,
        backend=default_backend(),
    )
    return kdf.derive(master_password.encode("utf-8"))


@dataclass
class Entry:
    id: str = field(default_factory=lambda: secrets.token_hex(8))
    title: str = ""        # 主标题（列表里显示的名字）
    fields: list = field(default_factory=list)  # [{"label":str,"value":str,"secret":bool}, ...]
    updated: str = ""      # 更新时间

    def first_value(self) -> str:
        """侧栏副标题：第一个非空字段的值。"""
        for f in self.fields:
            if f.get("value"):
                return f["value"]
        return "未填写内容"


def _norm_field(f: dict) -> dict:
    """统一字段结构：{label, value, type}，type ∈ text/password/longtext。"""
    t = f.get("type")
    if t not in ("text", "password", "longtext"):
        t = "password" if f.get("secret") else "text"
    return {"label": f.get("label", ""), "value": f.get("value", ""), "type": t}


def _normalize_entry(item: dict) -> Entry:
    """兼容旧版固定字段（username/password/url/notes），自动迁移到 fields 列表。"""
    if "fields" in item and isinstance(item["fields"], list):
        return Entry(
            id=item.get("id") or secrets.token_hex(8),
            title=item.get("title", ""),
            fields=[_norm_field(f) for f in item["fields"]],
            updated=item.get("updated", ""),
        )
    # 旧格式 → 迁移
    fields = []
    if item.get("username"):
        fields.append({"label": "账号", "value": item["username"], "type": "text"})
    if item.get("password"):
        fields.append({"label": "密码", "value": item["password"], "type": "password"})
    if item.get("url"):
        fields.append({"label": "登录网址", "value": item["url"], "type": "text"})
    if item.get("notes"):
        fields.append({"label": "备注", "value": item["notes"], "type": "longtext"})
    return Entry(
        id=item.get("id") or secrets.token_hex(8),
        title=item.get("title", ""),
        fields=fields,
        updated=item.get("updated", ""),
    )


def _empty_vault() -> dict:
    return {"magic": MAGIC, "entries": []}


def create_vault(master_password: str) -> bytes:
    """新建一个空密码库，返回加密后的文件内容（bytes）。"""
    if not master_password:
        raise VaultError("主密码不能为空")
    salt = os.urandom(16)
    key = derive_key(master_password, salt)
    plaintext = json.dumps(_empty_vault(), ensure_ascii=False).encode("utf-8")
    nonce = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, None)
    envelope = {
        "version": 1,
        "kdf": {"salt": _b64e(salt), "iterations": ITERATIONS},
        "nonce": _b64e(nonce),
        "data": _b64e(ciphertext),
    }
    return json.dumps(envelope).encode("utf-8")


def unlock_vault(master_password: str, file_bytes: bytes) -> List[Entry]:
    """用主密码解锁。成功返回 Entry 列表；失败抛 VaultError。"""
    try:
        envelope = json.loads(file_bytes.decode("utf-8"))
        salt = _b64d(envelope["kdf"]["salt"])
        iterations = int(envelope["kdf"]["iterations"])
        nonce = _b64d(envelope["nonce"])
        ciphertext = _b64d(envelope["data"])
    except Exception as e:  # noqa: BLE001
        raise VaultError("密码库文件格式损坏") from e

    key = derive_key(master_password, salt, iterations)
    try:
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, None)
    except Exception as e:  # noqa: BLE001
        raise VaultError("主密码错误") from e

    try:
        vault = json.loads(plaintext.decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        raise VaultError("密码库内容损坏") from e

    if vault.get("magic") != MAGIC:
        raise VaultError("主密码错误")

    return [_normalize_entry(item) for item in vault.get("entries", [])]


def encrypt_entries(master_password: str, entries: List[Entry]) -> bytes:
    """把当前 Entry 列表重新加密，返回新的文件内容（每次生成新 salt/nonce）。"""
    salt = os.urandom(16)
    key = derive_key(master_password, salt)
    vault = {
        "magic": MAGIC,
        "entries": [asdict(e) for e in entries],
    }
    plaintext = json.dumps(vault, ensure_ascii=False).encode("utf-8")
    nonce = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, None)
    envelope = {
        "version": 1,
        "kdf": {"salt": _b64e(salt), "iterations": ITERATIONS},
        "nonce": _b64e(nonce),
        "data": _b64e(ciphertext),
    }
    return json.dumps(envelope).encode("utf-8")


def generate_password(length: int = 16, use_upper: bool = True,
                      use_lower: bool = True, use_digits: bool = True,
                      use_symbols: bool = True) -> str:
    """生成随机强密码，可分别开关各类字符。"""
    import string
    alphabet = ""
    if use_upper:
        alphabet += string.ascii_uppercase
    if use_lower:
        alphabet += string.ascii_lowercase
    if use_digits:
        alphabet += string.digits
    if use_symbols:
        alphabet += "!@#$%^&*()-_=+[]{}<>?"
    if not alphabet:
        alphabet = string.ascii_letters
    length = max(4, int(length))
    return "".join(secrets.choice(alphabet) for _ in range(length))




def make_qr_png(text: str, out_path: Path, box_size: int = 8,
                ec_level: str = "M") -> bool:
    """把一段文本渲染成二维码 PNG；缺少依赖时返回 False。

    ec_level: 纠错等级，"L" 容量最大（适合塞更多文本），"M" 容错更好。
    """
    try:
        import qrcode
        ec_map = {
            "L": qrcode.constants.ERROR_CORRECT_L,
            "M": qrcode.constants.ERROR_CORRECT_M,
            "Q": qrcode.constants.ERROR_CORRECT_Q,
            "H": qrcode.constants.ERROR_CORRECT_H,
        }
        qr = qrcode.QRCode(error_correction=ec_map.get(ec_level, ec_map["M"]),
                           box_size=box_size, border=2)
        qr.add_data(text, optimize=20)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        img.save(str(out_path))
        return True
    except Exception:
        return None


# ---------- 明文二维码协议（单码，只含可读文本） ----------
# 前缀 PWVT1，后面跟 entries_to_text 生成的纯文本。
QR_TEXT_PREFIX = "PWVT1"
# 单枚二维码 UTF-8 字节上限。版本 40-L 理论约 2953 字节，这里留足扫码余量。
QR_TEXT_MAX_BYTES = 2500


def build_text_qr(text: str) -> str:
    """把明文记录文本包成单枚二维码文本。"""
    return f"{QR_TEXT_PREFIX}\n{text}"


def parse_text_qr(raw: str) -> str | None:
    """识别明文二维码文本，返回去掉前缀后的正文；不是明文码返回 None。"""
    raw = (raw or "").strip()
    if raw.startswith(QR_TEXT_PREFIX + "\n"):
        return raw.split("\n", 1)[1].strip("\n")
    if raw.startswith(QR_TEXT_PREFIX + "|"):
        return raw.split("|", 1)[1].strip("\n")
    # 兜底：旧数据或被扫码器去掉前缀时，含记录标题分隔符就按明文处理
    if "=== " in raw:
        return raw
    return None


def text_qr_byte_length(text: str) -> int:
    """明文二维码文本的 UTF-8 字节数（含前缀）。"""
    return len(build_text_qr(text).encode("utf-8"))
