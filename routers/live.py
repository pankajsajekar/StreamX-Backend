"""
Live HLS Streaming — Ingest + Manifest

How it works:
  PUSH side (OBS / FFmpeg):
    FFmpeg segments the live feed into 6-second .ts files
    and POSTs each segment to: POST /live/ingest/{stream_id}/segment
    We store each segment in Supabase Storage and log it in the DB.

  PULL side (browser with hls.js):
    Client polls: GET /live/{stream_id}/playlist.m3u8  every 2 seconds
    We query DB for the last 5 segments → build an HLS playlist
    with signed Supabase Storage URLs → client fetches .ts files directly.

  FFmpeg push command (raw HTTP POST per segment — matches the raw-body ingest):
    ffmpeg -re -i your_video.mp4 \
      -c:v libx264 -preset veryfast -b:v 2000k \
      -c:a aac -b:a 128k \
      -f segment \
      -segment_time 6 \
      -segment_format mpegts \
      -method POST \
      "http://localhost:8000/live/ingest/STREAM_ID/segment?filename=seg_%03d.ts"

  Manual test with curl (one segment):
    curl -X POST --data-binary @seg_000.ts \
      "http://localhost:8000/live/ingest/STREAM_ID/segment?filename=seg_000.ts"

  Supabase table required:
    CREATE TABLE live_segments (
      id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      stream_id   text NOT NULL,
      segment_path text NOT NULL,
      segment_name text NOT NULL,
      created_at  timestamptz DEFAULT now()
    );

    CREATE TABLE streams (
      id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      title       text NOT NULL,
      description text,
      status      text DEFAULT 'offline',
      viewer_count int DEFAULT 0,
      created_at  timestamptz DEFAULT now()
    );
"""

from fastapi import APIRouter, Request, HTTPException, Query
from fastapi.responses import PlainTextResponse
from services.supabase_client import get_supabase
from services.storage import get_signed_url, upload_file
from models.schemas import StreamCreate
from config import settings
import time
import uuid

router = APIRouter()

# How many segments to include in the live window (6s each = 30s buffer)
LIVE_WINDOW = 5


# ─── Stream management ──────────────────────────────────────────────────────

@router.post("/streams")
async def create_stream(body: StreamCreate):
    """
    Register a new stream in Supabase DB.
    Returns stream_id — pass this to your FFmpeg ingest command.
    """
    sb = get_supabase()
    stream_id = str(uuid.uuid4())

    result = sb.table("streams").insert({
        "id": stream_id,
        "title": body.title,
        "description": body.description,
        "status": "offline",
        "viewer_count": 0,
    }).execute()

    return {
        "stream_id": stream_id,
        "title": body.title,
        "ingest_url": f"http://localhost:8000/live/ingest/{stream_id}/segment",
        "playback_url": f"http://localhost:8000/live/{stream_id}/playlist.m3u8",
        "message": "Use ingest_url in your FFmpeg -output_ts_offset flag or custom HTTP output",
    }


@router.get("/streams")
async def list_streams(status: str = None):
    """List all streams. Filter by status=live or status=offline."""
    sb = get_supabase()
    query = sb.table("streams").select("*").order("created_at", desc=True)
    if status:
        query = query.eq("status", status)
    result = query.execute()
    return result.data


@router.get("/streams/{stream_id}")
async def get_stream(stream_id: str):
    """Get a single stream's metadata."""
    sb = get_supabase()
    result = sb.table("streams").select("*").eq("id", stream_id).maybe_single().execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Stream not found")
    return result.data


@router.patch("/streams/{stream_id}/status")
async def update_stream_status(stream_id: str, status: str = Query(..., pattern="^(live|offline)$")):
    """Set stream status to 'live' or 'offline'."""
    sb = get_supabase()
    sb.table("streams").update({"status": status}).eq("id", stream_id).execute()
    return {"stream_id": stream_id, "status": status}


# ─── Segment ingest (FFmpeg pushes here) ─────────────────────────────────────

@router.post("/ingest/{stream_id}/segment")
async def ingest_segment(
    stream_id: str,
    request: Request,
    filename: str = Query(None),
):
    """
    Receive a .ts segment from FFmpeg and store it in Supabase Storage.

    Body is the raw segment bytes (FFmpeg's segment muxer + -method POST sends
    each .ts as a plain HTTP POST body — not multipart). For curl tests use
    --data-binary @seg.ts.
    """
    seg_name = filename or f"{int(time.time() * 1000)}.ts"
    if not seg_name.endswith(".ts"):
        raise HTTPException(status_code=400, detail="Segment filename must end in .ts")
    storage_path = f"live/{stream_id}/{seg_name}"

    data = await request.body()
    if not data:
        raise HTTPException(status_code=400, detail="Empty segment")

    # Upload to Supabase Storage
    await upload_file(storage_path, data, content_type="video/MP2T")

    # Log in DB
    sb = get_supabase()
    sb.table("live_segments").insert({
        "stream_id": stream_id,
        "segment_path": storage_path,
        "segment_name": seg_name,
    }).execute()

    # Auto-set stream to live on first segment
    sb.table("streams").update({"status": "live"}).eq("id", stream_id).execute()

    return {"ok": True, "segment": seg_name, "path": storage_path}


