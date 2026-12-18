import os, sys, asyncio, base64
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
main.app.router.on_startup.clear(); main._domain_cache["x.com"] = True
c = TestClient(main.app); run = lambda co: asyncio.get_event_loop().run_until_complete(co)
def ok(n, x): print(("PASS " if x else "FAIL ") + n); x or sys.exit(1)
def reg(e, u, name=""):
    r = c.post("/register", json={"email": e, "username": u, "password": "password1", "full_name": name}); return {"Authorization": "Bearer " + r.json()["token"]}
A = reg("ada@x.com", "ada", "Ada Obi"); B = reg("bola@x.com", "bola", "Bola Ade"); D = reg("dee@x.com", "dee", "Dee Ken")
uid = lambda n: run(main.db.users.find_one({"username": n}))["_id"]
JPG = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 60).decode()
PDF = "data:application/pdf;base64," + base64.b64encode(b"%PDF-1.4 " + b"0" * 60).decode()
ABUJA = {"state": "FCT", "city": "Abuja", "lat": 9.0765, "lng": 7.3986}

# --- CV card switch and base address
ok("cannot switch on without name and headline", c.put("/me/cvcard", json={"on": True}, headers=D).status_code == 422)
c.put("/me", json={"full_name": "Ada Obi", "headline": "Graphic designer", "bio": "I design brands", "skills": "Photoshop, Branding, Logos", "location": "Abuja", "phone": "08011112222", "show_phone": True, "show_location": True, "listed": False}, headers=A)
c.put("/me/cv", json={"experience": [{"role": "Designer", "company": "Acme", "period": "2020-2024", "details": "Brands"}], "education": []}, headers=A)
ok("base outside Nigeria refused", c.put("/me/base", json={"state": "x", "city": "London", "lat": 51.5, "lng": -0.1}, headers=A).status_code == 422)
ok("base saved", c.put("/me/base", json=ABUJA, headers=A).json()["base"]["city"] == "Abuja")
ok("card is off by default", c.get("/me/cvcard", headers=A).json()["on"] is False)
ok("off: not in discover", c.get("/discover?mode=cv").json()["total"] == 0)
ok("switch on", c.put("/me/cvcard", json={"on": True}, headers=A).json()["on"] is True)
r = c.get("/discover?mode=cv&lat=9.0&lng=7.4").json()
ok("on: card appears with skills, distance and no list jobs mixed in", r["total"] == 1 and r["items"][0]["skills"][:2] == ["Photoshop", "Branding"] and r["items"][0]["distance_km"] is not None and r["items"][0]["distance_km"] < 20 and r["items"][0]["kind"] == "cv")
ok("search by word", c.get("/discover?mode=cv&q=branding").json()["total"] == 1 and c.get("/discover?mode=cv&q=plumber").json()["total"] == 0)
ok("skill filter", c.get("/discover?mode=cv&skill=logos").json()["total"] == 1 and c.get("/discover?mode=cv&skill=welding").json()["total"] == 0)
ok("city filter", c.get("/discover?mode=cv&city=abuja").json()["total"] == 1 and c.get("/discover?mode=cv&city=kano").json()["total"] == 0)
ok("radius filter drops far people", c.get("/discover?mode=cv&lat=12.0&lng=8.59&radius_km=50").json()["total"] == 0 and c.get("/discover?mode=cv&lat=9.0&lng=7.4&radius_km=50").json()["total"] == 1)

