import os, sys, asyncio, base64, io
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
from PIL import Image
main.app.router.on_startup.clear(); main._domain_cache["x.com"] = True
c = TestClient(main.app); run = lambda co: asyncio.get_event_loop().run_until_complete(co)
def ok(n, x): print(("PASS " if x else "FAIL ") + n); x or sys.exit(1)
def reg(e, u, name):
    r = c.post("/register", json={"email": e, "username": u, "password": "password1", "full_name": name}); return {"Authorization": "Bearer " + r.json()["token"]}
def jpeg(w=1000, h=1400):
    b = io.BytesIO(); Image.new("RGB", (w, h), (200, 30, 30)).save(b, "JPEG"); return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
A = reg("a@x.com", "amaka", "Amaka Obi"); B = reg("b@x.com", "bola", "Bola Ade")
for u in ("amaka", "bola"): run(main.db.users.update_one({"username": u}, {"$set": {"email_verified": True}}))
c.put("/me", json={"full_name": "Amaka Obi", "headline": "Designer", "skills": "Logo, Branding", "bio": "I design."}, headers=A)
ok("anonymous cannot add a document", c.post("/me/docs", json={"kind": "cv", "data": jpeg()}).status_code in (401, 403))
ok("a non-JPEG is refused", c.post("/me/docs", json={"kind": "cv", "data": "data:image/jpeg;base64,AAAA"}, headers=A).status_code == 422)
ok("bad kind refused", c.post("/me/docs", json={"kind": "virus", "data": jpeg(200, 200)}, headers=A).status_code == 422)
r = c.post("/me/docs", json={"kind": "certificate", "title": "ICAN", "data": jpeg(400, 300)}, headers=A); cert = r.json()["id"]
ok("certificate added", r.status_code == 200)
r = c.post("/me/docs", json={"kind": "cv", "title": "My CV", "data": jpeg()}, headers=A); cv = r.json()["id"]
ok("CV picture added", r.status_code == 200)
mine = c.get("/me/docs", headers=A).json()
ok("my list shows the CV first, then the certificate", [i["kind"] for i in mine["items"]] == ["cv", "certificate"])
ok("CV is not public yet, so a stranger gets nothing", c.get("/people/amaka/docs").json()["items"] == [] and c.get(f"/img/d/{cv}").status_code == 404)
tok = mine["items"][0]["url"].split("t=")[1]
ok("the owner can preview with a preview link", c.get(f"/img/d/{cv}?t={tok}").status_code == 200)
ok("a preview link is not a login", c.get("/me", headers={"Authorization": "Bearer " + tok}).status_code == 401)
ok("someone else's preview link does not work", c.get(f"/img/d/{cv}?t=" + main.jwt.encode({"sub": "x", "pv": 1}, main.SECRET, "HS256")).status_code == 404)
run(main.db.users.update_one({"username": "amaka"}, {"$set": {"cv_public": True, "base": {"city": "Abuja", "state": "FCT", "lat": 9, "lng": 7}}}))
pub = c.get("/people/amaka/docs").json()["items"]
ok("with the CV on, anyone can see the slides, CV first", [i["kind"] for i in pub] == ["cv", "certificate"])
r = c.get(f"/img/d/{cv}?w=300"); im = Image.open(io.BytesIO(r.content))
ok("the thumbnail is a smaller JPEG", r.status_code == 200 and im.width == 300 and r.headers["content-type"] == "image/jpeg")
ok("full size is served too", Image.open(io.BytesIO(c.get(f"/img/d/{cv}").content)).width == 1000)
feed = c.get("/discover?mode=cv").json()["items"]
it = [x for x in feed if x["id"] == "amaka"][0]
ok("feed card cover is the CV picture and there is a separate avatar", f"/img/d/{cv}" in it["image"] and it["has_cover"] and "avatar" in it and it["docs_n"] == 2)
ok("stranger cannot delete my document", c.delete(f"/me/docs/{cv}", headers=B).status_code == 404)
r = c.post("/me/docs/from-profile", headers=A)
ok("a CV picture can be made from the profile", r.status_code == 200 and len(c.get("/me/docs", headers=A).json()["items"]) == 3)
for _ in range(10): c.post("/me/docs", json={"kind": "other", "data": jpeg(100, 100)}, headers=A)
ok("limit of 12 documents", c.post("/me/docs", json={"kind": "other", "data": jpeg(100, 100)}, headers=A).status_code == 409)
ok("owner deletes", c.delete(f"/me/docs/{cert}", headers=A).status_code == 200)
# user without documents but with the older single JPG CV
run(main.db.users.update_one({"username": "bola"}, {"$set": {"cv_public": True, "cv_has_jpg": True}})); run(main.db.cv_files.insert_one({"_id": run(main.db.users.find_one({"username": "bola"}))["_id"], "jpg": jpeg(300, 400)}))
ok("older single JPG CV still shows as a slide and cover", c.get("/people/bola/docs").json()["items"][0]["url"] == "/img/cv/bola" and c.get("/img/cv/bola?w=100").status_code == 200)
c.put("/me", json={"full_name": "Cee", "headline": "Cook"}, headers=reg("c@x.com", "cee", "Cee")); run(main.db.users.update_one({"username": "cee"}, {"$set": {"cv_public": True, "email_verified": True}}))
it = [x for x in c.get("/discover?mode=cv").json()["items"] if x["id"] == "cee"][0]
ok("someone with no document has has_cover false", it["has_cover"] is False and it["docs_n"] == 0)
# ---- shops, services and companies on the feed ----
run(main.db.businesses.insert_one({"slug": "bola-print", "owner": run(main.db.users.find_one({"username": "bola"}))["_id"], "name": "Bola Print", "category": "Printing", "description": "Cards", "city": "Abuja", "state": "FCT",
    "logo": jpeg(100, 100), "offer": "products", "items": [{"title": "Flyers", "price": "N5000", "photo": jpeg(500, 400)}, {"title": "Cards", "price": "", "photo": None}], "views": 0, "likes": 0}))
