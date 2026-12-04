import base64, json, os
from dotenv import load_dotenv

load_dotenv()
url = os.getenv("SUPABASE_URL", "")
key = os.getenv("SUPABASE_SERVICE_KEY", "")

print("URL looks right:", url.startswith("https://") and url.endswith(".supabase.co"))
if key.startswith("sb_secret_"):
    print("Key type: new-style SECRET key (good)")
elif key.startswith("sb_publishable_"):
    print("Key type: PUBLISHABLE key (WRONG - use the secret one)")
elif key.count(".") == 2:
    p = key.split(".")[1]
    role = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4))).get("role")
    print("Key role:", role, "(good)" if role == "service_role" else "(WRONG - need service_role)")
else:
    print("Key format not recognised - recopy it from Supabase")