# --- opening and downloading a CV
ok("anonymous cannot open a CV", c.post("/cv/ada/open", json={}).status_code in (401, 403))
ok("unknown person 404", c.post("/cv/nobody/open", json={}, headers=B).status_code == 404)
r = c.post("/cv/ada/open", json={"place": "Lagos", "lat": 6.5244, "lng": 3.3792}, headers=B).json()
ok("CV opens with jobs and phone the owner chose to show", r["name"] == "Ada Obi" and r["experience"][0]["role"] == "Designer" and r["phone"] == "08011112222")
ok("owner is told who looked, and from where", run(main.db.notifications.count_documents({"user": uid("ada"), "text": "Bola Ade viewed your CV from Lagos"})) == 1)
c.post("/cv/ada/open", json={"place": "Lagos"}, headers=B)
ok("a repeat look is logged but does not spam notifications", run(main.db.cv_events.count_documents({"owner": uid("ada")})) == 2 and run(main.db.notifications.count_documents({"user": uid("ada"), "text": {"$regex": "viewed your CV"}})) == 1)
ok("location is stored only as an area", run(main.db.cv_events.find_one({"owner": uid("ada")}))["lat"] == 6.52)
c.post("/cv/ada/open", json={}, headers=A)
ok("owner looking at own CV is not logged", run(main.db.cv_events.count_documents({"owner": uid("ada")})) == 2)
ok("no uploaded pdf yet", c.post("/cv/ada/download", json={"kind": "pdf"}, headers=B).status_code == 404)
ok("bad pdf refused", c.put("/me/cv-files", json={"pdf": "data:application/pdf;base64," + base64.b64encode(b"not a pdf").decode()}, headers=A).status_code == 422)
ok("bad jpg refused", c.put("/me/cv-files", json={"jpg": "data:image/jpeg;base64," + base64.b64encode(b"nope").decode()}, headers=A).status_code == 422)
ok("files saved", c.put("/me/cv-files", json={"jpg": JPG, "pdf": PDF}, headers=A).json() == {"has_jpg": True, "has_pdf": True})
ok("card shows both formats", c.get("/discover?mode=cv").json()["items"][0]["has_pdf"] is True)
d = c.post("/cv/ada/download", json={"kind": "pdf", "place": "Kaduna"}, headers=B).json()
ok("pdf download returns the file", d["file"] == PDF)
ok("download is announced", run(main.db.notifications.count_documents({"user": uid("ada"), "text": "Bola Ade downloaded your CV from Kaduna"})) == 1)
ok("generated download is logged without a file", c.post("/cv/ada/download", json={"kind": "generated"}, headers=D).json()["file"] is None)
ok("tapping call is logged and announced", c.post("/cv/ada/download", json={"kind": "call", "place": "Jos"}, headers=B).status_code == 200 and run(main.db.notifications.count_documents({"user": uid("ada"), "text": "Bola Ade tapped Call on your CV from Jos"})) == 1)
act = c.get("/me/cv-activity", headers=A).json()
ok("activity lists who, what and where", len(act) == 5 and act[1]["kind"] == "download" and act[1]["viewer"]["name"] == "Dee Ken" and any(a["place"] == "Kaduna" for a in act))
ok("others see no activity", c.get("/me/cv-activity", headers=B).json() == [])
ok("remove the jpg", c.put("/me/cv-files", json={"jpg": ""}, headers=A).json() == {"has_jpg": False, "has_pdf": True})
c.put("/me/cvcard", json={"on": False}, headers=A)
ok("switch off hides the CV from others but not the owner", c.post("/cv/ada/open", json={}, headers=B).status_code == 404 and c.post("/cv/ada/open", json={}, headers=A).status_code == 200)

# --- listings
c.post("/businesses", json={"slug": "ada-prints", "name": "Ada Prints"}, headers=A)
c.put("/businesses/ada-prints", json={"name": "Ada Prints", "category": "Printing", "description": "Banners", "city": "Abuja", "state": "FCT", "offer": "services", "service_modes": ["walk_in", "comes_to_you"], "lat": 9.07, "lng": 7.4}, headers=A)
c.post("/businesses", json={"slug": "bola-foods", "name": "Bola Foods"}, headers=B)
c.put("/businesses/bola-foods", json={"name": "Bola Foods", "category": "Food", "description": "Rice and beans", "city": "Lagos", "state": "Lagos", "offer": "products", "lat": 6.52, "lng": 3.38}, headers=B)
ok("bad listing type refused", c.post("/listings", json={"type": "thing", "title": "Hello"}, headers=A).status_code == 422)
ok("bad mode refused", c.post("/listings", json={"type": "service", "title": "Hello", "modes": ["teleport"]}, headers=A).status_code == 422)
ok("big photo refused", c.post("/listings", json={"type": "product", "title": "Hello", "photos": ["data:image/jpeg;base64," + "A" * 140000]}, headers=A).status_code == 422)
ok("cannot post under someone elses business", c.post("/listings", json={"type": "product", "title": "Rice 50kg", "business": "bola-foods"}, headers=A).status_code in (403, 404))
l1 = c.post("/listings", json={"type": "product", "title": "Rice 50kg bag", "price": "NGN 85,000", "description": "Local rice", "category": "Food", "photos": [JPG, JPG + "A" * 0], "business": "bola-foods"}, headers=B).json()["id"]
l2 = c.post("/listings", json={"type": "service", "title": "Plumber on call", "price": "from NGN 5,000", "description": "I come to you", "category": "Plumbing", "modes": ["comes_to_you", "walk_in"], "city": "Abuja", "state": "FCT", "lat": 9.06, "lng": 7.49}, headers=A).json()["id"]
l3 = c.post("/listings", json={"type": "service", "title": "Mobile mechanic", "category": "Mechanic", "modes": ["comes_to_you"], "city": "Kano", "state": "Kano"}, headers=D).json()["id"]
dt = c.get(f"/listings/{l1}").json()
ok("detail has photos, seller links and counts", len(dt["photos"]) == 2 and dt["seller"]["kind"] == "business" and dt["seller"]["slug"] == "bola-foods" and dt["price"] == "NGN 85,000" and dt["views"] == 1)
ok("person seller", c.get(f"/listings/{l2}").json()["seller"]["kind"] == "person")
ok("photo route works", c.get(f"/img/l/{l1}/0").status_code == 200 and c.get(f"/img/l/{l1}/9").status_code == 404)
r = c.get("/discover?mode=business").json()
ok("business mode: the product shop and the product, not services", {i["kind"] for i in r["items"]} == {"business", "listing"} and all(i.get("type") in (None, "product") for i in r["items"]) and "ada-prints" not in [i["id"] for i in r["items"]])
r = c.get("/discover?mode=service").json()
ok("service mode: services page and the two services", {i["id"] for i in r["items"]} == {"ada-prints", l2, l3})
ok("service-mode filter", {i["id"] for i in c.get("/discover?mode=service&service_mode=walk_in").json()["items"]} == {"ada-prints", l2})
ok("category filter", [i["id"] for i in c.get("/discover?mode=service&category=plumb").json()["items"]] == [l2])
ok("categories offered for the filter chips", set(c.get("/discover?mode=service").json()["categories"]) >= {"Plumbing", "Mechanic", "Printing"})
r = c.get("/discover?mode=service&lat=9.07&lng=7.4&sort=near").json()
ok("near sort puts closest first and reports km", r["items"][0]["distance_km"] is not None and r["items"][0]["distance_km"] <= r["items"][1]["distance_km"] and r["items"][-1]["id"] == l3 and r["items"][-1]["distance_km"] is None)
ok("search words work for listings", [i["id"] for i in c.get("/discover?mode=business&q=rice").json()["items"] if i["kind"] == "listing"] == [l1])

