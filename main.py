from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager

from routers import stream, live, chat

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        from services.supabase_client import get_supabase
        sb = get_supabase()
        sb.table("streams").select("id").limit(1).execute()
        print("✅  Supabase connected successfully")
    except Exception as e:
        # Don't crash — just warn. Server will still start.
        print(f"\n⚠️  Supabase warning: {e}")
        print("    → Make sure you ran supabase_setup.sql in Supabase SQL Editor")
        print("    → Server starting anyway...\n")
    yield


app = FastAPI(
    title="StreamX",
    description="Live + VOD streaming backend powered by FastAPI & Supabase",
    version="1.0.0",
    lifespan=lifespan,
)

# ─── CORS ────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],          # lock this down in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── Routers ─────────────────────────────────────────────────────────────────
app.include_router(stream.router, prefix="/stream", tags=["Video-on-Demand"])
app.include_router(live.router,   prefix="/live",   tags=["Live Stream"])
app.include_router(chat.router,   prefix="/chat",   tags=["Chat"])


# ─── Health check ─────────────────────────────────────────────────────────────
@app.get("/", tags=["Health"])
async def root():
    return {"status": "ok", "service": "StreamX"}


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "healthy"}


# ─── Global error handler ─────────────────────────────────────────────────────
@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    return JSONResponse(
        status_code=500,
        content={"detail": f"Internal error: {str(exc)}"},
    )
