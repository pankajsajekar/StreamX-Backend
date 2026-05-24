"""
Video-on-demand streaming with Range request support.

How it works:
  1. Client (browser <video> tag or hls.js) sends:
        GET /stream/video/my-video.mp4
        Range: bytes=0-1048576
  2. FastAPI reads the Range header
  3. We get a signed URL from Supabase Storage
  4. We proxy the byte range back as a 206 Partial Content stream
  5. Client can seek anywhere — each seek = new Range request
"""

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import StreamingResponse
from services.storage import get_signed_url, get_file_size
from services.supabase_client import get_supabase
from config import settings
import httpx

router = APIRouter()

CHUNK_SIZE = 1024 * 1024  # 1 MB per chunk
VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".webm", ".m4v")


def parse_range_header(range_header: str, file_size: int) -> tuple[int, int]:
    """Parse 'bytes=start-end' header. Returns (start, end)."""
    try:
        raw = range_header.replace("bytes=", "")
        parts = raw.split("-")
        start = int(parts[0]) if parts[0] else 0
        end = int(parts[1]) if len(parts) > 1 and parts[1] else file_size - 1
        return start, end
    except (ValueError, IndexError):
        raise HTTPException(status_code=400, detail="Invalid Range header")


async def stream_bytes(signed_url: str, start: int, end: int):
    """Async generator — proxies byte range from Supabase Storage."""
    async with httpx.AsyncClient(timeout=30) as client:
        async with client.stream(
            "GET",
            signed_url,
            headers={"Range": f"bytes={start}-{end}"},
        ) as response:
            async for chunk in response.aiter_bytes(CHUNK_SIZE):
                yield chunk



@router.get("/videos")
async def list_videos(folder: str = Query("", description="Bucket folder prefix, e.g. 'videos' or '' for root")):
    """
    List video files in the Supabase Storage bucket.

    Returns name + full path (usable with /stream/video/{path}) + size.
    Filters to common video extensions only.
    """
    sb = get_supabase()
    try:
        items = sb.storage.from_(settings.SUPABASE_BUCKET).list(
            folder,
            {"limit": 1000, "sortBy": {"column": "created_at", "order": "desc"}},
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to list bucket: {e}")

    videos = []
    for item in items:
        name = item.get("name", "")
        # Skip folders (Supabase returns folders with id=None) and non-video files
        if not item.get("id") or not name.lower().endswith(VIDEO_EXTS):
            continue
        full_path = f"{folder}/{name}" if folder else name
        metadata = item.get("metadata") or {}
        videos.append({
            "name": name,
            "path": full_path,
            "size": metadata.get("size"),
            "content_type": metadata.get("mimetype"),
            "created_at": item.get("created_at"),
            "stream_url": f"/stream/{full_path}",
        })

    return {"count": len(videos), "folder": folder or "/", "videos": videos}


@router.get("/video/{video_path:path}")
async def stream_video(
    video_path: str,
    range: str = Header(None),
):
    """
    Stream a video stored in Supabase Storage.

    Usage:
        GET /stream/video/videos/sample.mp4
        Header: Range: bytes=0-2097152

    Store videos at path: streams bucket → videos/your-file.mp4
    """
    from config import settings

    # Your bucket is public — use direct public URL, no signing needed
    public_url = f"{settings.SUPABASE_URL}/storage/v1/object/public/{settings.SUPABASE_BUCKET}/{video_path}"

    file_size = await get_file_size(public_url)

    if file_size == 0:
        raise HTTPException(status_code=500, detail="Could not determine file size")

    start, end = 0, file_size - 1

    if range:
        start, end = parse_range_header(range, file_size)

    if start >= file_size or end >= file_size:
        raise HTTPException(
            status_code=416,
            detail="Range Not Satisfiable",
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    content_length = end - start + 1

    return StreamingResponse(
        stream_bytes(public_url, start, end),
        status_code=206,
        headers={
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(content_length),
            "Content-Type": "video/mp4",
            "Cache-Control": "public, max-age=3600",
        },
    )