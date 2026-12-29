import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from cryptography.fernet import Fernet

from app.core.config import settings
from app.core.http import BusinessError


def document_cipher() -> Fernet:
    if settings.identity_document_key:
        return Fernet(settings.identity_document_key.get_secret_value())
    if settings.app_env == "production":
        raise BusinessError(503, "IDENTITY_STORAGE_UNAVAILABLE", "实名材料存储尚未配置")
    root = settings.private_file_root
    root.mkdir(parents=True, exist_ok=True)
    key = root / ".identity.key"
    if not key.exists():
        # Publish a complete local key atomically even when two workers start together.
        with NamedTemporaryFile(dir=root, delete=False) as tmp:
            tmp.write(Fernet.generate_key())
        try:
            os.link(tmp.name, key)
        except FileExistsError:
            pass
        finally:
            Path(tmp.name).unlink()
    return Fernet(key.read_bytes())
