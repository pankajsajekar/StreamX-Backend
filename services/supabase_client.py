from supabase import create_client, Client
from config import settings

_client: Client | None = None


def get_supabase() -> Client:
    global _client
    if _client is None:
        url = settings.SUPABASE_URL.strip().rstrip("/")
        key = settings.SUPABASE_KEY.strip()

        if not url.startswith("https://"):
            raise ValueError(f"SUPABASE_URL looks wrong: '{url}'")

        # if len(key) < 100:
        #     raise ValueError(
        #         f"SUPABASE_KEY too short ({len(key)} chars). "
        #         "Copy the full key from Supabase → Settings → API"
        #     )

        _client = create_client(url, key)
    return _client