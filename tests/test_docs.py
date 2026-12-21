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