b = [x for x in c.get("/discover?mode=business").json()["items"] if x["id"] == "bola-print"][0]
ok("shop card: cover is the first item picture, logo is a separate round avatar", "/img/bi/bola-print/0" in b["image"] and "/img/b/bola-print" in b["avatar"] and b["has_cover"] and b["docs_n"] == 2)
ok("shop item picture is served, resized", c.get("/img/bi/bola-print/0?w=200").status_code == 200 and c.get("/img/bi/bola-print/5").status_code == 404)
g = c.get("/b/bola-print/gallery").json()["items"]
ok("shop gallery lists item pictures then the logo", len(g) == 2 and g[0]["title"] == "Flyers" and g[-1]["url"] == "/img/b/bola-print")
run(main.db.companies.insert_one({"name": "Acme Ltd", "owner": 1, "members": [], "verified": True, "profile": {"slug": "acme", "public": True, "tagline": "We build", "industry": "Engineering", "city": "Abuja", "state": "FCT", "logo": jpeg(120, 120), "cover": jpeg(600, 300)}}))
run(main.db.companies.insert_one({"name": "Hidden Ltd", "owner": 1, "members": [], "profile": {"slug": "hid", "public": False, "logo": jpeg(50, 50)}}))
cs = c.get("/discover?mode=company").json()["items"]
ok("companies feed lists only public companies", [x["id"] for x in cs] == ["acme"] and cs[0]["kind"] == "company")
ok("company card has cover, logo avatar and verified", "/img/c/acme/cover" in cs[0]["image"] and "/img/c/acme/logo" in cs[0]["avatar"] and cs[0]["verified"] and cs[0]["docs_n"] == 2 and cs[0]["subtitle"] == "Engineering")
ok("company pictures are served; private company has none", c.get("/img/c/acme/cover?w=200").status_code == 200 and c.get("/img/c/hid/logo").status_code == 404)
ok("company gallery", [i["title"] for i in c.get("/c/acme/gallery").json()["items"]] == ["Cover", "Acme Ltd logo"] and c.get("/c/hid/gallery").status_code == 404)
ok("company search by industry word", len(c.get("/discover?mode=company&q=engineering").json()["items"]) == 1 and c.get("/discover?mode=company&q=zebra").json()["items"] == [])
# ---- fallback pictures: service listings without photos, company projects ----
bola = run(main.db.users.find_one({"username": "bola"}))["_id"]
run(main.db.portfolio.insert_one({"user": bola, "title": "Brochure", "images": [jpeg(500, 400)], "public": True, "created": main.datetime.now(main.timezone.utc)}))
run(main.db.listings.insert_one({"owner": bola, "type": "service", "title": "Printing jobs", "price": "", "description": "d", "category": "Printing", "photos": [], "status": "active", "modes": [], "created": main.datetime.now(main.timezone.utc), "views": 0, "likes": 0, "city": "Abuja", "state": "FCT"}))
ls = [x for x in c.get("/discover?mode=service").json()["items"] if x["kind"] == "listing" and x["title"] == "Printing jobs"][0]
ok("a service with no photo shows the seller's portfolio picture", "/img/pf/" in ls["image"] and ls["docs_n"] == 1)
pid = ls["image"].split("/img/pf/")[1].split("/")[0]
ok("portfolio picture is served and resized", c.get(f"/img/pf/{pid}/0?w=200").status_code == 200 and c.get(f"/img/pf/{pid}/3").status_code == 404)
run(main.db.companies.update_one({"profile.slug": "acme"}, {"$set": {"profile.cover": None, "profile.projects": [{"title": "Tower", "client": "X", "year": "2024", "text": "", "photo": jpeg(500, 300)}]}}))
co = c.get("/discover?mode=company").json()["items"][0]
ok("company with no cover shows a finished project picture", "/img/cp/acme/0" in co["image"] and co["docs_n"] == 2)
ok("project picture served; gallery lists it", c.get("/img/cp/acme/0?w=100").status_code == 200 and [i["title"] for i in c.get("/c/acme/gallery").json()["items"]] == ["Tower", "Acme Ltd logo"])
ok("public company page links project pictures, no raw data", c.get("/c/acme").json()["projects"][0]["photo"] == "/img/cp/acme/0")
