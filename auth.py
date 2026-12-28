from supabase import create_client
import os
from dotenv import load_dotenv

load_dotenv()

supabase = create_client(
    os.getenv("SUPABASE_URL"),
    os.getenv("SUPABASE_KEY")
)

# Thin wrappers around Supabase Auth.
def sign_up(email: str, password: str, name: str):
    response = supabase.auth.sign_up({
        "email": email,
        "password": password,
        "options": {
            "data": {"name": name}
        }
    })
    return response

def sign_in(email: str, password: str):
    try:
        response = supabase.auth.sign_in_with_password({
            "email": email,
            "password": password
        })
        return response
    except Exception as e:
        print(f"SIGN IN ERROR: {e}")
        raise

# Note: jwt is currently unused; this signs out the shared client.
def sign_out(jwt: str):
    supabase.auth.sign_out()

def get_user(jwt: str):
    response = supabase.auth.get_user(jwt)
    return response.user