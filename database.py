from supabase import create_client
import os
from dotenv import load_dotenv

load_dotenv()

supabase = create_client(
    os.getenv("SUPABASE_URL"),
    os.getenv("SUPABASE_KEY")
)

def save_user(email: str, name: str):
    response = supabase.table("users").upsert({
        "email": email,
        "name": name
    }, on_conflict="email").execute()
    return response.data

# One row per feedback category.
def save_session(user_id: str, topic: str, stack: str, score: int):
    response = supabase.table("interview_sessions").insert({
        "user_id": user_id,
        "topic": topic,
        "stack": stack,
        "score": score
    }).execute()
    return response.data