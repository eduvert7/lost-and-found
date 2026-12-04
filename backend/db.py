"""Storage layer. Two interchangeable repositories:
  * SupabaseRepo - production (PostgreSQL via Supabase, tables from schema.sql)
  * MemoryRepo   - local development and automated tests (no setup needed)
Items are handled as flat dicts with category/location as *names*; SupabaseRepo
translates to/from the category_id / location_id foreign keys of the report."""
import copy
import re
import uuid
from datetime import datetime, timezone


def _now():
    return datetime.now(timezone.utc).isoformat()


def _match_filters(it, f):
    if f.get("type") and it["report_type"] != f["type"]:
        return False
    if f.get("status") and it["status"] != f["status"]:
        return False
    if f.get("category") and it["category"].lower() != f["category"].lower():
        return False
    if f.get("location") and it["location"].lower() != f["location"].lower():
        return False
    if f.get("date_from") and it["event_date"][:10] < f["date_from"]:
        return False
    if f.get("date_to") and it["event_date"][:10] > f["date_to"]:
        return False
    q = (f.get("q") or "").lower()
    if q and q not in f"{it['name']} {it['description']} {it.get('colour') or ''} {it.get('brand') or ''}".lower():
        return False
    return True


# --------------------------------------------------------------------------
class MemoryRepo:
    name = "memory"

    def __init__(self):
        self.items, self.matches, self.claims, self.users, self.files = {}, {}, {}, {}, {}

    def list_items(self, f):
        rows = [copy.deepcopy(i) for i in self.items.values() if _match_filters(i, f)]
        rows.sort(key=lambda r: (r["event_date"], r["created_at"]), reverse=True)
        return rows

    def get_item(self, item_id):
        return copy.deepcopy(self.items.get(item_id))

    def create_item(self, data):
        item = {**data, "id": str(uuid.uuid4()), "created_at": _now()}
        self.items[item["id"]] = item
        return copy.deepcopy(item)

    def update_item(self, item_id, **fields):
        self.items[item_id].update(fields)

    def upsert_match(self, lost_id, found_id, score):
        for m in self.matches.values():
            if m["lost_item_id"] == lost_id and m["found_item_id"] == found_id:
                m["match_score"] = score
                return copy.deepcopy(m)
        m = {"id": str(uuid.uuid4()), "lost_item_id": lost_id,
             "found_item_id": found_id, "match_score": score, "created_at": _now()}
        self.matches[m["id"]] = m
        return copy.deepcopy(m)

    def get_match(self, match_id):
        return copy.deepcopy(self.matches.get(match_id))

    def matches_for_item(self, item_id):
        rows = [copy.deepcopy(m) for m in self.matches.values()
                if item_id in (m["lost_item_id"], m["found_item_id"])]
        return sorted(rows, key=lambda m: -m["match_score"])

    def top_matches(self, limit=5):
        rows = [copy.deepcopy(m) for m in self.matches.values()]
        return sorted(rows, key=lambda m: -m["match_score"])[:limit]

    def create_claim(self, data):
        c = {**data, "id": str(uuid.uuid4()), "created_at": _now(), "finder_message": None}
        self.claims[c["id"]] = c
        return copy.deepcopy(c)

    def get_claim(self, claim_id):
        return copy.deepcopy(self.claims.get(claim_id))

    def update_claim(self, claim_id, **fields):
        self.claims[claim_id].update(fields)
        return copy.deepcopy(self.claims[claim_id])

    def claims_for_match(self, match_id):
        return [copy.deepcopy(c) for c in self.claims.values() if c["match_id"] == match_id]

    def claims_by_user(self, user_id):
        return [copy.deepcopy(c) for c in self.claims.values() if c["claimant_id"] == user_id]

    def claims_all(self):
        return [copy.deepcopy(c) for c in self.claims.values()]

    def count_items(self, **f):
        return len(self.list_items(f))

    # ---- auth stand-in (tests / local dev only) ----
    def mem_signup(self, email, password, full_name, roll_number):
        if email in self.users:
            raise ValueError("Email already registered")
        uid = str(uuid.uuid4())
        self.users[email] = {"id": uid, "password": password, "full_name": full_name,
                             "roll_number": roll_number, "email": email}
        return uid

    def mem_login(self, email, password):
        u = self.users.get(email)
        if not u or u["password"] != password:
            raise ValueError("Invalid credentials")
        return {"access_token": f"mem-{u['id']}", "user_id": u["id"]}

    def ensure_profile(self, user_id, email, full_name, roll_number=None):
        pass                                            # memory mode keeps profiles with the user

    def user_from_token(self, token):
        if token and token.startswith("mem-"):
            uid = token[4:]
            if any(u["id"] == uid for u in self.users.values()):
                return uid
        return None

    def upload(self, kind, filename, data, content_type):
        fid = str(uuid.uuid4())                      # dev only: keep bytes in RAM, served by /api/uploads/<id>
        self.files[fid] = (data, content_type)
        return f"memory-file:{fid}"


