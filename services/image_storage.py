import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

import cloudinary
from cloudinary import uploader
from flask import current_app
from werkzeug.utils import secure_filename


ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
CLOUDINARY_FOLDERS = {
    "profiles": "student-hub/profiles",
    "lost_found": "student-hub/lost-found",
    "used_items": "student-hub/used-items",
}


class InvalidImageError(ValueError):
    pass


class ImageUploadError(RuntimeError):
    pass


@dataclass(frozen=True)
class ImageUploadResult:
    secure_url: str
    public_id: str | None


def _cloudinary_credentials():
    cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME")
    api_key = os.getenv("CLOUDINARY_API_KEY")
    api_secret = os.getenv("CLOUDINARY_API_SECRET")
    if not all((cloud_name, api_key, api_secret)):
        return None
    return cloud_name, api_key, api_secret


def _validate_file(file_storage):
    if not file_storage or not file_storage.filename:
        return None

    filename = secure_filename(file_storage.filename)
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension not in ALLOWED_IMAGE_EXTENSIONS:
        raise InvalidImageError
    return extension


def upload_image(file_storage, folder: str) -> ImageUploadResult:
    extension = _validate_file(file_storage)
    if extension is None:
        return None

    credentials = _cloudinary_credentials()
    cloudinary_folder = CLOUDINARY_FOLDERS.get(folder)
    if credentials is None or cloudinary_folder is None:
        raise ImageUploadError("Cloudinary is not configured.")

    cloud_name, api_key, api_secret = credentials
    cloudinary.config(
        cloud_name=cloud_name,
        api_key=api_key,
        api_secret=api_secret,
        secure=True,
    )
    try:
        file_storage.stream.seek(0)
        result = uploader.upload(
            file_storage.stream,
            folder=cloudinary_folder,
            resource_type="image",
            quality="auto",
            fetch_format="auto",
            transformation=[{"width": 1600, "height": 1600, "crop": "limit"}],
        )
        secure_url = result.get("secure_url")
        public_id = result.get("public_id")
        if not isinstance(secure_url, str) or not secure_url:
            raise ImageUploadError("Cloudinary returned no secure URL.")
        return ImageUploadResult(secure_url=secure_url, public_id=public_id)
    except Exception as exc:
        raise ImageUploadError("Unable to upload image to Cloudinary.") from exc


def save_image(
    file_storage,
    folder: str,
    *,
    local_folder: Path | None = None,
    local_prefix: str = "",
) -> str | None:
    extension = _validate_file(file_storage)
    if extension is None:
        return None

    if _cloudinary_credentials() is not None:
        return upload_image(file_storage, folder).secure_url

    is_serverless = bool(os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))
    if is_serverless:
        raise ImageUploadError("Image storage is not configured for production.")

    try:
        unique_name = f"{local_prefix}{uuid.uuid4().hex}.{extension}"
        if local_folder is not None:
            upload_dir = Path(local_folder)
            relative_url = unique_name
        else:
            upload_dir = Path(current_app.static_folder) / "uploads" / folder
            relative_url = f"uploads/{folder}/{unique_name}"

        upload_dir.mkdir(parents=True, exist_ok=True)
        file_storage.stream.seek(0)
        file_storage.save(str(upload_dir / unique_name))
        return relative_url
    except OSError as exc:
        raise ImageUploadError("The server filesystem could not store the image.") from exc


def _cloudinary_public_id(image_url: str) -> str | None:
    match = re.match(
        r"https://res\.cloudinary\.com/[^/]+/image/upload/(?:v\d+/)?(.+)$",
        image_url,
    )
    if match is None:
        return None
    public_id = match.group(1)
    return re.sub(r"\.[^.]+$", "", public_id)


def delete_image(image_url: str | None, *, local_folder: Path | None = None) -> bool:
    if not isinstance(image_url, str) or not image_url:
        return True

    public_id = _cloudinary_public_id(image_url)
    if public_id is not None:
        credentials = _cloudinary_credentials()
        if credentials is None:
            return True
        cloud_name, api_key, api_secret = credentials
        cloudinary.config(
            cloud_name=cloud_name,
            api_key=api_key,
            api_secret=api_secret,
            secure=True,
        )
        try:
            uploader.destroy(public_id, invalidate=True)
            return True
        except Exception:
            current_app.logger.exception(
                "Unable to delete a Cloudinary image.",
            )
            return False

    if local_folder is not None:
        path = Path(local_folder) / image_url
    elif image_url.startswith("uploads/"):
        path = Path(current_app.static_folder) / image_url
    else:
        return True

    try:
        path.unlink(missing_ok=True)
        return True
    except OSError:
        current_app.logger.exception("Unable to delete a local image.")
        return False
