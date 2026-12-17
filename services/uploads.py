import os
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from flask import current_app
from werkzeug.utils import secure_filename


ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}


class InvalidImageError(ValueError):
    pass


class ImageUploadError(RuntimeError):
    pass


def save_image(file_storage, folder: str) -> str | None:
    if not file_storage or not file_storage.filename:
        return None

    filename = secure_filename(file_storage.filename)
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise InvalidImageError

    unique_name = f"{uuid.uuid4().hex}.{ext}"
    object_name = f"{folder}/{unique_name}"

    supabase_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY")
    bucket = os.getenv("SUPABASE_STORAGE_BUCKET", "student-hub")

    if supabase_url and supabase_key:
        try:
            file_storage.stream.seek(0)
            data = file_storage.read()
            upload_url = f"{supabase_url}/storage/v1/object/{quote(bucket, safe='')}/{quote(object_name, safe='/')}"
            request = Request(
                upload_url,
                data=data,
                method="POST",
                headers={
                    "Authorization": f"Bearer {supabase_key}",
                    "apikey": supabase_key,
                    "Content-Type": file_storage.mimetype or "application/octet-stream",
                    "x-upsert": "true",
                },
            )
            with urlopen(request, timeout=30) as response:
                if response.status >= 400:
                    raise ImageUploadError("Supabase Storage rejected the image.")
            return f"{supabase_url}/storage/v1/object/public/{quote(bucket, safe='')}/{quote(object_name, safe='/')}"
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            raise ImageUploadError("Unable to upload image to Supabase Storage.") from exc

    is_serverless = bool(os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))
    if is_serverless:
        raise ImageUploadError("Image storage is not configured for production.")

    try:
        upload_dir = Path(current_app.static_folder) / "uploads" / folder
        upload_dir.mkdir(parents=True, exist_ok=True)
        file_storage.stream.seek(0)
        file_storage.save(str(upload_dir / unique_name))
        return f"uploads/{folder}/{unique_name}"
    except OSError as exc:
        raise ImageUploadError("The server filesystem could not store the image.") from exc
