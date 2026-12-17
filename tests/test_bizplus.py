import os, sys, asyncio
from datetime import date, timedelta
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com")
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
def verify(u): run(main.db.users.update_one({"username": u}, {"$set": {"email_verified": True}}))
A = reg("ada@x.com", "ada"); B = reg("bola@x.com", "bola"); D = reg("dee@x.com", "dee"); E = reg("eve@x.com", "eve")
for u in ("ada", "bola", "dee", "eve"): verify(u)
c.post("/businesses", json={"slug": "ada-shop", "name": "Ada Shop", "address": "1 Wuse", "city": "Abuja", "phone": "0801"}, headers=A)
c.post("/businesses", json={"slug": "dee-shop", "name": "Dee Shop"}, headers=D)
run(main.db.businesses.update_one({"slug": "ada-shop"}, {"$set": {"address": "1 Wuse", "city": "Abuja", "phone": "0801"}}))

# followers
ok("count is public", c.get("/b/ada-shop/follow").json() == {"following": False, "count": 0})
ok("follow needs login", c.post("/b/ada-shop/follow").status_code in (401, 403))
ok("owner cannot follow own page", c.post("/b/ada-shop/follow", headers=A).status_code == 422)
ok("unknown page 404", c.post("/b/nope/follow", headers=B).status_code == 404)
ok("follow works and is not duplicated", c.post("/b/ada-shop/follow", headers=B).status_code == 200 and c.post("/b/ada-shop/follow", headers=B).status_code == 200 and c.get("/b/ada-shop/follow").json()["count"] == 1)
c.post("/b/ada-shop/follow", headers=E)
ok("state is per person", c.get("/b/ada-shop/follow", headers=B).json()["following"] is True and c.get("/b/ada-shop/follow", headers=D).json()["following"] is False)
ok("unfollow", c.delete("/b/ada-shop/follow", headers=E).status_code == 200 and c.get("/b/ada-shop/follow").json()["count"] == 1)

# announcements
ok("only owner posts", c.post("/businesses/ada-shop/announcements", json={"text": "Sale today"}, headers=B).status_code == 404 and c.post("/businesses/ada-shop/announcements", json={"text": "Sale today"}, headers=D).status_code == 404)
ok("too short refused", c.post("/businesses/ada-shop/announcements", json={"text": "hi"}, headers=A).status_code == 422)
r = c.post("/businesses/ada-shop/announcements", json={"text": "Half price on pipes this weekend"}, headers=A).json()
ok("follower told, owner and non-followers not", r["told"] == 1)
bola = run(main.db.users.find_one({"username": "bola"}))["_id"]; eve = run(main.db.users.find_one({"username": "eve"}))["_id"]
ok("notification reached the follower only", run(main.db.notifications.count_documents({"user": bola, "link": "/b/ada-shop"})) == 1 and run(main.db.notifications.count_documents({"user": eve, "link": "/b/ada-shop"})) == 0)
ok("public list shows it", [a["text"] for a in c.get("/b/ada-shop/announcements").json()] == ["Half price on pipes this weekend"])
ok("owner deletes", c.delete(f"/businesses/ada-shop/announcements/{r['id']}", headers=A).status_code == 200 and c.get("/b/ada-shop/announcements").json() == [])
ok("other owner cannot delete", c.delete(f"/businesses/ada-shop/announcements/{r['id']}", headers=D).status_code == 404)

# booking date
tom = (date.today() + timedelta(days=3)).isoformat()
ok("past booking day refused", c.post("/b/ada-shop/requests", json={"text": "Fix my sink", "when": "2020-01-01"}, headers=B).status_code == 422)
ok("bad booking day refused", c.post("/b/ada-shop/requests", json={"text": "Fix my sink", "when": "soon"}, headers=B).status_code == 422)
rid = c.post("/b/ada-shop/requests", json={"text": "Fix my sink", "when": tom}, headers=B).json()["id"]
ok("booking day shown to owner and customer", c.get("/businesses/ada-shop/requests", headers=A).json()[0]["when"] == tom and c.get("/requests/mine", headers=B).json()[0]["when"] == tom)
ok("when is optional", c.post("/b/ada-shop/requests", json={"text": "Another small job"}, headers=B).json()["id"] and True)

