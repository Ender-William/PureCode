"""仅在项目范围内进行有界读取，严格解码后检查 Word XML 可接受的文本。"""

import codecs
import re
from dataclasses import dataclass, field
from enum import StrEnum
from hashlib import sha256
from pathlib import Path

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_BATCH_BYTES = 64 * 1024 * 1024
FALLBACK_ENCODINGS = ("utf-8", "gb18030")
MANUAL_ENCODINGS = ("utf-8", "gb18030", "utf-16-le", "utf-16-be", "big5", "cp1252")
BYTE_MARKS = (
    (codecs.BOM_UTF32_LE, "utf-32"), (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16"),
)
DOC_SUFFIXES = frozenset({".doc", ".docx", ".docm", ".pdf", ".xlsx", ".pptx", ".odt"})
BINARY_MARKS = (b"PK\x03\x04", b"\xd0\xcf\x11\xe0", b"%PDF-", b"\x89PNG", b"\xff\xd8\xff", b"\x7fELF")
INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
PRIVATE_NAMES = frozenset({
    ".env", ".envrc", ".netrc", ".pypirc", ".npmrc", ".git-credentials", ".plugin_info.json",
    "id_rsa", "id_ed25519", "credentials", "credentials.json", "secrets.json", "config.json",
    "settings.json", "appsettings.json", "local.properties", "wp-config.php", "web.config",
    ".gitignore", ".gitattributes", ".gitmodules", ".htpasswd", ".npmignore", ".dockerignore",
    "config.php", "config.xml", "settings.xml", "settings.jsonc", "config.jsonc", "secrets.rb",
    "config.yml", "config.yaml", "config.toml", "application.yml", "application.properties",
})
PRIVATE_SUFFIXES = frozenset({".config", ".ini", ".env", ".pem", ".key", ".p12", ".pfx", ".jks"})


class EmptyKind(StrEnum):
    """区分原文件的三种空内容和按规则清理后才变空的结果。"""

    ZERO_BYTES = "zero_bytes"
    BOM_ONLY = "bom_only"
    WHITESPACE = "whitespace"
    AFTER_CLEANUP = "after_cleanup"


class Issue(StrEnum):
    """检查原因码，供翻译和自动化使用，避免日志带出文件正文。"""

    OUTSIDE = "outside"
    UNREADABLE = "unreadable"
    LARGE = "large"
    BUDGET = "budget"
    DOCUMENT = "document"
    BINARY = "binary"
    DECODE = "decode"
    CONTROL = "control"
    PRIVATE = "private"
    UNKNOWN = "unknown"
    EMPTY = "empty"
    EXCLUDED = "excluded"
    ORIGINAL = "original"
    UNCERTAIN = "uncertain"
    DEPENDENCY = "dependency"


@dataclass(frozen=True, slots=True)
class Source:
    """单个文件的读取结果，正文仅在当前检查中使用，默认不进入 repr。"""

    text: str = field(default="", repr=False)
    encoding: str = ""
    issue: Issue | None = None
    size: int = 0
    digest: str = field(default="", repr=False)

    @property
    def empty_kind(self) -> EmptyKind | None:
        """只判断成功读取并严格解码的原文。非空字节解码为空时仅有 BOM。"""
        if self.issue is not None:
            return None
        if not self.text:
            return EmptyKind.BOM_ONLY if self.size else EmptyKind.ZERO_BYTES
        return EmptyKind.WHITESPACE if self.text.isspace() else None


def is_private(path: Path) -> bool:
    """按路径提示潜在私密配置，无法推断任意文件的实际内容。"""
    name = path.name.casefold()
    return (name in PRIVATE_NAMES or name.startswith((".env.", "secrets.", "credentials.", "appsettings."))
            or path.suffix.casefold() in PRIVATE_SUFFIXES
            or any(part.casefold() in {".ssh", ".aws", ".kube", ".gnupg"} for part in path.parts))


def _encodings(data: bytes, manual: str) -> tuple[str, ...]:
    """BOM 优先，避免把 UTF-32 的头两个字节误当 UTF-16。"""
    for prefix, encoding in BYTE_MARKS:
        if data.startswith(prefix):
            return (encoding,)
    return (manual,) if manual else FALLBACK_ENCODINGS


def decode(data: bytes, path: Path, manual: str = "") -> Source:
    """严格解码字节串并归一化行尾，失败返回原因，不用替换字符掩盖损坏。"""
    if manual and manual not in MANUAL_ENCODINGS:
        raise ValueError("不支持的文件编码")
    signature = sha256(data).hexdigest()
    if not data:
        return Source(digest=signature)
    if data.startswith(BINARY_MARKS):
        issue = Issue.DOCUMENT if path.suffix.casefold() in DOC_SUFFIXES else Issue.BINARY
        return Source(issue=issue, size=len(data), digest=signature)
    return _decode_text(data, manual, signature)


def _decode_text(data: bytes, manual: str, signature: str) -> Source:
    """尝试候选编码，优先排除无效 XML 字符再判定空白。"""
    for encoding in _encodings(data, manual):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if INVALID_XML.search(text):
            reason = Issue.BINARY if "\0" in text else Issue.CONTROL
            return Source("", encoding, reason, len(data), signature)
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        return Source(normalized, encoding, None, len(data), signature)
    return Source(issue=Issue.DECODE, size=len(data), digest=signature)


def read_source(root: Path, relative: str, manual: str = "", budget: int = MAX_BATCH_BYTES) -> Source:
    """读取项目内普通文件，拒绝路径越界、设备、过大文件和总量超限。"""
    path = root / relative
    try:
        if Path(relative).anchor or ".." in Path(relative).parts or ":" in relative:
            return Source(issue=Issue.OUTSIDE)
        if not path.resolve().is_relative_to(root) or path.is_symlink():
            return Source(issue=Issue.OUTSIDE)
        if not path.is_file():
            return Source(issue=Issue.UNREADABLE)
        limit = min(budget, MAX_FILE_BYTES)
        if path.stat().st_size <= limit:
            with path.open("rb") as stream:
                data = stream.read(limit + 1)
            if len(data) <= limit:
                return decode(data, path, manual)
        return Source(issue=Issue.BUDGET if budget < MAX_FILE_BYTES else Issue.LARGE)
    except OSError:
        return Source(issue=Issue.UNREADABLE)
