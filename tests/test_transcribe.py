import os, sys, base64
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com")
os.environ.pop("GEMINI_API_KEY", None); os.environ.pop("ANTHROPIC_API_KEY", None)
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import main, aiwrite
from fastapi.testclient import TestClient
main.app.router.on_startup.clear(); main._domain_cache["x.com"] = True
c = TestClient(main.app)
def ok(n, x): print(("PASS " if x else "FAIL ") + n); x or sys.exit(1)
r = c.post("/register", json={"email": "a@x.com", "username": "amaka", "password": "password1"}); A = {"Authorization": "Bearer " + r.json()["token"]}
IMG = "data:image/jpeg;base64," + base64.b64encode(b"x" * 400).decode()
ok("needs sign-in", c.post("/docs/transcribe", json={"image": IMG}).status_code in (401, 403))
ok("not a picture refused", c.post("/docs/transcribe", json={"image": "data:text/plain;base64," + "A" * 200}, headers=A).status_code == 422)
r = c.post("/docs/transcribe", json={"image": IMG}, headers=A); ok("no key: polite 503", r.status_code == 503 and "not switched on" in r.json()["detail"])
os.environ["GEMINI_API_KEY"] = "k"
seen = {}
async def fake(system, user, key, _retry=True, images=None, max_out=3000, as_json=False):
    seen.update(images=images, as_json=as_json, user=user)
    return '{"title":"Invoice","blocks":[{"t":"h","text":"INVOICE 2041","align":"center","size":"title","bold":true},{"t":"p","text":"Supply of cement","align":"weird","size":"tiny"},{"t":"p","runs":[{"text":"Dear "},{"text":"Sir","bold":true}],"align":"justify"},{"t":"li","items":["a","b"],"numbered":true},{"t":"table","rows":[["Item","Qty"],["Cement","20","extra"],["Sand"]]},{"t":"line"}]}'
aiwrite._gemini = fake
r = c.post("/docs/transcribe", json={"image": IMG}, headers=A); j = r.json()
ok("returns blocks", r.status_code == 200 and j["title"] == "Invoice" and [b["t"] for b in j["blocks"]] == ["h", "p", "p", "li", "table", "line"])
ok("table rows are made the same width", all(len(x) == 3 for x in j["blocks"][4]["rows"]))
ok("layout is kept: centre, title size, bold", j["blocks"][0]["align"] == "center" and j["blocks"][0]["size"] == "title" and j["blocks"][0]["bold"] is True)
ok("bad layout words fall back to safe ones", j["blocks"][1]["align"] == "left" and j["blocks"][1]["size"] == "normal")
ok("bold words inside a paragraph are kept", j["blocks"][2]["runs"][1]["bold"] is True and j["blocks"][2]["text"] == "Dear Sir")
ok("the picture goes to the model as an image", seen["images"][0][0] == "image/jpeg" and seen["as_json"])
r = c.post("/docs/transcribe", json={"image": IMG, "out_lang": "Hausa"}, headers=A); ok("language asked for is passed", "Hausa" in seen["user"])
async def plain(system, user, key, _retry=True, images=None, max_out=3000, as_json=False): return "line one\nline two"
aiwrite._gemini = plain
ok("plain answer kept as paragraphs", [b["text"] for b in c.post("/docs/transcribe", json={"image": IMG}, headers=A).json()["blocks"]] == ["line one", "line two"])
aiwrite.DAILY_PAGES = 3
ok("daily page limit (429)", c.post("/docs/transcribe", json={"image": IMG}, headers=A).status_code == 429)
aiwrite.DAILY_PAGES = 60
os.environ["GEMINI_API_KEY"] = "k"
async def ed(system, user, key, _retry=True, images=None, max_out=3000, as_json=False):
    seen["edit"] = user
    return '{"blocks":[{"t":"p","text":"Dear Mr Musa","align":"left"},{"t":"pagebreak"},{"t":"p","text":"Page two"}]}'
aiwrite._gemini = ed
r = c.post("/docs/edit-scan", json={"blocks": [{"t": "p", "text": "Dear Mr Bello"}, {"t": "pagebreak"}, {"t": "p", "text": "Page two"}], "instruction": "change Bello to Musa"}, headers=A)
ok("edit returns changed blocks with page breaks kept", r.status_code == 200 and [b["t"] for b in r.json()["blocks"]] == ["p", "pagebreak", "p"] and r.json()["blocks"][0]["text"] == "Dear Mr Musa")
ok("the instruction and the document reach the model", "change Bello to Musa" in seen["edit"] and "Mr Bello" in seen["edit"])
ok("empty document refused", c.post("/docs/edit-scan", json={"blocks": [], "instruction": "fix it"}, headers=A).status_code == 422)
print("ALL PASS")
