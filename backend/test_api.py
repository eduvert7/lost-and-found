"""Run: python test_api.py   (uses the in-memory repo; no Supabase needed)"""
import io
import unittest

import matching
from app import create_app, seed_demo
from campus import infer_category, normalize_location
from db import MemoryRepo


class Base(unittest.TestCase):
    def setUp(self):
        self.repo = MemoryRepo()
        self.c = create_app(self.repo).test_client()

    def user(self, email, name="Test"):
        r = self.c.post("/api/auth/signup", json={"email": email, "password": "secret1", "full_name": name})
        self.assertEqual(r.status_code, 201, r.json)
        tok = self.c.post("/api/auth/login", json={"email": email, "password": "secret1"}).json["access_token"]
        return {"Authorization": f"Bearer {tok}"}


class TestMatching(unittest.TestCase):
    def test_report_worked_example(self):
        lost = dict(name="Black wallet", category="Accessories", location="Library",
                    event_date="2026-09-20", description="Black wallet with college ID card, small tear inside")
        found = dict(name="Black leather wallet", category="Accessories", location="Library",
                     event_date="2026-09-20", description="Black leather wallet with ID card inside")
        self.assertIn(matching.match_score(lost, found), range(85, 92))   # report shows 88

    def test_date_rules(self):
        self.assertEqual(matching.date_sim("2026-09-20", "2026-09-19"), 0.0)   # found before lost
        self.assertEqual(matching.date_sim("2026-09-20", "2026-09-20"), 1.0)
        self.assertEqual(matching.date_sim("2026-09-20", "2026-09-27"), 0.0)   # W = 7

    def test_normalisers(self):
        self.assertEqual(normalize_location("central library"), "Central Library")
        self.assertEqual(normalize_location("near the library 2nd floor"), "Central Library")
        self.assertEqual(normalize_location("canteen"), "Cafeteria")
        self.assertEqual(normalize_location("Block C"), "Block C")
        self.assertEqual(normalize_location("somewhere weird"), "Other")
        self.assertEqual(infer_category("Black wallet"), "Accessories")
        self.assertEqual(infer_category("Casio calculator"), "Electronics")
        self.assertEqual(infer_category("White earbuds"), "Electronics")


class TestFrontendContract(Base):
    """Exactly what the unchanged script.js form can send: type, name, location, description."""

    def test_form_payload_and_defaults(self):
        r = self.c.post("/api/items", json={"type": "lost", "name": "Black wallet",
                                            "location": "Central Library", "description": "blue sticker"})
        self.assertEqual(r.status_code, 201, r.json)
        it = r.json["item"]
        self.assertEqual((it["type"], it["status"], it["category"]), ("lost", "lost", "Accessories"))
        self.assertNotIn("identifying_details", it)
        self.assertNotIn("user_id", it)

    def test_validation(self):
        self.assertEqual(self.c.post("/api/items", json={"type": "lost", "name": "x"}).status_code, 400)
        self.assertEqual(self.c.post("/api/items", json={"type": "oops", "name": "a", "location": "b", "description": "c"}).status_code, 400)
        self.assertEqual(self.c.post("/api/items", json={"type": "lost", "name": "a", "location": "b",
                                                         "description": "c", "date": "garbage"}).status_code, 400)

    def test_search_filter_stats_and_cors(self):
        seed_demo(self.repo)
        self.assertEqual(self.c.get("/api/items").json["count"], 4)
        self.assertEqual(self.c.get("/api/items?type=lost").json["count"], 2)
        self.assertEqual(self.c.get("/api/items?type=found").json["count"], 2)
        self.assertEqual(self.c.get("/api/items?type=all").json["count"], 4)
        names = [i["name"] for i in self.c.get("/api/items?q=bottle").json["items"]]
        self.assertEqual(names, ["Blue water bottle"])
        self.assertEqual(self.c.get("/api/items?location=Block C").json["count"], 1)
        self.assertEqual(self.c.get("/api/items?category=Electronics").json["count"], 2)
        self.assertEqual(self.c.get("/api/stats").json, {"lost": 2, "found": 2, "reunited": 0})
        r = self.c.get("/api/health", headers={"Origin": "https://lostandfound4u.netlify.app"})
        self.assertEqual(r.headers.get("Access-Control-Allow-Origin"), "https://lostandfound4u.netlify.app")
        r = self.c.get("/api/health", headers={"Origin": "https://evil.example"})
        self.assertIsNone(r.headers.get("Access-Control-Allow-Origin"))

    def test_demo_calculator_match(self):
        """The frontend's demo card: 'Black calculator' lost vs 'Casio calculator' found, CSE Lab 2, 23 Sep."""
        self.c.post("/api/items", json={"type": "found", "name": "Casio calculator", "location": "CSE Lab 2",
                                        "description": "Black scientific calculator. Has initials written on the back.",
                                        "date": "2026-09-23"})
        r = self.c.post("/api/items", json={"type": "lost", "name": "Black calculator", "location": "CSE Lab 2",
                                            "description": "Black scientific calculator with initials", "date": "2026-09-23"})
        self.assertEqual(len(r.json["matches"]), 1)
        print("   demo calculator score:", r.json["matches"][0]["score"], r.json["matches"][0]["reasons"])
        self.assertGreaterEqual(r.json["matches"][0]["score"], 60)
        top = self.c.get("/api/matches/top").json["matches"][0]
        self.assertEqual(top["lost"]["name"], "Black calculator")

    def test_no_match_below_threshold(self):
        self.c.post("/api/items", json={"type": "found", "name": "Blue water bottle", "location": "Block C", "description": "steel", "date": "2026-09-22"})
        r = self.c.post("/api/items", json={"type": "lost", "name": "Calculator", "location": "Hostel", "description": "casio", "date": "2026-09-22"})
        self.assertEqual(r.json["matches"], [])


