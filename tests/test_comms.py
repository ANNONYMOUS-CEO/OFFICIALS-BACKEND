import os, sys, asyncio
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
A = reg("ada@x.com", "ada"); B = reg("bola@x.com", "bola"); D = reg("dee@x.com", "dee"); F = reg("fay@x.com", "fay"); E = reg("eve@x.com", "eve")
cid = c.post("/companies", json={"name": "Acme Works Ltd"}, headers=A).json()["id"]
for u, H in (("bola", B), ("dee", D), ("fay", F)):
    c.post(f"/companies/{cid}/invite", json={"username": u}, headers=A); c.post(f"/companies/{cid}/respond", json={"accept": True}, headers=H)
c.put(f"/companies/{cid}/members/dee/role", json={"role": "hr"}, headers=A)
cid2 = c.post("/companies", json={"name": "Other"}, headers=E).json()["id"]
c.put(f"/companies/{cid}/staff/bola", json={"department": "Works"}, headers=D); c.put(f"/companies/{cid}/staff/fay", json={"department": "Sales"}, headers=D)
uid = lambda n: run(main.db.users.find_one({"username": n}))["_id"]
def notes(n, pat): return run(main.db.notifications.count_documents({"user": uid(n), "text": {"$regex": pat}}))
P = f"/companies/{cid}/posts"

# posts
ok("member cannot post", c.post(P, json={"kind": "memo", "title": "Hello all", "body": "x"}, headers=B).status_code == 403)
ok("outsider blocked", c.get(P, headers=E).status_code == 404)
ok("bad kind refused", c.post(P, json={"kind": "spam", "title": "Hello all", "body": "x"}, headers=A).status_code == 422)
ok("unknown department refused", c.post(P, json={"kind": "memo", "title": "Hello all", "body": "x", "department": "Moon"}, headers=A).status_code == 422)
p1 = c.post(P, json={"kind": "announcement", "title": "Office closed Friday", "body": "Public holiday", "requires_ack": True}, headers=D).json()
ok("everyone but the author is told", p1["told"] == 3 and notes("bola", "Office closed") == 1 and notes("ada", "Office closed") == 1 and notes("dee", "Office closed") == 0)
p2 = c.post(P, json={"kind": "memo", "title": "Works safety rules", "body": "Wear boots", "department": "Works"}, headers=A).json()
ok("department memo goes to that department only", p2["told"] == 1 and notes("bola", "safety rules") == 1 and notes("fay", "safety rules") == 0)
ok("staff list respects departments", sorted(x["title"] for x in c.get(P, headers=F).json()) == ["Office closed Friday"] and len(c.get(P, headers=B).json()) == 2)
ok("managers see everything", len(c.get(P, headers=A).json()) == 2)
ok("staff in another department cannot confirm", c.post(f"{P}/{p2['id']}/read", headers=F).status_code == 404)
l = {x["title"]: x for x in c.get(P, headers=B).json()}
ok("unread flags", l["Office closed Friday"]["read"] is False and "read_count" not in l["Office closed Friday"])
c.post(f"{P}/{p1['id']}/read", headers=B); c.post(f"{P}/{p1['id']}/read", headers=B)
ok("read once even if tapped twice", c.get(P, headers=B).json()[1]["read"] is True)
mgr = {x["title"]: x for x in c.get(P, headers=D).json()}["Office closed Friday"]
ok("manager sees receipts with names of who has not read", mgr["read_count"] == 1 and mgr["audience"] == 3 and sorted(mgr["unread_names"]) == ["ada", "fay"])
ok("summary counts unread", c.get(f"/companies/{cid}/hub/summary", headers=F).json()["unread_posts"] == 1 and c.get(f"/companies/{cid}/hub/summary", headers=B).json()["unread_posts"] == 1)
ok("only managers delete posts", c.delete(f"{P}/{p1['id']}", headers=B).status_code == 403 and c.delete(f"{P}/{p1['id']}", headers=D).status_code == 200 and run(main.db.post_reads.count_documents({})) == 0)

# channels
CH = f"/companies/{cid}/channels"
chs = c.get(CH, headers=B).json()
ok("general channel appears by itself", [x["name"] for x in chs] == ["general"])
gid = chs[0]["id"]
ok("member cannot create channel", c.post(CH, json={"name": "sales"}, headers=B).status_code == 403)
ok("channel name tidied and unique", c.post(CH, json={"name": "Site Visits!"}, headers=A).json()["name"] == "site-visits" and c.post(CH, json={"name": "site visits"}, headers=A).status_code == 409)
ok("members chat", c.post(f"{CH}/{gid}/messages", json={"text": "Good morning"}, headers=B).status_code == 200 and c.post(f"{CH}/{gid}/messages", json={"text": "Morning!"}, headers=F).status_code == 200)
msgs = c.get(f"{CH}/{gid}/messages", headers=B).json()
ok("messages in order with names and ownership", [x["text"] for x in msgs] == ["Good morning", "Morning!"] and msgs[0]["mine"] and not msgs[1]["mine"])
ok("outsider cannot read or post", c.get(f"{CH}/{gid}/messages", headers=E).status_code == 404 and c.post(f"{CH}/{gid}/messages", json={"text": "hi"}, headers=E).status_code == 404)
ok("other company's channel id is not reachable", c.get(f"/companies/{cid2}/channels/{gid}/messages", headers=E).status_code == 404)
ok("cannot delete someone else's message", c.delete(f"{CH}/{gid}/messages/{msgs[1]['id']}", headers=B).status_code == 403)
ok("own message and manager delete", c.delete(f"{CH}/{gid}/messages/{msgs[0]['id']}", headers=B).status_code == 200 and c.delete(f"{CH}/{gid}/messages/{msgs[1]['id']}", headers=D).status_code == 200)
ok("empty message refused", c.post(f"{CH}/{gid}/messages", json={"text": ""}, headers=B).status_code == 422)
ok("general cannot be deleted, others can", c.delete(f"{CH}/{gid}", headers=A).status_code == 409 and c.delete(f"{CH}/{c.get(CH, headers=A).json()[1]['id']}", headers=A).status_code == 200)

