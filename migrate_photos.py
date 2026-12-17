"""One-off: moves photos already saved in the database into Cloudinary.
Run once, from this folder, with the same environment variables as the server
(MONGODB_URL, DB_NAME, SECRET_KEY, FRONTEND_URL and the CLOUDINARY_* ones):

    python migrate_photos.py            # shows what it would move
    python migrate_photos.py --go       # does it

Safe to run again: anything already moved is skipped."""
import asyncio
import hashlib
import sys

import main


async def run(go: bool):
    if not main.cloud_conf():
        sys.exit("Cloudinary is not set up (CLOUDINARY_CLOUD_NAME / _API_KEY / _API_SECRET).")
    todo = moved = 0
    async for u in main.db.users.find({"photo": {"$regex": "^data:"}}, {"photo": 1}):
        todo += 1
        if go:
            url = await main.store_image(u["photo"], f"officials/u/{u['_id']}")
            await main.db.users.update_one({"_id": u["_id"]}, {"$set": {"photo": url}}); moved += 1
    async for b in main.db.businesses.find({"$or": [{"logo": {"$regex": "^data:"}},
                                                    {"items.photo": {"$regex": "^data:"}}]}):
        todo += 1
        if go:
            if (b.get("logo") or "").startswith("data:"):
                b["logo"] = await main.store_image(b["logo"], f"officials/b/{b['slug']}/logo")
            for it in b.get("items", []):
                if (it.get("photo") or "").startswith("data:"):
                    it["photo"] = await main.store_image(
                        it["photo"], f"officials/b/{b['slug']}/i{hashlib.sha1(it['photo'].encode()).hexdigest()[:16]}")
            await main.db.businesses.update_one({"_id": b["_id"]}, {"$set": {"logo": b.get("logo"), "items": b.get("items", [])}})
            moved += 1
    print(f"{todo} record(s) with photos in the database.", f"Moved {moved}." if go else "Run with --go to move them.")


asyncio.run(run("--go" in sys.argv))
