# Smart Campus Lost & Found - Backend (Flask + Supabase)

## 1. Run locally (no Supabase needed)
    python -m venv venv && venv\Scripts\activate      # Windows  (Mac/Linux: source venv/bin/activate)
    pip install -r requirements.txt
    python test_api.py          # 11 tests should pass
    python app.py               # http://127.0.0.1:5000/api/health -> {"storage":"memory"}
Without a `.env`, the API uses an in-memory store seeded with the 4 cards from your frontend.

## 2. Create the database (Supabase)
1. supabase.com -> New project (note the DB password).
2. SQL Editor -> New query -> paste `schema.sql` -> Run. (Creates tables, categories, locations, RLS, storage buckets.)
3. Project Settings -> API: copy **Project URL** and the **service_role** key.
4. Copy `.env.example` to `.env` and fill both values. The service_role key is a SECRET: backend only.
5. Authentication -> Providers -> Email: for testing, switch off "Confirm email".
6. `python app.py` again: `/api/health` must now say `"storage":"supabase"`.

## 3. Connect the frontend (your index.html / script.js / style.css are NOT edited)
1. Copy everything in `frontend-additions/` into the same folder as `index.html`
   (shared.js, api-connector.js, account.html, dashboard.html, dashboard.js, pages.css).
2. In `index.html`, right after `<script src="script.js"></script>`, add the only edit needed:
       <script src="shared.js"></script>
       <script src="api-connector.js"></script>
3. Set `API_BASE` at the top of `shared.js` (local: `http://127.0.0.1:5000`; deployed: your Render URL).
New pages: `account.html` (log in / sign up), `dashboard.html` (potential matches + claim form,
claims to review with accept / reject / ask for more info, your claims, your reports).
Reports submitted while logged in are linked to your account; anonymous reports still work.

## 4. Deploy
- Backend: push `backend/` to GitHub -> Render -> New Web Service -> build `pip install -r requirements.txt`,
  start `gunicorn app:app`, add env vars from `.env`. Set `CORS_ORIGINS` to your Netlify URL.
- Then set `API_BASE` in api-connector.js to the Render URL and redeploy Netlify.
- Free Render sleeps when idle: first request can take ~30 s.

## API (report Table 5.8 + extras)
POST /api/auth/signup | /api/auth/login | /api/items | /api/upload | /api/claims
GET /api/items (q,type,category,location,date_from,date_to,status) | /api/items/<id> | /api/items/<id>/matches
GET /api/dashboard | /api/stats | /api/meta | /api/matches/top | /api/health
PATCH /api/claims/<id>  {"action":"accept|reject|request_info","message":"..."}  (finder), or owner reply with details