# quotes and invoices
Q = {"kind": "quote", "customer_name": "Bola Eze", "customer_contact": "0802", "request": rid, "items": [{"desc": "Pipe", "qty": 3, "price": 1500.5}, {"desc": "Labour", "qty": 1, "price": 5000}], "vat": 7.5, "notes": "Valid 14 days"}
ok("only owner can make docs", c.post("/businesses/ada-shop/docs", json=Q, headers=B).status_code == 404)
ok("empty items refused", c.post("/businesses/ada-shop/docs", json={**Q, "items": []}, headers=A).status_code == 422)
ok("negative price refused", c.post("/businesses/ada-shop/docs", json={**Q, "items": [{"desc": "x", "qty": 1, "price": -5}]}, headers=A).status_code == 422)
ok("vat over 20 refused", c.post("/businesses/ada-shop/docs", json={**Q, "vat": 50}, headers=A).status_code == 422)
ok("request from another business refused", c.post("/businesses/dee-shop/docs", json=Q, headers=D).status_code == 404)
q = c.post("/businesses/ada-shop/docs", json=Q, headers=A).json()
ok("numbered QUO-0001", q["number"] == "QUO-0001")
g = c.get(f"/businesses/ada-shop/docs/{q['id']}", headers=A).json()
ok("totals worked out by the server", g["subtotal"] == 9501.5 and g["vat_amount"] == 712.61 and g["total"] == 10214.11 and g["status"] == "draft")
ok("seller block carries business details", g["seller"]["name"] == "Ada Shop" and g["seller"]["address"] == "1 Wuse, Abuja" and g["seller"]["primary"] == "#0f6b56")
ok("customer cannot see a draft", c.get(f"/requests/{rid}/docs", headers=B).json() == [])
ok("draft can be edited", c.put(f"/businesses/ada-shop/docs/{q['id']}", json={**Q, "notes": "Valid 30 days"}, headers=A).status_code == 200)
ok("kind cannot change", c.put(f"/businesses/ada-shop/docs/{q['id']}", json={**Q, "kind": "invoice"}, headers=A).status_code == 422)
ok("quote cannot be marked paid", c.put(f"/businesses/ada-shop/docs/{q['id']}/status", json={"status": "paid"}, headers=A).status_code == 409)
ok("send", c.put(f"/businesses/ada-shop/docs/{q['id']}/status", json={"status": "sent"}, headers=A).status_code == 200)
ok("customer told", run(main.db.notifications.count_documents({"user": bola, "text": {"$regex": "QUO-0001"}})) == 1)
ok("sent doc cannot be edited or deleted", c.put(f"/businesses/ada-shop/docs/{q['id']}", json=Q, headers=A).status_code == 409 and c.delete(f"/businesses/ada-shop/docs/{q['id']}", headers=A).status_code == 409)
cd = c.get(f"/requests/{rid}/docs", headers=B).json()
ok("customer sees it with seller details", len(cd) == 1 and cd[0]["number"] == "QUO-0001" and cd[0]["seller"]["name"] == "Ada Shop")
ok("others cannot see it", c.get(f"/requests/{rid}/docs", headers=E).status_code == 404)
ok("only the customer responds", c.post(f"/docs/{q['id']}/respond", json={"accept": True}, headers=E).status_code == 404 and c.post(f"/docs/{q['id']}/respond", json={"accept": True}, headers=A).status_code == 404)
ok("customer accepts", c.post(f"/docs/{q['id']}/respond", json={"accept": True}, headers=B).json()["status"] == "accepted")
ok("cannot answer twice", c.post(f"/docs/{q['id']}/respond", json={"accept": False}, headers=B).status_code == 409)
ok("owner told", run(main.db.notifications.count_documents({"text": {"$regex": "QUO-0001 was accepted"}})) == 1)
inv = c.post(f"/businesses/ada-shop/docs/{q['id']}/invoice", headers=A).json()
ok("accepted quote becomes invoice INV-0001", inv["number"] == "INV-0001")
ig = c.get(f"/businesses/ada-shop/docs/{inv['id']}", headers=A).json()
ok("invoice copies items and links the quote", ig["from_quote"] == "QUO-0001" and ig["total"] == 10214.11 and ig["kind"] == "invoice" and ig["status"] == "draft")
ok("draft quote cannot become invoice", c.post("/businesses/ada-shop/docs", json={**Q, "request": None}, headers=A).status_code == 200 and c.post(f"/businesses/ada-shop/docs/{c.get('/businesses/ada-shop/docs?kind=quote', headers=A).json()[0]['id']}/invoice", headers=A).status_code == 409)
ok("invoice cannot be paid before sent", c.put(f"/businesses/ada-shop/docs/{inv['id']}/status", json={"status": "paid"}, headers=A).status_code == 409)
c.put(f"/businesses/ada-shop/docs/{inv['id']}/status", json={"status": "sent"}, headers=A)
ok("invoice paid", c.put(f"/businesses/ada-shop/docs/{inv['id']}/status", json={"status": "paid"}, headers=A).status_code == 200)
ok("customer told it is paid", run(main.db.notifications.count_documents({"user": bola, "text": {"$regex": "INV-0001 as paid"}})) == 1)
ok("paid cannot be cancelled", c.put(f"/businesses/ada-shop/docs/{inv['id']}/status", json={"status": "cancelled"}, headers=A).status_code == 409)
ok("list filters by kind", all(d["kind"] == "invoice" for d in c.get("/businesses/ada-shop/docs?kind=invoice", headers=A).json()) and len(c.get("/businesses/ada-shop/docs", headers=A).json()) == 3)
ok("numbers are per business", c.post("/businesses/dee-shop/docs", json={**Q, "request": None}, headers=D).json()["number"] == "QUO-0001")
ok("business delete removes everything", c.delete("/businesses/ada-shop", headers=A).status_code == 200 and run(main.db.biz_docs.count_documents({"slug": "ada-shop"})) == 0 and run(main.db.follows.count_documents({"slug": "ada-shop"})) == 0)
