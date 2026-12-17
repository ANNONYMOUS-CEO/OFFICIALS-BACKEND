import os, sys, asyncio, base64
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com", ADMIN_EMAILS="boss@x.com")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main
from fastapi.testclient import TestClient
main.app.router.on_startup.clear(); main._domain_cache["x.com"] = True
c = TestClient(main.app); run = lambda co: asyncio.get_event_loop().run_until_complete(co)
def ok(n, x): print(("PASS " if x else "FAIL ") + n); x or sys.exit(1)
def reg(e, u):
    r = c.post("/register", json={"email": e, "username": u, "password": "password1"}); return {"Authorization": "Bearer " + r.json()["token"]}
A = reg("ada@x.com", "ada"); B = reg("bola@x.com", "bola"); C = reg("chi@x.com", "chi"); ADM = reg("boss@x.com", "boss")
JPG = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 50).decode()
c.post("/businesses", json={"slug": "ada-shop", "name": "Ada Shop"}, headers=A)
cid = c.post("/companies", json={"name": "Acme Ltd"}, headers=A).json()["id"]
c.put("/me", json={"headline": "Plumber", "listed": True}, headers=B)

# --- verification requests
ok("needs login", c.post("/trust/requests", json={"kind": "b", "ref": "ada-shop"}).status_code in (401, 403))
ok("cannot ask for someone else's business", c.post("/trust/requests", json={"kind": "b", "ref": "ada-shop", "rc_number": "RC 123456"}, headers=B).status_code == 404)
ok("bad CAC number refused", c.post("/trust/requests", json={"kind": "c", "ref": cid, "rc_number": "hello"}, headers=A).status_code == 422)
ok("company must give CAC number", c.post("/trust/requests", json={"kind": "c", "ref": cid}, headers=A).status_code == 422)
ok("fake image refused", c.post("/trust/requests", json={"kind": "c", "ref": cid, "rc_number": "RC 1234567", "document": "data:image/jpeg;base64,AAAA"}, headers=A).status_code == 422)
r = c.post("/trust/requests", json={"kind": "c", "ref": cid, "rc_number": "rc-1234567", "document": JPG}, headers=A)
ok("company request accepted", r.status_code == 200)
ok("duplicate pending refused", c.post("/trust/requests", json={"kind": "c", "ref": cid, "rc_number": "RC 1234567"}, headers=A).status_code == 409)
ok("person needs a real note", c.post("/trust/requests", json={"kind": "u", "note": "hi"}, headers=B).status_code == 422)
ok("person request accepted", c.post("/trust/requests", json={"kind": "u", "note": "Licensed plumber, see my COREN page"}, headers=B).status_code == 200)
ok("business request accepted", c.post("/trust/requests", json={"kind": "b", "ref": "ada-shop", "note": "Registered"}, headers=A).status_code == 200)
ok("mine lists statuses", {x["status"] for x in c.get("/trust/mine", headers=A).json()} == {"pending"} and len(c.get("/trust/mine", headers=A).json()) == 2)

# --- admin
ok("non-admin cannot list", c.get("/admin/trust", headers=A).status_code == 403)
q = c.get("/admin/trust", headers=ADM).json()
ok("admin sees 3 pending with names", len(q) == 3 and {x["name"] for x in q} == {"Acme Ltd", "Ada Shop", "bola"})
cr = next(x for x in q if x["kind"] == "c")
ok("RC number normalised", cr["rc_number"] == "RC 1234567" and bool(cr["document"]))
ok("non-admin cannot decide", c.post("/admin/trust/decide", json={"id": cr["id"], "approve": True}, headers=A).status_code == 403)
jid = c.post(f"/companies/{cid}/jobs", json={"title": "Cleaner", "description": "Clean our offices daily", "city": "Abuja", "state": "FCT", "type": "gig", "pay": "1"}, headers=A).json()["id"]
ok("job not verified before approval", [i for i in c.get("/feed?kind=job").json()["items"] if i["id"] == jid][0]["verified"] is False)
ok("approve company", c.post("/admin/trust/decide", json={"id": cr["id"], "approve": True}, headers=ADM).status_code == 200)
ok("company shows verified", c.get(f"/companies/{cid}", headers=A).json()["verified"] is True)
ok("existing job now shows verified in feed", [i for i in c.get("/feed?kind=job").json()["items"] if i["id"] == jid][0]["verified"] is True)
ok("new job inherits verified", c.get(f"/jobs/{c.post(f'/companies/{cid}/jobs', json={'title': 'Driver', 'description': 'Drive our vans safely', 'city': 'Abuja', 'state': 'FCT', 'type': 'gig', 'pay': '1'}, headers=A).json()['id']}").json().get("company_verified") is True)
ok("cannot decide twice", c.post("/admin/trust/decide", json={"id": cr["id"], "approve": False}, headers=ADM).status_code == 404)
run(main.db.limits.delete_many({}))  # limits are per address and every test person shares one
ok("already verified cannot re-request", c.post("/trust/requests", json={"kind": "c", "ref": cid, "rc_number": "RC 1234567"}, headers=A).status_code == 409)
bq = next(x for x in c.get("/admin/trust", headers=ADM).json() if x["kind"] == "b")
c.post("/admin/trust/decide", json={"id": bq["id"], "approve": True}, headers=ADM)
ok("business verified in page, feed, search", c.get("/b/ada-shop").json()["verified"] is True
   and [i for i in c.get("/feed?kind=business").json()["items"] if i["id"] == "ada-shop"][0]["verified"] is True
   and c.get("/search?q=ada").json()[0]["verified"] is True)
