"""
Chat — stored in Supabase DB.

For real-time delivery the frontend subscribes to the Supabase
Realtime channel directly (no WebSocket needed on FastAPI side).

Supabase table required:
  CREATE TABLE chat_messages (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    stream_id  text NOT NULL,
    username   text NOT NULL,
    message    text NOT NULL,
    created_at timestamptz DEFAULT now()
  );
  -- Enable Realtime on this table in Supabase dashboard → Database → Replication
"""

from fastapi import APIRouter, HTTPException
from services.supabase_client import get_supabase
from models.schemas import ChatMessage

router = APIRouter()


@router.post("/messages")
async def post_message(body: ChatMessage):
    """Send a chat message (stored in Supabase, broadcasted via Supabase Realtime)."""
    if not body.message.strip():
        raise HTTPException(status_code=400, detail="Empty message")

    sb = get_supabase()
    result = sb.table("chat_messages").insert({
        "stream_id": body.stream_id,
        "username": body.username,
        "message": body.message.strip()[:300],   # max 300 chars
    }).execute()

    return result.data[0]


@router.get("/{stream_id}/messages")
async def get_messages(stream_id: str, limit: int = 50):
    """Fetch the last N chat messages for a stream."""
    sb = get_supabase()
    result = sb.table("chat_messages") \
        .select("*") \
        .eq("stream_id", stream_id) \
        .order("created_at", desc=True) \
        .limit(limit) \
        .execute()

    return list(reversed(result.data))