# meetings
MT = f"/companies/{cid}/meetings"
body = {"title": "Weekly standup", "start": "2027-01-04T09:30", "minutes_long": 30, "place": "Boardroom", "link": "https://meet.example.com/abc", "agenda": "Updates"}
ok("bad time refused", c.post(MT, json={**body, "start": "monday"}, headers=B).status_code == 422)
ok("non-https link refused", c.post(MT, json={**body, "link": "javascript:alert(1)"}, headers=B).status_code == 422)
ok("invitee must be staff", c.post(MT, json={**body, "invitees": ["eve"]}, headers=B).status_code == 422)
m1 = c.post(MT, json=body, headers=B).json()["id"]
ok("everyone invited and told, organiser not", notes("ada", "Weekly standup") == 1 and notes("fay", "Weekly standup") == 1 and notes("bola", "Weekly standup") == 0)
m2 = c.post(MT, json={**body, "title": "Private chat", "invitees": ["fay"]}, headers=B).json()["id"]
ok("private meeting only for invitees, organiser and managers", sorted(x["title"] for x in c.get(MT, headers=F).json()) == ["Private chat", "Weekly standup"] and [x["title"] for x in c.get(MT, headers=D).json()].count("Private chat") == 1)
c.post(f"/companies/{cid}/invite", json={"username": "eve"}, headers=A)
G = reg("gus@x.com", "gus"); c.post(f"/companies/{cid}/invite", json={"username": "gus"}, headers=A); c.post(f"/companies/{cid}/respond", json={"accept": True}, headers=G)
ok("non-invited member gets 404", c.post(f"{MT}/{m2}/rsvp", json={"answer": "yes"}, headers=G).status_code == 404 and all(x["title"] != "Private chat" for x in c.get(MT, headers=G).json()))
ok("rsvp saved per person", c.post(f"{MT}/{m1}/rsvp", json={"answer": "yes"}, headers=F).status_code == 200 and c.post(f"{MT}/{m1}/rsvp", json={"answer": "maybe"}, headers=D).status_code == 200)
row = {x["title"]: x for x in c.get(MT, headers=F).json()}["Weekly standup"]
ok("rsvp shown", row["rsvp"] == {"fay": "yes", "dee": "maybe"} and row["my_rsvp"] == "yes" and row["by"] == "bola")
ok("bad rsvp refused", c.post(f"{MT}/{m1}/rsvp", json={"answer": "later"}, headers=F).status_code == 422)
ok("plain member cannot edit others' meetings", c.put(f"{MT}/{m1}", json=body, headers=F).status_code == 403)
n0 = notes("fay", "Meeting changed")
ok("organiser edits, invitees told when time changes", c.put(f"{MT}/{m1}", json={**body, "start": "2027-01-05T10:00"}, headers=B).status_code == 200 and notes("fay", "Meeting changed") == n0 + 1)
c.put(f"{MT}/{m1}", json={**body, "start": "2027-01-05T10:00", "agenda": "More"}, headers=B)
ok("no ping when only agenda changes", notes("fay", "Meeting changed") == n0 + 1)
ok("plain member cannot write minutes", c.put(f"{MT}/{m1}/minutes", json={"text": "notes here"}, headers=F).status_code == 403)
mins = {"text": "We agreed to start on Monday.", "actions": [{"text": "Order boots", "owner": "bola"}]}
ok("organiser writes minutes, invitees told", c.put(f"{MT}/{m1}/minutes", json=mins, headers=B).status_code == 200 and notes("fay", "Minutes are ready") == 1)
ok("editing minutes again does not re-notify", c.put(f"{MT}/{m1}/minutes", json={**mins, "text": "Updated notes"}, headers=D).status_code == 200 and notes("fay", "Minutes are ready") == 1)
held = {x["title"]: x for x in c.get(MT, headers=F).json()}["Weekly standup"]
ok("minutes and held status show", held["status"] == "held" and held["minutes"]["text"] == "Updated notes" and held["minutes"]["actions"][0]["owner"] == "bola")
ok("held meeting cannot be rescheduled", c.put(f"{MT}/{m1}", json=body, headers=B).status_code == 409)
ok("cancel a scheduled meeting tells people", c.delete(f"{MT}/{m2}", headers=B).status_code == 200 and notes("fay", "Meeting cancelled") == 1 and {x["title"]: x for x in c.get(MT, headers=B).json()}["Private chat"]["status"] == "cancelled")
ok("cancelled meeting takes no minutes", c.put(f"{MT}/{m2}/minutes", json={"text": "notes here"}, headers=B).status_code == 409)
ok("deleting a held meeting removes it", c.delete(f"{MT}/{m1}", headers=D).status_code == 200 and all(x["id"] != m1 for x in c.get(MT, headers=B).json()))
ok("outsider cannot list meetings", c.get(MT, headers=E).status_code == 404)
ok("account delete clears company comms", c.request("DELETE", "/me", json={"password": "password1"}, headers=A).status_code in (200, 204) and run(main.db.company_channels.count_documents({"company": main.ObjectId(cid)})) == 0 and run(main.db.meetings.count_documents({"company": main.ObjectId(cid)})) == 0)
