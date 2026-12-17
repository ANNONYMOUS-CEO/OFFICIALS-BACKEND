"""Personal upgrades: portfolio and a private document vault.

Portfolio = pieces of work a person shows on their public page (title, short story, year, link, up to 3 pictures).
Vault     = the person's own papers (degree, certificates, reference letters, licences, CV copies) kept private,
            with optional expiry dates and one reminder before and after. Nothing here is shown to anyone else.
            Officials never asks for ID numbers: the vault holds files only.
Imported by main.py at the very end.
"""
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

import main as M
from company import _day, _file, _img, _state

router = APIRouter()
MAX_PORTFOLIO = 20
MAX_VAULT = 60
KINDS = ("degree", "certificate", "nysc", "reference_letter", "cv", "licence", "award", "other")


def now():
    return datetime.now(timezone.utc)


# ---------- portfolio ----------
class Piece(BaseModel):
    title: str = Field(min_length=2, max_length=100)
    text: str = Field("", max_length=800)
    year: str = Field("", max_length=4)
    link: str = Field("", max_length=300)
    images: list[str] = Field(default_factory=list, max_length=3)
    public: bool = True

    @field_validator("year")
    @classmethod
    def _y(cls, v):
        if v and not (v.isdigit() and 1950 <= int(v) <= 2100):
            raise ValueError("Use a year like 2024")
        return v

    @field_validator("link")
    @classmethod
    def _l(cls, v):
        if v and not re.match(r"^https://[^\s]+$", v):
            raise ValueError("A link must start with https://")
        return v

    @field_validator("images")
    @classmethod
    def _i(cls, v):
        return [_img(x) for x in v]


async def _keep_images(uid, pid, images):
    return [await M.store_image(img, f"officials/portfolio/{uid}/{pid}/{i}") for i, img in enumerate(images)]


def _out(p, owner=True):
    row = {"id": str(p["_id"]), "title": p["title"], "text": p["text"], "year": p["year"], "link": p["link"], "images": p["images"]}
    if owner:
        row["public"] = p["public"]
    return row


@router.get("/me/portfolio")
async def my_portfolio(user=Depends(M.current_user)):
    return [_out(p) async for p in M.db.portfolio.find({"user": user["_id"]}).sort("created", -1)]


@router.post("/me/portfolio", dependencies=[M.limit("portfolio", 60, 3600)])
async def add_piece(data: Piece, user=Depends(M.current_user)):
    if await M.db.portfolio.count_documents({"user": user["_id"]}) >= MAX_PORTFOLIO:
        raise HTTPException(409, f"You can show up to {MAX_PORTFOLIO} pieces")
    doc = {"user": user["_id"], **data.model_dump(exclude={"images"}), "images": [], "created": now()}
    res = await M.db.portfolio.insert_one(doc)
    imgs = await _keep_images(user["_id"], res.inserted_id, data.images)
    await M.db.portfolio.update_one({"_id": res.inserted_id}, {"$set": {"images": imgs}})
    return {"id": str(res.inserted_id)}


async def _mine(pid, user):
    p = await M.db.portfolio.find_one({"_id": M.oid(pid), "user": user["_id"]})
    if not p:
        raise HTTPException(404, "Piece not found")
    return p


@router.put("/me/portfolio/{pid}")
async def edit_piece(pid: str, data: Piece, user=Depends(M.current_user)):
    p = await _mine(pid, user)
    imgs = await _keep_images(user["_id"], p["_id"], data.images)
    await M.db.portfolio.update_one({"_id": p["_id"]}, {"$set": {**data.model_dump(exclude={"images"}), "images": imgs}})
    if len(p["images"]) > len(imgs):
        await M.drop_images([f"officials/portfolio/{user['_id']}/{p['_id']}/{i}" for i in range(len(imgs), len(p["images"]))])
    return {"ok": True}


@router.delete("/me/portfolio/{pid}")
async def delete_piece(pid: str, user=Depends(M.current_user)):
    p = await _mine(pid, user)
    await M.db.portfolio.delete_one({"_id": p["_id"]})
    await M.drop_images(prefix=f"officials/portfolio/{user['_id']}/{p['_id']}")
    return {"ok": True}


@router.get("/u/{username}/portfolio")
async def public_portfolio(username: str):
    u = await M.db.users.find_one({"username": username, "hidden": {"$ne": True}}, {"_id": 1})
    if not u:
        raise HTTPException(404, "No such page")
    return [_out(p, owner=False) async for p in M.db.portfolio.find({"user": u["_id"], "public": True}).sort("created", -1)]


# ---------- personal vault ----------
class DocIn(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    kind: str = "other"
    issued: str | None = None
    expires: str | None = None
    file: str | None = None

    @field_validator("kind")
    @classmethod
    def _k(cls, v):
        if v not in KINDS:
            raise ValueError("Pick a document type from the list")
        return v

    @field_validator("issued", "expires")
    @classmethod
    def _d(cls, v):
        return _day(v)

    @field_validator("file")
    @classmethod
    def _f(cls, v):
        return _file(v)


def _row(d):
    status, left = _state(d.get("expires"))
    return {"id": str(d["_id"]), "title": d["title"], "kind": d["kind"], "issued": d.get("issued"), "expires": d.get("expires"), "status": status, "days_left": left, "has_file": bool(d.get("file"))}


@router.get("/me/vault")
async def vault(user=Depends(M.current_user)):
    rows = []
    async for d in M.db.personal_docs.find({"user": user["_id"]}).sort("created", -1):
        rows.append(_row(d))
        status, left = _state(d.get("expires"))
        if status in ("soon", "expired") and status not in d.get("alerts", []):
            text = f"{d['title']} has expired" if status == "expired" else f"{d['title']} expires in {left} day{'s' if left != 1 else ''}"
            await M.notify(user["_id"], text, "/vault")
            await M.db.personal_docs.update_one({"_id": d["_id"]}, {"$addToSet": {"alerts": status}})
    return rows


@router.post("/me/vault", dependencies=[M.limit("pvault", 100, 3600)])
async def add_doc(data: DocIn, user=Depends(M.current_user)):
    if await M.db.personal_docs.count_documents({"user": user["_id"]}) >= MAX_VAULT:
        raise HTTPException(409, f"Your vault can keep up to {MAX_VAULT} documents")
    res = await M.db.personal_docs.insert_one({"user": user["_id"], **data.model_dump(), "created": now(), "alerts": []})
    return {"id": str(res.inserted_id)}


async def _doc(did, user):
    d = await M.db.personal_docs.find_one({"_id": M.oid(did), "user": user["_id"]})
    if not d:
        raise HTTPException(404, "Document not found")
    return d


@router.get("/me/vault/{did}")
async def open_doc(did: str, user=Depends(M.current_user)):
    d = await _doc(did, user)
    return {**_row(d), "file": d.get("file")}


@router.put("/me/vault/{did}")
async def edit_doc(did: str, data: DocIn, user=Depends(M.current_user)):
    d = await _doc(did, user)
    new = data.model_dump()
    if new["file"] is None:
        new.pop("file")
    if new.get("expires") != d.get("expires"):
        new["alerts"] = []
    await M.db.personal_docs.update_one({"_id": d["_id"]}, {"$set": new})
    return {"ok": True}


@router.delete("/me/vault/{did}")
async def delete_doc(did: str, user=Depends(M.current_user)):
    d = await _doc(did, user)
    await M.db.personal_docs.delete_one({"_id": d["_id"]})
    return {"ok": True}
