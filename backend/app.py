"""Smart Campus Lost & Found - Flask REST API (see report, Chapters 4-5)."""
import os
from datetime import date, datetime

from flask import Flask, Response, jsonify, request

import matching
from campus import CATEGORIES, LOCATIONS, infer_category, normalize_location

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

OPEN = ("lost", "unclaimed", "potential_match", "claim_pending")   # not yet reunited
PRIVATE_ITEM_FIELDS = ("identifying_details", "user_id")
MAX_UPLOAD = 5 * 1024 * 1024


# ---------------------------------------------------------------- helpers
def date_label(iso):
    d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    return d.strftime("%d %b").upper()


def public_item(it, viewer_id=None):
    out = {k: v for k, v in it.items() if k not in PRIVATE_ITEM_FIELDS}
    out["type"] = out.pop("report_type")
    out["date"] = str(it["event_date"])[:10]
    out["date_label"] = date_label(it["event_date"])
    if viewer_id and it.get("user_id") == viewer_id:      # owner sees their own private fields
        out["identifying_details"] = it.get("identifying_details")
        out["is_mine"] = True
    return out


def clean(value, limit):
    return (value or "").strip()[:limit]


def create_report(repo, data, user_id=None):
    """Validate + store a report, run matching, update statuses. Returns (item, matches)."""
    rtype = (data.get("type") or data.get("report_type") or "").lower()
    if rtype not in ("lost", "found"):
        raise ValueError("type must be 'lost' or 'found'")
    name = clean(data.get("name"), 100)
    location_raw = clean(data.get("location"), 120)
    description = clean(data.get("description"), 1000)
    if not (name and location_raw and description):
        raise ValueError("name, location and description are required")

    category = data.get("category")
    if category not in CATEGORIES:
        category = infer_category(name, description)

    image_url = clean(data.get("image_url"), 500)
    if not image_url.startswith(("http://", "https://")):
        image_url = ""

    event_date = data.get("date") or data.get("event_date") or date.today().isoformat()
    try:
        datetime.fromisoformat(str(event_date).replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("date must be ISO format, e.g. 2026-09-23")

    item = repo.create_item({
        "user_id": user_id,
        "report_type": rtype,
        "name": name,
        "category": category,
        "location": normalize_location(location_raw),
        "event_date": str(event_date),
        "description": description,
        "colour": clean(data.get("colour"), 40) or None,
        "brand": clean(data.get("brand"), 40) or None,
        "identifying_details": clean(data.get("identifying_details"), 500) or None,
        "found_circumstances": clean(data.get("found_circumstances"), 500) or None,
        "image_url": image_url or None,
        "status": "lost" if rtype == "lost" else "unclaimed",
    })
    return item, run_matching(repo, item)


def run_matching(repo, item):
    opposite = "found" if item["report_type"] == "lost" else "lost"
    found_matches = []
    for other in repo.list_items({"type": opposite}):
        if other["status"] not in OPEN:
            continue
        lost, found = (item, other) if item["report_type"] == "lost" else (other, item)
        score = matching.match_score(lost, found)
        if score < matching.THRESHOLD:
            continue
        m = repo.upsert_match(lost["id"], found["id"], score)
        for it in (lost, found):                       # Fig. 4.6: -> Potential Match
            if it["status"] in ("lost", "unclaimed"):
                repo.update_item(it["id"], status="potential_match")
        found_matches.append({"match_id": m["id"], "score": score,
                              "reasons": matching.reasons(lost, found),
                              "item": public_item(other)})
    return sorted(found_matches, key=lambda x: -x["score"])


def describe_match(repo, m):
    lost, found = repo.get_item(m["lost_item_id"]), repo.get_item(m["found_item_id"])
    return {"match_id": m["id"], "score": m["match_score"],
            "reasons": matching.reasons(lost, found),
            "lost": public_item(lost), "found": public_item(found)}


def seed_demo(repo):
    """The four cards that are hard-coded in the frontend's index.html."""
    for t, n, d, loc, dt in [
        ("lost", "Black leather wallet", "Small blue sticker on the inside. Possibly left near the library.", "Central Library", "2026-09-23"),
        ("found", "Casio calculator", "Black scientific calculator. Has initials written on the back.", "CSE Lab 2", "2026-09-23"),
        ("found", "Blue water bottle", "Steel bottle with a small mountain sticker.", "Block C", "2026-09-22"),
        ("lost", "White earbuds", "Charging case has a tiny scratch near the hinge.", "Cafeteria", "2026-09-21"),
    ]:
        create_report(repo, {"type": t, "name": n, "description": d, "location": loc, "date": dt})


# ---------------------------------------------------------------- app factory
def create_app(repo=None):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD + 1024

    if repo is None:
        url, key = os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_SERVICE_KEY")
        if url and key:
            from db import SupabaseRepo
            repo = SupabaseRepo(url, key)
        else:
            from db import MemoryRepo
            repo = MemoryRepo()
            if os.getenv("SEED_DEMO", "1") == "1":
                seed_demo(repo)
    app.repo = repo

    # ---- errors: always JSON, always logged to the terminal
    from werkzeug.exceptions import HTTPException

    @app.errorhandler(Exception)
    def on_error(e):
        if isinstance(e, HTTPException):
            return jsonify({"error": e.description}), e.code
        app.logger.exception("Unhandled error")
        show = os.getenv("SHOW_ERRORS", "1") == "1"        # set SHOW_ERRORS=0 in production
        return jsonify({"error": f"{type(e).__name__}: {e}" if show else "Server error"}), 500

    # ---- CORS (Flask-CORS if installed, otherwise a tiny equivalent)
    origins = [o.strip() for o in os.getenv(
        "CORS_ORIGINS", "https://lostandfound4u.netlify.app,http://localhost:5500,http://127.0.0.1:5500,http://localhost:8000"
    ).split(",") if o.strip()]
    try:
        from flask_cors import CORS
        CORS(app, origins=origins)
    except ImportError:
        @app.after_request
        def cors(resp):
            o = request.headers.get("Origin")
            if o in origins or "*" in origins:
                resp.headers["Access-Control-Allow-Origin"] = o
                resp.headers["Vary"] = "Origin"
                resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-Admin-Key"
                resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, OPTIONS"
            return resp

        @app.route("/api/<path:_>", methods=["OPTIONS"])
        def preflight(_):
            return "", 204

    def err(msg, code=400):
        return jsonify({"error": msg}), code

    def current_user():
        h = request.headers.get("Authorization", "")
        return repo.user_from_token(h[7:]) if h.startswith("Bearer ") else None

    def is_admin():
        k = os.getenv("ADMIN_KEY")
        return bool(k) and request.headers.get("X-Admin-Key") == k

    def body():
        return request.get_json(silent=True) or request.form.to_dict() or {}

    # ------------------------------------------------------------ meta
    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok", "storage": repo.name, "build": "profile-fix-3"})

    @app.get("/api/meta")
    def meta():
        return jsonify({"categories": CATEGORIES, "locations": LOCATIONS,
                        "match_threshold": matching.THRESHOLD})

    @app.get("/api/stats")
    def stats():
        return jsonify({"lost": repo.count_items(type="lost"),
                        "found": repo.count_items(type="found"),
                        "reunited": repo.count_items(type="found", status="reunited")})

    # ------------------------------------------------------------ auth
    @app.post("/api/auth/signup")
    def signup():
        d = body()
        email, pw = clean(d.get("email"), 120).lower(), d.get("password") or ""
        full_name, roll = clean(d.get("full_name"), 100), clean(d.get("roll_number"), 30)
        domain = os.getenv("COLLEGE_EMAIL_DOMAIN")          # optional restriction (report 1.5)
        if "@" not in email or len(pw) < 6 or not full_name:
            return err("valid email, full_name and a password of 6+ characters are required")
        if domain and not email.endswith("@" + domain.lstrip("@")):
            return err(f"Please register with your college e-mail (@{domain.lstrip('@')})")
        try:
            if repo.name == "supabase":
                res = repo.new_auth_client().auth.sign_up({
                    "email": email, "password": pw,
                    "options": {"data": {"full_name": full_name, "roll_number": roll}}})
                uid = res.user.id
                repo.c.table("profiles").insert({"user_id": uid, "full_name": full_name,
                                                 "email": email, "roll_number": roll}).execute()
            else:
                uid = repo.mem_signup(email, pw, full_name, roll)
        except Exception as e:
            return err(str(e), 400)
        return jsonify({"message": "Account created", "user_id": uid}), 201

    @app.post("/api/auth/login")
    def login():
        d = body()
        email, pw = clean(d.get("email"), 120).lower(), d.get("password") or ""
        try:
            if repo.name == "supabase":
                s = repo.new_auth_client().auth.sign_in_with_password({"email": email, "password": pw})
                meta = s.user.user_metadata or {}
                repo.ensure_profile(s.user.id, email,
                                    meta.get("full_name") or email.split("@")[0], meta.get("roll_number"))
                return jsonify({"access_token": s.session.access_token, "user_id": s.user.id})
            return jsonify(repo.mem_login(email, pw))
        except Exception as e:
            if "confirm" in str(e).lower():
                return err("Please confirm your e-mail first (check your inbox)", 401)
            return err("Invalid email or password", 401)

    # ------------------------------------------------------------ items
    @app.post("/api/items")
    def post_item():
        try:
            item, found = create_report(repo, body(), current_user())   # login optional (see README)
        except ValueError as e:
            return err(str(e))
        return jsonify({"message": f"Your {item['report_type']} item has been reported!",
                        "item": public_item(item, current_user()),
                        "matches": found}), 201

    @app.get("/api/items")
    def list_items():
        a = request.args
        f = {"type": a.get("type"), "status": a.get("status"), "category": a.get("category"),
             "location": a.get("location"), "date_from": a.get("date_from"),
             "date_to": a.get("date_to"), "q": a.get("q")}
        if f["type"] in ("all", ""):
            f["type"] = None
        rows = repo.list_items(f)
        return jsonify({"count": len(rows), "items": [public_item(r) for r in rows]})

    @app.get("/api/items/<item_id>")
    def get_item(item_id):
        it = repo.get_item(item_id)
        return jsonify(public_item(it, current_user())) if it else err("Item not found", 404)

    @app.get("/api/items/<item_id>/matches")
    def item_matches(item_id):
        it = repo.get_item(item_id)
        if not it:
            return err("Item not found", 404)
        out = [describe_match(repo, m) for m in repo.matches_for_item(item_id)]
        return jsonify({"count": len(out), "matches": out,
                        "note": "A match score does not prove ownership. Submit a claim to verify."})

    @app.get("/api/matches/top")
    def top_matches():
        ms = repo.top_matches(int(request.args.get("limit", 5)))
        return jsonify({"matches": [describe_match(repo, m) for m in ms]})

    # ------------------------------------------------------------ upload
    @app.post("/api/upload")
    def upload():
        if not current_user():
            return err("Login required", 401)
        f = request.files.get("file")
        kind = request.form.get("kind", "image")
        if not f or kind not in ("image", "proof"):
            return err("Send a 'file' and kind=image|proof")
        allowed = {"image/png", "image/jpeg", "image/webp"} | ({"application/pdf"} if kind == "proof" else set())
        if f.mimetype not in allowed:
            return err(f"Unsupported file type: {f.mimetype}")
        data = f.read()
        if len(data) > MAX_UPLOAD:
            return err("File larger than 5 MB", 413)
        url = repo.upload(kind, f.filename or "file", data, f.mimetype)
        if url.startswith("memory-file:"):               # local dev storage -> absolute URL
            url = request.host_url + "api/uploads/" + url.split(":", 1)[1]
        return jsonify({"url": url}), 201

    @app.get("/api/uploads/<fid>")
    def memory_file(fid):                                # only exists in memory (dev) mode
        f = getattr(repo, "files", {}).get(fid)
        return Response(f[0], mimetype=f[1]) if f else err("Not found", 404)

    # ------------------------------------------------------------ claims
    def claim_context(claim):
        match = repo.get_match(claim["match_id"])
        return match, repo.get_item(match["lost_item_id"]), repo.get_item(match["found_item_id"])

    @app.post("/api/claims")
    def post_claim():
        uid = current_user()
        if not uid:
            return err("Login required", 401)
        d = body()
        match = repo.get_match(d.get("match_id") or "")
        if not match:
            return err("Match not found", 404)
        details, proof = clean(d.get("identifying_details"), 500), clean(d.get("proof_url"), 500)
        if not (details or proof):
            return err("Provide an identifying detail or proof of ownership")
        lost, found = repo.get_item(match["lost_item_id"]), repo.get_item(match["found_item_id"])
        if found["status"] == "reunited" or lost["status"] == "reunited":
            return err("This item has already been returned", 409)
        if found.get("user_id") == uid:
            return err("You cannot claim an item you reported as found", 403)
        if lost.get("user_id") and lost["user_id"] != uid:
            return err("Only the person who reported the loss can claim this match", 403)
        if any(c["claimant_id"] == uid and c["status"] in ("pending", "info_requested")
               for c in repo.claims_for_match(match["id"])):
            return err("You already have an open claim on this match", 409)
        claim = repo.create_claim({"match_id": match["id"], "claimant_id": uid,
                                   "identifying_details": details or None,
                                   "proof_url": proof or None, "status": "pending"})
        for it in (lost, found):
            repo.update_item(it["id"], status="claim_pending")
        return jsonify({"message": "Claim submitted. The finder will review it.", "claim": claim}), 201

    @app.get("/api/claims/<claim_id>")
    def get_claim(claim_id):
        uid, claim = current_user(), repo.get_claim(claim_id)
        if not claim:
            return err("Claim not found", 404)
        _, _, found = claim_context(claim)
        if uid not in (claim["claimant_id"], found.get("user_id")) and not is_admin():
            return err("Not allowed", 403)
        return jsonify(claim)

    @app.patch("/api/claims/<claim_id>")
    def patch_claim(claim_id):
        uid, claim = current_user(), repo.get_claim(claim_id)
        if not claim:
            return err("Claim not found", 404)
        d = body()
        match, lost, found = claim_context(claim)
        action = d.get("action")

        # owner answers a "request more information"
        if uid == claim["claimant_id"] and action is None:
            if claim["status"] != "info_requested":
                return err("Nothing to update on this claim", 409)
            details, proof = clean(d.get("identifying_details"), 500), clean(d.get("proof_url"), 500)
            if not (details or proof):
                return err("Provide more details or proof")
            c = repo.update_claim(claim_id, status="pending",
                                  identifying_details=details or claim["identifying_details"],
                                  proof_url=proof or claim["proof_url"])
            return jsonify({"message": "Response sent to the finder", "claim": c})

        # finder decision (finder or admin)
        if not ((uid and uid == found.get("user_id")) or is_admin()):
            return err("Only the finder can review this claim", 403)
        if action not in ("accept", "reject", "request_info"):
            return err("action must be accept, reject or request_info")
        if claim["status"] in ("accepted", "rejected"):
            return err(f"Claim already {claim['status']}", 409)

        if action == "accept":
            c = repo.update_claim(claim_id, status="accepted")
            for it in (lost, found):
                repo.update_item(it["id"], status="reunited")
            for other in repo.claims_for_match(match["id"]):          # close competing claims
                if other["id"] != claim_id and other["status"] in ("pending", "info_requested"):
                    repo.update_claim(other["id"], status="rejected",
                                      finder_message="Item was returned to another claimant")
            msg = "Claim accepted. Item marked as Reunited."
        elif action == "reject":
            c = repo.update_claim(claim_id, status="rejected", finder_message=clean(d.get("message"), 300) or None)
            for it in (lost, found):
                repo.update_item(it["id"], status="potential_match")
            msg = "Claim rejected. The item stays available for other matches."
        else:
            note = clean(d.get("message"), 300)
            if not note:
                return err("Add a message saying what information you need")
            c = repo.update_claim(claim_id, status="info_requested", finder_message=note)
            msg = "More information requested from the owner."
        return jsonify({"message": msg, "claim": c})

    def enrich_claim(c):
        m = repo.get_match(c["match_id"])
        lost, found = repo.get_item(m["lost_item_id"]), repo.get_item(m["found_item_id"])
        return {**c, "score": m["match_score"], "lost_name": lost["name"],
                "found_name": found["name"], "location": found["location"],
                "image_url": found.get("image_url")}

    @app.get("/api/claims/<claim_id>/proof")
    def claim_proof(claim_id):
        uid, claim = current_user(), repo.get_claim(claim_id)
        if not claim:
            return err("Claim not found", 404)
        _, _, found = claim_context(claim)
        if uid not in (claim["claimant_id"], found.get("user_id")) and not is_admin():
            return err("Not allowed", 403)
        p = claim.get("proof_url")
        if not p:
            return err("No proof attached", 404)
        if repo.name == "supabase" and p.startswith("proofs/"):
            p = repo.signed_url(p)                       # private bucket -> short-lived link
        return jsonify({"url": p})

    # ------------------------------------------------------------ dashboard
    @app.get("/api/dashboard")
    def dashboard():
        uid = current_user()
        if not uid:
            return err("Login required", 401)
        mine = repo.list_items({})
        lost = [i for i in mine if i.get("user_id") == uid and i["report_type"] == "lost"]
        found = [i for i in mine if i.get("user_id") == uid and i["report_type"] == "found"]
        potential = [describe_match(repo, m) for i in lost for m in repo.matches_for_item(i["id"])
                     if i["status"] != "reunited"]
        submitted = repo.claims_by_user(uid)
        to_review = []
        for f in found:
            for m in repo.matches_for_item(f["id"]):
                to_review += [c for c in repo.claims_for_match(m["id"])
                              if c["status"] in ("pending", "info_requested")]
        return jsonify({
            "lost_items": {"active": sum(i["status"] != "reunited" for i in lost),
                           "potential_matches": len(potential),
                           "items": [public_item(i, uid) for i in lost]},
            "found_items": {"reported": len(found),
                            "reunited": sum(i["status"] == "reunited" for i in found),
                            "items": [public_item(i, uid) for i in found]},
            "claims": {"pending": sum(c["status"] in ("pending", "info_requested") for c in submitted),
                       "accepted": sum(c["status"] == "accepted" for c in submitted),
                       "submitted": [enrich_claim(c) for c in submitted],
                       "to_review": [enrich_claim(c) for c in to_review]},
            "potential_matches": potential,
        })

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1", port=int(os.getenv("PORT", 5000)))