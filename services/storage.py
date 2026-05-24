from services.supabase_client import get_supabase
from config import settings
from fastapi import HTTPException
import httpx


async def get_signed_url(path: str, expires_in: int = 3600) -> str:
    """Generate a signed URL for a Supabase Storage object."""
    try:
        sb = get_supabase()
        res = sb.storage.from_(settings.SUPABASE_BUCKET).create_signed_url(
            path=path,
            expires_in=expires_in,
        )
        return res["signedURL"]
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"File not found in storage: {e}")


async def get_file_size(signed_url: str) -> int:
    """HEAD request to get file size from signed URL."""
    async with httpx.AsyncClient() as client:
        resp = await client.head(signed_url)
        return int(resp.headers.get("content-length", 0))


async def upload_file(path: str, data: bytes, content_type: str = "application/octet-stream"):
    """Upload bytes to Supabase Storage."""
    try:
        sb = get_supabase()
        sb.storage.from_(settings.SUPABASE_BUCKET).upload(
            path=path,
            file=data,
            file_options={"content-type": content_type},
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Upload failed: {e}")


def list_files(prefix: str) -> list[dict]:
    """List files in a storage path prefix."""
    try:
        sb = get_supabase()
        folder, *_ = prefix.rsplit("/", 1) if "/" in prefix else (prefix, "")
        return sb.storage.from_(settings.SUPABASE_BUCKET).list(folder)
    except Exception:
        return []
