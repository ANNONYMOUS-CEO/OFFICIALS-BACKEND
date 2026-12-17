import os, sys, asyncio, subprocess
os.environ.update(SECRET_KEY="t"*32, MONGODB_URL="mongodb://x", FRONTEND_URL="https://s.example.com", CLOUDINARY_CLOUD_NAME="demo", CLOUDINARY_API_KEY="k", CLOUDINARY_API_SECRET="s")
import mongomock_motor, motor.motor_asyncio as m
m.AsyncIOMotorClient = mongomock_motor.AsyncMongoMockClient
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")); sys.argv=["x"]
import main
async def fake(path,data): return {"secure_url": f"https://res.cloudinary.com/demo/image/upload/v1/{data['public_id']}.jpg"}
main.cloud_post = fake
J="data:image/jpeg;base64,/9j/AA"
async def go():
    await main.db.users.insert_one({"username":"a","photo":J})
    await main.db.businesses.insert_one({"slug":"s1","logo":J,"items":[{"title":"x","photo":J},{"title":"y"}]})
    sys.argv=["x","--go"]
    src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "migrate_photos.py")).read().replace("import main\n","").replace("asyncio.run(run(\"--go\" in sys.argv))","")
    g={"main":main,"asyncio":asyncio,"hashlib":__import__("hashlib"),"sys":sys}; exec(src,g)
    await g["run"](True); await g["run"](True)
    u=await main.db.users.find_one({}); b=await main.db.businesses.find_one({})
    assert u["photo"].startswith("https://res.cloudinary.com/demo/") and b["logo"].startswith("https://") and b["items"][0]["photo"].startswith("https://") and "photo" not in b["items"][1]
    print("MIGRATION OK")
asyncio.run(go())
