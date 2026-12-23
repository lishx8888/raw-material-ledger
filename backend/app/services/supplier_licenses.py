from pathlib import Path
from uuid import uuid4

from app.config import get_settings


MAX_LICENSE_SIZE = 5 * 1024 * 1024

LICENSE_TYPES = {
    ".jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    ".pdf": ("application/pdf", (b"%PDF-",)),
}


def supplier_license_dir() -> Path:
    directory = Path(get_settings().upload_dir) / "suppliers"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def license_file_path(stored_name: str) -> Path:
    return supplier_license_dir() / Path(stored_name).name


def save_supplier_license(content: bytes, original_name: str) -> tuple[str, str, int]:
    suffix = Path(original_name).suffix.lower()
    if suffix not in LICENSE_TYPES:
        raise ValueError("仅支持 JPG、PNG 或 PDF 格式的营业执照附件")
    content_type, signatures = LICENSE_TYPES[suffix]
    if not content or not any(content.startswith(signature) for signature in signatures):
        raise ValueError("营业执照附件内容与文件格式不符")
    stored_name = f"{uuid4().hex}{suffix}"
    license_file_path(stored_name).write_bytes(content)
    return stored_name, content_type, len(content)


def delete_license_file(stored_name: str | None) -> None:
    if not stored_name:
        return
    try:
        license_file_path(stored_name).unlink(missing_ok=True)
    except OSError:
        pass
