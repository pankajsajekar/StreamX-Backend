# StreamX — FastAPI + Supabase Streaming Backend

## Quick Start (3 steps)

### Step 1 — Setup Supabase
1. Go to https://supabase.com and open your project
2. Go to **SQL Editor** → paste contents of `supabase_setup.sql` → Run
3. Go to **Storage** → New Bucket → name it `streams` → Public: OFF
4. Go to **Settings → API** → copy your Project URL and anon key

### Step 2 — Configure
```bash
cp .env.example .env
# Edit .env and fill in your SUPABASE_URL and SUPABASE_KEY
```

### Step 3 — Install & Run
```bash
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Open: http://localhost:8000/docs  ← Interactive API docs (Swagger UI)

---

## API Endpoints

### Video on Demand
| Method | URL | What it does |
|--------|-----|--------------|
| GET | `/stream/video/{filename}` | Stream a video with range request support |

Upload your video to Supabase Storage → `streams` bucket → `videos/` folder first.
Then hit: `GET /stream/video/your-file.mp4`

### Live Streaming
| Method | URL | What it does |
|--------|-----|--------------|
| POST | `/live/streams` | Create a new stream, get stream_id |
| GET | `/live/streams` | List all streams |
| GET | `/live/streams/{id}` | Get stream info |
| PATCH | `/live/streams/{id}/status?status=live` | Go live / go offline |
| POST | `/live/ingest/{stream_id}/segment` | FFmpeg pushes .ts segments here |
| GET | `/live/{stream_id}/playlist.m3u8` | HLS manifest (hls.js polls this) |

### Chat
| Method | URL | What it does |
|--------|-----|--------------|
| POST | `/chat/messages` | Send a message |
| GET | `/chat/{stream_id}/messages` | Get last 50 messages |

---

## How to stream live (FFmpeg)

```bash
# 1. Create a stream first
curl -X POST http://localhost:8000/live/streams \
  -H "Content-Type: application/json" \
  -d '{"title": "My Live Stream"}'
# → copy the stream_id from response

# 2. Push from FFmpeg (replace STREAM_ID)
ffmpeg -re -i your_video.mp4 \
  -c:v libx264 -preset veryfast -b:v 2000k \
  -c:a aac -b:a 128k \
  -f segment \
  -segment_time 6 \
  -segment_format mpegts \
  "http://localhost:8000/live/ingest/STREAM_ID/segment?filename=seg_%03d.ts"

# 3. Play in browser — paste this HTML:
```

```html
<!DOCTYPE html>
<html>
<body>
  <video id="v" controls width="800"></video>
  <script src="https://cdn.jsdelivr.net/npm/hls.js@latest"></script>
  <script>
    const hls = new Hls({ liveSyncDurationCount: 3 });
    hls.loadSource('http://localhost:8000/live/STREAM_ID/playlist.m3u8');
    hls.attachMedia(document.getElementById('v'));
    hls.on(Hls.Events.MANIFEST_PARSED, () => document.getElementById('v').play());
  </script>
</body>
</html>
```

---

## Project Structure
```
streamx/
├── main.py                  ← FastAPI app + routers
├── config.py                ← Settings from .env
├── requirements.txt
├── supabase_setup.sql       ← Run this in Supabase SQL Editor
├── .env.example             ← Copy to .env and fill in credentials
├── routers/
│   ├── stream.py            ← Video-on-demand (range requests)
│   ├── live.py              ← HLS ingest + manifest
│   └── chat.py              ← Chat read/write
├── services/
│   ├── supabase_client.py   ← Supabase singleton
│   └── storage.py           ← Signed URLs, upload helpers
└── models/
    └── schemas.py           ← Pydantic models
```