class TestFullLifecycle(Base):
    def test_claim_accept_flow(self):
        finder, owner, thief = self.user("finder@x.com"), self.user("owner@x.com"), self.user("thief@x.com")
        f = self.c.post("/api/items", headers=finder, json={
            "type": "found", "name": "Black leather wallet", "location": "Library", "date": "2026-09-20",
            "description": "Black leather wallet with ID card", "identifying_details": "tear inside"}).json["item"]
        self.assertEqual(f["identifying_details"], "tear inside")          # owner (finder) sees own private field
        self.assertNotIn("identifying_details", self.c.get(f"/api/items/{f['id']}").json)   # public does not

        lr = self.c.post("/api/items", headers=owner, json={
            "type": "lost", "name": "Black wallet", "location": "Central Library", "date": "2026-09-20",
            "description": "Black wallet with college ID card"})
        self.assertEqual(lr.status_code, 201)
        m = lr.json["matches"][0]
        self.assertGreaterEqual(m["score"], 60)
        lost_id = lr.json["item"]["id"]
        self.assertEqual(self.c.get(f"/api/items/{lost_id}").json["status"], "potential_match")
        self.assertEqual(self.c.get(f"/api/items/{lost_id}/matches").json["count"], 1)

        # auth / permission rules
        self.assertEqual(self.c.post("/api/claims", json={"match_id": m["match_id"], "identifying_details": "x"}).status_code, 401)
        self.assertEqual(self.c.post("/api/claims", headers=finder, json={"match_id": m["match_id"], "identifying_details": "x"}).status_code, 403)
        self.assertEqual(self.c.post("/api/claims", headers=thief, json={"match_id": m["match_id"], "identifying_details": "x"}).status_code, 403)
        self.assertEqual(self.c.post("/api/claims", headers=owner, json={"match_id": m["match_id"]}).status_code, 400)

        cl = self.c.post("/api/claims", headers=owner, json={"match_id": m["match_id"], "identifying_details": "small tear"})
        self.assertEqual(cl.status_code, 201, cl.json)
        cid = cl.json["claim"]["id"]
        self.assertEqual(self.c.post("/api/claims", headers=owner, json={"match_id": m["match_id"], "identifying_details": "again"}).status_code, 409)
        self.assertEqual(self.c.get(f"/api/items/{lost_id}").json["status"], "claim_pending")
        self.assertEqual(self.c.get(f"/api/items/{f['id']}").json["status"], "claim_pending")

        # only the finder may decide; thief cannot even read the claim
        self.assertEqual(self.c.patch(f"/api/claims/{cid}", headers=owner, json={"action": "accept"}).status_code, 403)
        self.assertEqual(self.c.get(f"/api/claims/{cid}", headers=thief).status_code, 403)
        tr = self.c.get("/api/dashboard", headers=finder).json["claims"]["to_review"]
        self.assertEqual(len(tr), 1)
        self.assertEqual((tr[0]["found_name"], tr[0]["lost_name"]), ("Black leather wallet", "Black wallet"))
        self.assertEqual(self.c.get(f"/api/claims/{cid}/proof", headers=finder).status_code, 404)   # no proof attached
        self.assertEqual(self.c.get(f"/api/claims/{cid}/proof", headers=thief).status_code, 403)

        # request info -> owner responds -> reject -> re-claim possible -> accept
        r = self.c.patch(f"/api/claims/{cid}", headers=finder, json={"action": "request_info"})
        self.assertEqual(r.status_code, 400)
        r = self.c.patch(f"/api/claims/{cid}", headers=finder, json={"action": "request_info", "message": "Which pocket?"})
        self.assertEqual(r.json["claim"]["status"], "info_requested")
        r = self.c.patch(f"/api/claims/{cid}", headers=owner, json={"identifying_details": "inner left pocket"})
        self.assertEqual(r.json["claim"]["status"], "pending")
        r = self.c.patch(f"/api/claims/{cid}", headers=finder, json={"action": "reject", "message": "not convinced"})
        self.assertEqual(r.json["claim"]["status"], "rejected")
        self.assertEqual(self.c.get(f"/api/items/{f['id']}").json["status"], "potential_match")
        cid2 = self.c.post("/api/claims", headers=owner, json={"match_id": m["match_id"], "identifying_details": "tear + ID of Palak"}).json["claim"]["id"]
        r = self.c.patch(f"/api/claims/{cid2}", headers=finder, json={"action": "accept"})
        self.assertEqual(r.json["claim"]["status"], "accepted")
        self.assertEqual(self.c.patch(f"/api/claims/{cid2}", headers=finder, json={"action": "reject"}).status_code, 409)

        self.assertEqual(self.c.get(f"/api/items/{lost_id}").json["status"], "reunited")
        self.assertEqual(self.c.get(f"/api/items/{f['id']}").json["status"], "reunited")
        self.assertEqual(self.c.get("/api/stats").json["reunited"], 1)
        self.assertEqual(self.c.post("/api/claims", headers=owner, json={"match_id": m["match_id"], "identifying_details": "x"}).status_code, 409)

        d = self.c.get("/api/dashboard", headers=owner).json
        self.assertEqual(d["claims"]["accepted"], 1)
        self.assertEqual(self.c.get("/api/dashboard", headers=finder).json["found_items"]["reunited"], 1)
        self.assertEqual(self.c.get("/api/dashboard").status_code, 401)

    def test_auth_and_upload(self):
        self.user("a@x.com")
        self.assertEqual(self.c.post("/api/auth/signup", json={"email": "a@x.com", "password": "secret1", "full_name": "A"}).status_code, 400)
        self.assertEqual(self.c.post("/api/auth/login", json={"email": "a@x.com", "password": "wrong"}).status_code, 401)
        self.assertEqual(self.c.post("/api/auth/signup", json={"email": "b", "password": "1", "full_name": ""}).status_code, 400)
        h = self.user("b@x.com")
        up = lambda hdr, name, mime, kind="image", size=10: self.c.post(
            "/api/upload", headers=hdr, content_type="multipart/form-data",
            data={"kind": kind, "file": (io.BytesIO(b"x" * size), name, mime)})
        self.assertEqual(up(h, "a.png", "image/png").status_code, 201)
        self.assertEqual(up({}, "a.png", "image/png").status_code, 401)
        self.assertEqual(up(h, "a.pdf", "application/pdf").status_code, 400)           # pdf only as proof
        self.assertEqual(up(h, "a.pdf", "application/pdf", "proof").status_code, 201)
        self.assertEqual(up(h, "a.exe", "application/x-msdownload").status_code, 400)
        self.assertEqual(up(h, "big.png", "image/png", size=6 * 1024 * 1024).status_code, 413)

    def test_404s_and_meta(self):
        self.assertEqual(self.c.get("/api/items/nope").status_code, 404)
        self.assertEqual(self.c.get("/api/items/nope/matches").status_code, 404)
        self.assertEqual(self.c.patch("/api/claims/nope", json={}).status_code, 404)
        self.assertIn("Central Library", self.c.get("/api/meta").json["locations"])


if __name__ == "__main__":
    unittest.main(verbosity=2)