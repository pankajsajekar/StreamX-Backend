-- ============================================================
-- StreamX — Supabase SQL Setup
-- Run this in: Supabase Dashboard → SQL Editor → New Query
-- ============================================================

-- 1. Streams table
CREATE TABLE IF NOT EXISTS streams (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    title        text NOT NULL,
    description  text,
    status       text DEFAULT 'offline' CHECK (status IN ('live', 'offline')),
    viewer_count int DEFAULT 0,
    created_at   timestamptz DEFAULT now()
);

-- 2. Live segments table (tracks .ts files per stream)
CREATE TABLE IF NOT EXISTS live_segments (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    stream_id     text NOT NULL,
    segment_path  text NOT NULL,
    segment_name  text NOT NULL,
    created_at    timestamptz DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_segments_stream_created
    ON live_segments (stream_id, created_at DESC);

-- 3. Chat messages table
CREATE TABLE IF NOT EXISTS chat_messages (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    stream_id  text NOT NULL,
    username   text NOT NULL,
    message    text NOT NULL,
    created_at timestamptz DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_chat_stream_created
    ON chat_messages (stream_id, created_at DESC);

-- ============================================================
-- Enable Realtime (for live chat updates in the browser)
-- ============================================================
-- Go to: Supabase Dashboard → Database → Replication
-- Toggle ON for: chat_messages, streams
-- OR run:
ALTER TABLE chat_messages REPLICA IDENTITY FULL;
ALTER TABLE streams REPLICA IDENTITY FULL;

-- ============================================================
-- Supabase Storage — do this in the Dashboard UI:
-- ============================================================
-- 1. Go to Storage → New Bucket
-- 2. Name: streams
-- 3. Public: OFF (we use signed URLs)
-- 4. Done!