# --- likes, comments
ok("like a listing", c.post("/feed/like", json={"kind": "listing", "id": l1}, headers=D).json() == {"liked": True, "likes": 1})
ok("liked flag in feed", [i["liked"] for i in c.get("/discover?mode=business", headers=D).json()["items"] if i["id"] == l1] == [True])
ok("save a listing", c.post("/saves", json={"kind": "listing", "id": l1}, headers=D).status_code == 200)
cm = c.post(f"/listings/{l1}/comments", json={"text": "Is it still available?"}, headers=D)
ok("comment added and seller told", cm.status_code == 200 and run(main.db.notifications.count_documents({"user": uid("bola"), "text": {"$regex": "commented on Rice"}})) == 1)
ok("anonymous cannot comment", c.post(f"/listings/{l1}/comments", json={"text": "hi"}).status_code in (401, 403))
lst = c.get(f"/listings/{l1}/comments").json()
ok("comments listed, counted", len(lst) == 1 and lst[0]["name"] == "Dee Ken" and c.get(f"/listings/{l1}").json()["comments"] == 1)
ok("stranger cannot delete a comment", c.delete(f"/listings/{l1}/comments/{lst[0]['id']}", headers=A).status_code == 403)
ok("seller can delete a comment", c.delete(f"/listings/{l1}/comments/{lst[0]['id']}", headers=B).status_code == 200 and c.get(f"/listings/{l1}").json()["comments"] == 0)

# --- editing and ownership
ok("only the owner can edit", c.put(f"/listings/{l1}", json={"type": "product", "title": "Hacked"}, headers=A).status_code == 404)
ok("edit keeps a picture and changes the title", c.put(f"/listings/{l1}", json={"type": "product", "title": "Rice 25kg bag", "photos": ["keep:0"], "business": "bola-foods"}, headers=B).status_code == 200 and len(c.get(f"/listings/{l1}").json()["photos"]) == 1)
ok("my listings", len(c.get("/listings/mine", headers=B).json()) == 1)
ok("business page lists its listings", len(c.get("/b/bola-foods/listings").json()) == 1 and len(c.get("/u/ada/listings").json()) == 1)
ok("pause hides from the feed", c.put(f"/listings/{l1}/status", json={"active": False}, headers=B).json()["status"] == "paused" and c.get(f"/listings/{l1}").status_code == 404)
c.put(f"/listings/{l1}/status", json={"active": True}, headers=B)
ok("cap on listings", all(c.post("/listings", json={"type": "product", "title": f"Item {i}"}, headers=D).status_code == 200 for i in range(39)) and c.post("/listings", json={"type": "product", "title": "One too many"}, headers=D).status_code == 409)

# --- clean-up
ok("deleting a business removes its listings", c.delete("/businesses/bola-foods", headers=B).status_code == 200 and c.get(f"/listings/{l1}").status_code == 404)
before = run(main.db.listings.count_documents({"owner": uid("ada")}))
ok("account delete removes listings, comments and CV logs", c.request("DELETE", "/me", json={"password": "password1"}, headers=A).status_code == 200 and before == 1 and run(main.db.listings.count_documents({"owner": uid("dee")})) == 40 and run(main.db.cv_events.count_documents({})) == 0 and run(main.db.cv_files.count_documents({})) == 0)
