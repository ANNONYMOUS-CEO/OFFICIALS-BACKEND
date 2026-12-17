"""Studio: brand kit and saved designs, per space (personal, business:{slug} or company:{cid}).

Brand kit  = how the space looks and the details that fill {{fields}} in templates (name, address, colours, logo).
Designs    = pages made in the editor, saved as JSON so they can be reopened and changed.
Access     = a person for their own space, the owner of a business, admin or HR of a company (PIN rules apply).
Imported by main.py at the very end.
"""
import hashlib
import json
import re
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

import main as M

router = APIRouter()
MAX_DESIGNS = 40
MAX_PAGES = 20
MAX_JSON = 4_000_000       # characters across all pages of one design
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
FONTS = ("DM Sans", "Fraunces", "Georgia", "Arial", "Times New Roman", "Courier New")


async def space_access(space_id: str, user):
    """Checks this person may use the space's studio, and gives back what the space is."""
    if space_id == "personal":
        return {"kind": "personal"}
    kind, _, ref = space_id.partition(":")
    if kind == "business" and ref:
        from spaces import business_gate
        business_gate(user, ref)
        if not await M.db.businesses.find_one({"slug": ref, "owner": user["_id"]}, {"_id": 1}):
            raise HTTPException(404, "You do not have that account")
        return {"kind": "business", "slug": ref}
    if kind == "company" and ref:
        c = await M.member_company(ref, user)       # also applies the company PIN rules
        if M.role_of(c, user) not in ("admin", "hr"):
            raise HTTPException(403, "Only the company admin or HR can use the company studio")
        return {"kind": "company", "company": c}
    raise HTTPException(404, "You do not have that account")


def scope(space_id: str, user) -> str:
    """Personal spaces belong to one person, so their data is stored under that person's id."""
    return f"personal:{user['_id']}" if space_id == "personal" else space_id


# ---------- brand kit ----------
class Brand(BaseModel):
    name: str = Field("", max_length=100)
    tagline: str = Field("", max_length=120)
    address: str = Field("", max_length=200)
    phone: str = Field("", max_length=40)
    email: str = Field("", max_length=120)
    website: str = Field("", max_length=120)
    reg_no: str = Field("", max_length=30)
    primary: str = "#0f6b56"
    secondary: str = "#c99a2e"
    font: str = "DM Sans"
    logo: str | None = Field(None, max_length=700_000)

    @field_validator("primary", "secondary")
    @classmethod
    def _hex(cls, v):
        if not HEX.match(v):
            raise ValueError("Use a colour like #0f6b56")
        return v

    @field_validator("font")
    @classmethod
    def _font(cls, v):
        if v not in FONTS:
            raise ValueError("Choose one of the listed fonts")
        return v

    @field_validator("logo")
    @classmethod
    def _logo(cls, v):
        if not v or M.is_our_url(v):
            return v
        if v.startswith("https://"):
            raise ValueError("Upload the logo as a JPEG or PNG file")
        if v.startswith(M.JPEG):
            return M.real_image(v, M.JPEG, b"\xff\xd8\xff", "JPEG")
        return M.real_image(v, "data:image/png;base64,", b"\x89PNG\r\n\x1a\n", "PNG")


DEFAULT_BRAND = Brand().model_dump()


@router.get("/brand/{space_id}")
async def get_brand(space_id: str, user=Depends(M.current_user)):
    await space_access(space_id, user)
    doc = await M.db.brands.find_one({"space": scope(space_id, user)})
    return {**DEFAULT_BRAND, **{k: v for k, v in (doc or {}).items() if k in DEFAULT_BRAND}}


@router.put("/brand/{space_id}")
async def save_brand(space_id: str, data: Brand, user=Depends(M.current_user)):
    await space_access(space_id, user)
    fields = data.model_dump()
    fields["logo"] = await M.store_image(fields["logo"], f"officials/brand/{hashlib.sha1(scope(space_id, user).encode()).hexdigest()[:16]}") if fields["logo"] else None
    await M.db.brands.update_one({"space": scope(space_id, user)}, {"$set": {**fields, "updated": datetime.now(timezone.utc)}}, upsert=True)
    return {"ok": True, "logo": fields["logo"]}


# ---------- designs ----------
class DesignIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    size: str = Field(max_length=20)                      # a key such as a4, card, id
    w: int = Field(ge=100, le=4000)
    h: int = Field(ge=100, le=4000)
    pages: list[str] = Field(min_length=1, max_length=MAX_PAGES)   # one Fabric JSON string per page
    thumb: str | None = Field(None, max_length=60_000)

    @field_validator("pages")
    @classmethod
    def _pages(cls, v):
        if sum(len(p) for p in v) > MAX_JSON:
            raise ValueError("This design is too big. Remove some images or pages.")
        for p in v:
            try:
                if not isinstance(json.loads(p), dict):
                    raise ValueError
            except ValueError:
                raise ValueError("A page of this design is damaged")
        return v

    @field_validator("thumb")
    @classmethod
    def _thumb(cls, v):
        if v and not v.startswith("data:image/jpeg;base64,"):
            raise ValueError("Preview must be a JPEG")
        return v


def _out(d, full=False):
    row = {"id": str(d["_id"]), "name": d["name"], "size": d["size"], "w": d["w"], "h": d["h"], "pages_count": d.get("n", 1),
           "thumb": d.get("thumb"), "updated": d["updated"].isoformat()}
    if full:
        row["pages"] = d["pages"]
    return row


@router.get("/designs")
async def list_designs(space: str, user=Depends(M.current_user)):
    await space_access(space, user)
    rows = M.db.designs.find({"space": scope(space, user)}, {"pages": 0}).sort("updated", -1).limit(MAX_DESIGNS)
    return [_out(d) async for d in rows]


@router.post("/designs", dependencies=[M.limit("design-save", 120, 3600)])
async def create_design(space: str, data: DesignIn, user=Depends(M.current_user)):
    await space_access(space, user)
    sc = scope(space, user)
    if await M.db.designs.count_documents({"space": sc}) >= MAX_DESIGNS:
        raise HTTPException(409, f"You can keep up to {MAX_DESIGNS} designs. Delete one first.")
    res = await M.db.designs.insert_one({**data.model_dump(), "n": len(data.pages), "space": sc, "owner": user["_id"], "updated": datetime.now(timezone.utc)})
    return {"id": str(res.inserted_id)}


async def _owned(did: str, user):
    d = await M.db.designs.find_one({"_id": M.oid(did)})
    if not d:
        raise HTTPException(404, "Design not found")
    if d["space"].startswith("personal:"):
        if d["space"] != scope("personal", user):
            raise HTTPException(404, "Design not found")
        await space_access("personal", user)
    else:
        await space_access(d["space"], user)
    return d


@router.get("/designs/{did}")
async def get_design(did: str, user=Depends(M.current_user)):
    d = await _owned(did, user)
    return {**_out(d, full=True), "space": "personal" if d["space"].startswith("personal:") else d["space"]}


@router.put("/designs/{did}", dependencies=[M.limit("design-save", 120, 3600)])
async def save_design(did: str, data: DesignIn, user=Depends(M.current_user)):
    d = await _owned(did, user)
    await M.db.designs.update_one({"_id": d["_id"]}, {"$set": {**data.model_dump(), "n": len(data.pages), "updated": datetime.now(timezone.utc)}})
    return {"ok": True}


@router.delete("/designs/{did}")
async def delete_design(did: str, user=Depends(M.current_user)):
    d = await _owned(did, user)
    await M.db.designs.delete_one({"_id": d["_id"]})
    return {"ok": True}
