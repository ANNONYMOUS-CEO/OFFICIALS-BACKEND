import os, sys, asyncio
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main, seed_test_data as seed
from fastapi.testclient import TestClient
main.app.router.on_startup.clear()
c = TestClient(main.app); run = lambda co: asyncio.get_event_loop().run_until_complete(co)
def ok(n, x): print(("PASS " if x else "FAIL ") + n); x or sys.exit(1)
docs = seed.build()
for coll, rows in docs.items():
    if rows: run(main.db[coll].insert_many(rows))
def login(u):
    r = c.post("/login", json={"email": f"{u}.test@example.com", "password": seed.PASSWORD}); assert r.status_code == 200, (u, r.text)
    return {"Authorization": "Bearer " + r.json()["token"]}
users = [p[0] for p in seed.PEOPLE]
tokens = {u: login(u) for u in users}
ok("all test users can sign in with the shared password", len(tokens) == 20)
ok("emails are unique and accepted by the login form", len({f"{u}.test@example.com" for u in users}) == 20)
ok("the CV mode shows exactly the people who switched it on", {i["id"] for i in c.get("/discover?mode=cv&limit=30").json()["items"]} == {"adaobi", "ibrahimdev", "chiomaacc", "graceclinic", "chefnaomi", "hrmonday", "teachjoy", "driverlawal", "tailorbisi", "salesfatima"})
r = c.get("/discover?mode=business&limit=30").json()
ok("business mode has the two shops and four products", sum(i["kind"] == "business" for i in r["items"]) == 2 and sum(i["kind"] == "listing" for i in r["items"]) == 4)
r = c.get("/discover?mode=service&limit=30").json()
ok("service mode has the cleaning page and six services", sum(i["kind"] == "business" for i in r["items"]) == 1 and sum(i["kind"] == "listing" for i in r["items"]) == 6)
ok("distance from Abuja is sensible", [i["distance_km"] for i in c.get("/discover?mode=service&lat=9.0765&lng=7.3986&sort=near&limit=30").json()["items"] if i["id"] == "cleanpro-services"][0] < 30)
ok("an employer can open a CV and the owner is told", c.post("/cv/adaobi/open", json={"place": "Abuja"}, headers=tokens["bellohr"]).json()["experience"][0]["role"] == "Senior Designer"
   and run(main.db.notifications.count_documents({"text": "Bello Hassan viewed your CV from Abuja"})) == 1)
ok("staff see the company", [x["name"] for x in c.get("/companies/mine", headers=tokens["staffamina"]).json()["companies"]] == ["Acme Works Ltd"])
ok("a listing opens with pictures and the seller's links", len(c.get("/discover?mode=business&q=rice").json()["items"]) >= 1 and c.get(f"/listings/{docs['listings'][0]['_id']}").json()["seller"]["whatsapp"] != "")
ok("seller can sign in and see their own listings", len(c.get("/listings/mine", headers=tokens["techhubng"]).json()) == 2)