# ─── HLS Manifest (client polls this) ────────────────────────────────────────

@router.get("/{stream_id}/playlist.m3u8")
async def get_live_manifest(stream_id: str):
    """
    Build and return an HLS playlist for the live stream.

    hls.js polls this URL every ~2 seconds.
    We fetch the last LIVE_WINDOW segments from DB,
    generate signed Supabase Storage URLs, and return a valid .m3u8.
    """
    sb = get_supabase()

    # Get total segment count for this stream (for media sequence).
    # Only .ts rows count — leftover MP4 rows from manual inserts must not
    # poison the playlist (an MP4 cannot be played as an HLS v3 segment).
    all_segments_result = sb.table("live_segments") \
        .select("id", count="exact") \
        .eq("stream_id", stream_id) \
        .like("segment_name", "%.ts") \
        .execute()
    total_segments = all_segments_result.count or 0

    # Fetch last N .ts segments (oldest first for correct playback order)
    result = sb.table("live_segments") \
        .select("segment_path, segment_name, created_at") \
        .eq("stream_id", stream_id) \
        .like("segment_name", "%.ts") \
        .order("created_at", desc=True) \
        .limit(LIVE_WINDOW) \
        .execute()

    segments = list(reversed(result.data))

    if not segments:
        raise HTTPException(status_code=404, detail="Stream not started or no segments available")

    # Calculate media sequence (starts from oldest available segment)
    media_sequence = max(0, total_segments - len(segments))

    # Build HLS manifest
    lines = [
        "#EXTM3U",
        "#EXT-X-VERSION:3",
        "#EXT-X-TARGETDURATION:6",
        "#EXT-X-ALLOW-CACHE:NO",
        f"#EXT-X-MEDIA-SEQUENCE:{media_sequence}",
    ]

    for seg in segments:
        # Each segment gets a short-lived signed URL (longer expiry to avoid timeouts)
        signed_url = await get_signed_url(seg["segment_path"], expires_in=600)
        lines.append("#EXTINF:6.0,")
        lines.append(signed_url)

    # DO NOT add #EXT-X-ENDLIST for live streams - tells player stream is finished!
    # Only add it when stream is actually offline/ended

    return PlainTextResponse(
        "\n".join(lines),
        headers={
            "Content-Type": "application/vnd.apple.mpegurl; charset=utf-8",
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type, Range",
        },
    )


# ─── Playback discovery (frontend calls this first) ──────────────────────────

@router.get("/{stream_id}/playback")
async def get_playback_info(stream_id: str):
    """
    Tell the frontend HOW to play this stream.

    Returns one of:
      { "type": "hls", "url": "/live/<id>/playlist.m3u8", "isLive": true }
        — when the stream has real .ts segments (FFmpeg is pushing or has pushed)

      { "type": "mp4", "url": "<signed Supabase URL>", "isLive": false }
        — when the source is a single MP4 file (VOD case, no segmentation done)

    The frontend should branch on `type` / `isLive`:
      hls  → feed `url` to hls.js
      mp4  → set `<video>.src = url` directly (native Range request playback)
    """
    sb = get_supabase()

    # 1. Real HLS? Check for any .ts segment row.
    ts_check = sb.table("live_segments") \
        .select("id", count="exact") \
        .eq("stream_id", stream_id) \
        .like("segment_name", "%.ts") \
        .limit(1) \
        .execute()

    if (ts_check.count or 0) > 0:
        return {
            "type": "hls",
            "url": f"/live/{stream_id}/playlist.m3u8",
            "isLive": True,
        }

    # 2. Fall back: is there a single MP4 registered for this stream?
    mp4_row = sb.table("live_segments") \
        .select("segment_path") \
        .eq("stream_id", stream_id) \
        .like("segment_name", "%.mp4") \
        .order("created_at", desc=True) \
        .limit(1) \
        .execute()

    if mp4_row.data:
        signed_url = await get_signed_url(mp4_row.data[0]["segment_path"], expires_in=3600)
        return {
            "type": "mp4",
            "url": signed_url,
            "isLive": False,
        }

    raise HTTPException(
        status_code=404,
        detail="No playback source for this stream — no .ts segments or MP4 found.",
    )


