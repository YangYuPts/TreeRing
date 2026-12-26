"""备份文件加密：AES-256-GCM + PBKDF2-HMAC-SHA256（零额外服务，纯本地）。

加密后的备份仍是一个 JSON 文件（信封格式）：

    {
      "format": "treering-export-encrypted",
      "version": 1,
      "exported_at": "...",
      "kdf": "pbkdf2-sha256",
      "iterations": 600000,
      "cipher": "aes-256-gcm",
      "salt": "<base64>",
      "nonce": "<base64>",
      "ciphertext": "<base64>"
    }

- 密钥由用户密码 + 随机 salt 经 PBKDF2 派生（32 字节），内存中不落盘；
- 明文为原始备份 JSON 的紧凑编码，AES-GCM 同时提供机密性与完整性校验；
- KDF 参数与 salt 作为附加认证数据（AAD），被改动会导致解密失败；
- 密码错误与文件被篡改都表现为 GCM 校验失败，统一提示「密码错误，或备份文件已损坏」。
"""

from __future__ import annotations

import base64
import binascii
import json
import os
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ENCRYPTED_FORMAT = "treering-export-encrypted"
ENCRYPTED_VERSION = 1
KDF_NAME = "pbkdf2-sha256"
CIPHER_NAME = "aes-256-gcm"
ITERATIONS = 600_000
MIN_ITERATIONS = 100_000
MAX_ITERATIONS = 5_000_000
SALT_BYTES = 16
NONCE_BYTES = 12
MIN_PASSWORD_LENGTH = 6


class BackupPasswordError(ValueError):
    """密码为空/太短，或解密时密码错误。"""


def is_encrypted(payload: Any) -> bool:
    """判断一个 JSON 负载是不是加密备份信封。"""
    return isinstance(payload, dict) and payload.get("format") == ENCRYPTED_FORMAT


def _b64encode(value: bytes) -> str:
    return base64.b64encode(value).decode("ascii")


def _b64decode(value: Any, field: str) -> bytes:
    if not isinstance(value, str) or not value:
        raise ValueError(f"加密备份缺少字段：{field}")
    try:
        return base64.b64decode(value.encode("ascii"), validate=True)
    except (binascii.Error, UnicodeEncodeError) as exc:
        raise ValueError(f"加密备份字段 {field} 不是合法的 base64") from exc


def _derive_key(password: str, salt: bytes, iterations: int) -> bytes:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=iterations,
    )
    return kdf.derive(password.encode("utf-8"))


def _aad(iterations: int, salt_b64: str) -> bytes:
    return (
        f"{ENCRYPTED_FORMAT}|{ENCRYPTED_VERSION}|{KDF_NAME}|{iterations}|"
        f"{CIPHER_NAME}|{salt_b64}"
    ).encode("ascii")


def encrypt_backup(payload: dict[str, Any], password: str) -> dict[str, Any]:
    """用用户密码加密原始备份 JSON，返回信封对象。"""
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        raise BackupPasswordError(f"加密密码至少 {MIN_PASSWORD_LENGTH} 位")
    salt = os.urandom(SALT_BYTES)
    nonce = os.urandom(NONCE_BYTES)
    salt_b64 = _b64encode(salt)
    plaintext = json.dumps(
        payload, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    cipher = AESGCM(_derive_key(password, salt, ITERATIONS))
    ciphertext = cipher.encrypt(nonce, plaintext, _aad(ITERATIONS, salt_b64))
    return {
        "format": ENCRYPTED_FORMAT,
        "version": ENCRYPTED_VERSION,
        "exported_at": payload.get("exported_at"),
        "kdf": KDF_NAME,
        "iterations": ITERATIONS,
        "cipher": CIPHER_NAME,
        "salt": salt_b64,
        "nonce": _b64encode(nonce),
        "ciphertext": _b64encode(ciphertext),
    }


def decrypt_backup(envelope: Any, password: str) -> dict[str, Any]:
    """解密信封并返回原始备份对象；失败抛 ValueError（密码错误为 BackupPasswordError）。"""
    if not is_encrypted(envelope):
        raise ValueError("这不是加密的 TreeRing 备份文件")
    if not isinstance(password, str) or not password:
        raise BackupPasswordError("这份备份已加密，请输入导出时设置的密码")

    version = envelope.get("version")
    if version != ENCRYPTED_VERSION:
        raise ValueError(f"不支持的加密备份版本：{version!r}")
    if envelope.get("kdf") != KDF_NAME or envelope.get("cipher") != CIPHER_NAME:
        raise ValueError("不支持的加密方式（仅支持 PBKDF2-SHA256 + AES-256-GCM）")
    iterations = envelope.get("iterations")
    if (
        not isinstance(iterations, int)
        or isinstance(iterations, bool)
        or not MIN_ITERATIONS <= iterations <= MAX_ITERATIONS
    ):
        raise ValueError("加密备份的密钥派生参数无效")

    salt = _b64decode(envelope.get("salt"), "salt")
    nonce = _b64decode(envelope.get("nonce"), "nonce")
    ciphertext = _b64decode(envelope.get("ciphertext"), "ciphertext")
    if len(salt) != SALT_BYTES or len(nonce) != NONCE_BYTES:
        raise ValueError("加密备份的随机参数长度不正确")

    cipher = AESGCM(_derive_key(password, salt, iterations))
    try:
        plaintext = cipher.decrypt(
            nonce, ciphertext, _aad(iterations, envelope["salt"])
        )
    except InvalidTag:
        raise BackupPasswordError("密码错误，或备份文件已损坏") from None
    try:
        decoded = json.loads(plaintext.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("备份已解密，但内容不是合法的 JSON") from exc
    if not isinstance(decoded, dict):
        raise ValueError("备份已解密，但内容格式不正确")
    return decoded