# --------------------------------------------------------------------------
class SupabaseRepo:
    name = "supabase"
    _SEL = "*, categories(name), locations(name)"

    def __init__(self, url, service_key):
        from supabase import create_client      # pip install supabase
        self._url, self._key = url, service_key
        self._profiled = set()                       # users whose profile row we have verified
        self.c = create_client(url, service_key)
        self.cats = {r["name"]: r["category_id"] for r in self.c.table("categories").select("*").execute().data}
        self.locs = {r["name"]: r["location_id"] for r in self.c.table("locations").select("*").execute().data}

    def new_auth_client(self):
        """Fresh client for sign-up / sign-in. Signing a user in on self.c would replace its
        service-role key with that user's token and break every later database call."""
        from supabase import create_client
        return create_client(self._url, self._key)

    # -- helpers
    @staticmethod
    def _flat(r):
        r = dict(r)
        r["id"] = r.pop("item_id")
        r["category"] = (r.pop("categories", None) or {}).get("name", "Other")
        r["location"] = (r.pop("locations", None) or {}).get("name", "Other")
        r.pop("category_id", None)
        r.pop("location_id", None)
        return r

    @staticmethod
    def _m(r):
        r = dict(r)
        r["id"] = r.pop("match_id")
        return r

    @staticmethod
    def _c(r):
        r = dict(r)
        r["id"] = r.pop("claim_id")
        return r

    # -- items
    def list_items(self, f):
        q = self.c.table("items").select(self._SEL)
        if f.get("type"):
            q = q.eq("report_type", f["type"])
        if f.get("status"):
            q = q.eq("status", f["status"])
        if f.get("category") and f["category"] in self.cats:
            q = q.eq("category_id", self.cats[f["category"]])
        if f.get("location") and f["location"] in self.locs:
            q = q.eq("location_id", self.locs[f["location"]])
        if f.get("date_from"):
            q = q.gte("event_date", f["date_from"])
        if f.get("date_to"):
            q = q.lte("event_date", f["date_to"] + "T23:59:59Z")
        if f.get("q"):
            s = re.sub(r"[^\w\s-]", "", f["q"])          # keep PostgREST filter syntax safe
            q = q.or_(f"name.ilike.%{s}%,description.ilike.%{s}%,colour.ilike.%{s}%,brand.ilike.%{s}%")
        rows = q.order("event_date", desc=True).order("created_at", desc=True).execute().data
        return [self._flat(r) for r in rows]

    def get_item(self, item_id):
        r = self.c.table("items").select(self._SEL).eq("item_id", item_id).limit(1).execute().data
        return self._flat(r[0]) if r else None

    def create_item(self, data):
        row = {k: v for k, v in data.items() if k not in ("category", "location")}
        row["category_id"] = self.cats.get(data["category"], self.cats["Other"])
        row["location_id"] = self.locs.get(data["location"], self.locs["Other"])
        created = self.c.table("items").insert(row).execute().data[0]
        return self.get_item(created["item_id"])

    def update_item(self, item_id, **fields):
        self.c.table("items").update(fields).eq("item_id", item_id).execute()

    # -- matches
    def upsert_match(self, lost_id, found_id, score):
        r = self.c.table("matches").upsert(
            {"lost_item_id": lost_id, "found_item_id": found_id, "match_score": score},
            on_conflict="lost_item_id,found_item_id").execute().data[0]
        return self._m(r)

    def get_match(self, match_id):
        r = self.c.table("matches").select("*").eq("match_id", match_id).limit(1).execute().data
        return self._m(r[0]) if r else None

    def matches_for_item(self, item_id):
        r = (self.c.table("matches").select("*")
             .or_(f"lost_item_id.eq.{item_id},found_item_id.eq.{item_id}")
             .order("match_score", desc=True).execute().data)
        return [self._m(x) for x in r]

    def top_matches(self, limit=5):
        r = self.c.table("matches").select("*").order("match_score", desc=True).limit(limit).execute().data
        return [self._m(x) for x in r]

    # -- claims
    def create_claim(self, data):
        return self._c(self.c.table("claims").insert(data).execute().data[0])

    def get_claim(self, claim_id):
        r = self.c.table("claims").select("*").eq("claim_id", claim_id).limit(1).execute().data
        return self._c(r[0]) if r else None

    def update_claim(self, claim_id, **fields):
        return self._c(self.c.table("claims").update(fields).eq("claim_id", claim_id).execute().data[0])

    def claims_for_match(self, match_id):
        return [self._c(x) for x in self.c.table("claims").select("*").eq("match_id", match_id).execute().data]

    def claims_by_user(self, user_id):
        return [self._c(x) for x in self.c.table("claims").select("*").eq("claimant_id", user_id).execute().data]

    def claims_all(self):
        return [self._c(x) for x in self.c.table("claims").select("*").execute().data]

    def count_items(self, **f):
        q = self.c.table("items").select("item_id", count="exact")
        if f.get("type"):
            q = q.eq("report_type", f["type"])
        if f.get("status"):
            q = q.eq("status", f["status"])
        return q.execute().count or 0

    # -- auth / storage
    def ensure_profile(self, user_id, email, full_name, roll_number=None):
        """Create the profiles row if it is missing (e.g. an earlier signup failed half-way).
        ignore_duplicates keeps an existing row untouched."""
        self.c.table("profiles").upsert(
            {"user_id": user_id, "full_name": full_name, "email": email, "roll_number": roll_number},
            on_conflict="user_id", ignore_duplicates=True).execute()

    def user_from_token(self, token):
        try:
            u = self.c.auth.get_user(token)
            if not (u and u.user):
                return None
            uid = u.user.id
        except Exception:
            return None
        if uid not in self._profiled:                # self-heal: make sure the profiles row exists
            try:
                meta = u.user.user_metadata or {}
                email = u.user.email or ""
                self.ensure_profile(uid, email, meta.get("full_name") or email.split("@")[0],
                                    meta.get("roll_number"))
                self._profiled.add(uid)
            except Exception as e:
                print("WARNING: could not create profile row:", e)
        return uid

    def upload(self, kind, filename, data, content_type):
        bucket = "proofs" if kind == "proof" else "item-images"
        path = f"{uuid.uuid4()}-{re.sub(r'[^A-Za-z0-9._-]', '_', filename)}"
        self.c.storage.from_(bucket).upload(path, data, {"content-type": content_type})
        if bucket == "item-images":
            return self.c.storage.from_(bucket).get_public_url(path)
        return f"{bucket}/{path}"      # private bucket: store the path, sign it on demand

    def signed_url(self, path, seconds=3600):
        bucket, _, p = path.partition("/")
        return self.c.storage.from_(bucket).create_signed_url(p, seconds)["signedURL"]