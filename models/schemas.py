from pydantic import BaseModel
from typing import Optional
from datetime import datetime


class StreamCreate(BaseModel):
    title: str
    description: Optional[str] = None


class StreamResponse(BaseModel):
    id: str
    title: str
    description: Optional[str]
    status: str          # "live" | "offline"
    viewer_count: int
    created_at: datetime


class ChatMessage(BaseModel):
    stream_id: str
    username: str
    message: str


class SegmentRecord(BaseModel):
    stream_id: str
    segment_path: str
    segment_name: str