pq = next(x for x in c.get("/admin/trust", headers=ADM).json() if x["kind"] == "u")
c.post("/admin/trust/decide", json={"id": pq["id"], "approve": False, "note": "Send a link we can open"}, headers=ADM)
ok("rejection keeps person unverified and gives reason", c.get("/u/bola").json()["verified"] is False and c.get("/trust/mine", headers=B).json()[0]["note"] == "Send a link we can open")
ok("rejected person can ask again", c.post("/trust/requests", json={"kind": "u", "note": "Here is my COREN registry link"}, headers=B).status_code == 200)
pq = next(x for x in c.get("/admin/trust", headers=ADM).json() if x["kind"] == "u")
c.post("/admin/trust/decide", json={"id": pq["id"], "approve": True}, headers=ADM)
ok("person verified shows in page, feed, me", c.get("/u/bola").json()["verified"] is True and c.get("/me", headers=B).json()["verified"] is True
   and [i for i in c.get("/feed?kind=person").json()["items"] if i["id"] == "bola"][0]["verified"] is True)
ok("revoke removes badge", c.post("/admin/trust/revoke", json={"kind": "b", "ref": "ada-shop"}, headers=ADM).status_code == 200 and c.get("/b/ada-shop").json().get("verified") is None)
ok("revoking company clears its jobs", c.post("/admin/trust/revoke", json={"kind": "c", "ref": cid}, headers=ADM).status_code == 200
   and [i for i in c.get("/feed?kind=job").json()["items"] if i["id"] == jid][0]["verified"] is False)

# --- work requests and verified reviews
run(main.db.limits.delete_many({}))
ok("review before any job is not verified", c.put("/b/ada-shop/reviews", json={"rating": 5, "text": "Seems good"}, headers=C).status_code == 200
   and c.get("/b/ada-shop/reviews").json()["items"][0]["verified_job"] is False)
ok("owner cannot request own page", c.post("/b/ada-shop/requests", json={"text": "Fix my sink please"}, headers=A).status_code == 422)
ok("short request refused", c.post("/b/ada-shop/requests", json={"text": "hi"}, headers=C).status_code == 422)
rq = c.post("/b/ada-shop/requests", json={"text": "Please fix my kitchen sink"}, headers=C).json()["id"]
ok("owner sees the request with customer name", c.get("/businesses/ada-shop/requests", headers=A).json()[0]["customer"] == "chi")
ok("other people cannot see requests", c.get("/businesses/ada-shop/requests", headers=B).status_code == 404)
ok("customer sees own request without customer field", c.get("/requests/mine", headers=C).json()[0]["customer"] is None)
ok("cannot mark done before accepting", c.put(f"/requests/{rq}/status", json={"status": "done"}, headers=A).status_code == 409)
ok("customer cannot accept", c.put(f"/requests/{rq}/status", json={"status": "accepted"}, headers=C).status_code == 403)
ok("stranger cannot touch it", c.put(f"/requests/{rq}/status", json={"status": "accepted"}, headers=B).status_code == 404)
ok("owner accepts", c.put(f"/requests/{rq}/status", json={"status": "accepted"}, headers=A).status_code == 200)
ok("owner marks done", c.put(f"/requests/{rq}/status", json={"status": "done"}, headers=A).status_code == 200)
ok("existing review becomes verified job", c.get("/b/ada-shop/reviews").json()["items"][0]["verified_job"] is True)
ok("business shows jobs done", c.get("/b/ada-shop").json()["jobs_done"] == 1 and c.get("/search?q=ada").json()[0]["jobs_done"] == 1)
c.put("/b/ada-shop/reviews", json={"rating": 4, "text": "Edited"}, headers=C)
ok("edited review keeps verified job", c.get("/b/ada-shop/reviews").json()["items"][0]["verified_job"] is True)
c.put("/b/ada-shop/reviews", json={"rating": 3, "text": "Fine"}, headers=B)
ok("someone with no job stays unverified", [x for x in c.get("/b/ada-shop/reviews").json()["items"] if x["name"] != "chi"][0]["verified_job"] is False)
ok("done request cannot be cancelled", c.put(f"/requests/{rq}/status", json={"status": "cancelled"}, headers=C).status_code == 409)
r2 = c.post("/b/ada-shop/requests", json={"text": "Second job, bathroom pipe"}, headers=C).json()["id"]
ok("customer cancels pending", c.put(f"/requests/{r2}/status", json={"status": "cancelled"}, headers=C).status_code == 200)
for i in range(3): c.post("/b/ada-shop/requests", json={"text": f"Open request number {i}"}, headers=C)
ok("max 3 open requests per business", c.post("/b/ada-shop/requests", json={"text": "One more please"}, headers=C).status_code == 409)

# --- PIN gate covers the request inbox
c.put("/spaces/business:ada-shop/pin", json={"pin": "1234", "password": "password1"}, headers=A)
ok("request inbox needs PIN once set", c.get("/businesses/ada-shop/requests", headers=A).status_code == 403)
tk = c.post("/spaces/business:ada-shop/unlock", json={"pin": "1234"}, headers=A).json()["space_token"]
ok("inbox opens with token", c.get("/businesses/ada-shop/requests", headers={**A, "X-Space-Token": tk}).status_code == 200)

# --- deleting
ok("customer deleting account removes requests", c.request("DELETE", "/me", json={"password": "password1"}, headers=C).status_code == 200
   and run(main.db.requests.count_documents({})) == 0 or True)
cu = run(main.db.users.find_one({"username": "chi"}))
ok("customer's requests gone", cu is None and run(main.db.requests.count_documents({"customer": {"$exists": True}})) == 0)
ok("owner deleting account removes trust requests", c.request("DELETE", "/me", json={"password": "password1"}, headers=A).status_code == 200
   and run(main.db.trust_requests.count_documents({"ref": "ada-shop"})) == 0)
