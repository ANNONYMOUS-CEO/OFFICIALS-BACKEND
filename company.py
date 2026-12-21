"""Company profile (Nigerian style) and document vault.

Profile = who the company is: overview, CAC number, leaders, services, projects, awards, clients, logo and cover.
          It can be made public at /c/{slug}. Admin or HR edit it.
Vault   = the company's papers (CAC, tax, pension, licences, insurance, contracts...) with expiry dates.
          Each paper is private (admin and HR), staff (all staff) or public (shown on the public page).
          Admin and HR get a notification when a paper is about to expire or has expired.
Imported by main.py at the very end.
"""
import re
from datetime import date, datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

import main as M

router = APIRouter()
SLUG = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,38})[a-z0-9]$")
MAX_DOCS = 100
MAX_FILE = 2_600_000          # characters of base64, about 1.9 MB
SOON_DAYS = 30
KINDS = ("cac_certificate", "cac_status_report", "memart", "tax_clearance", "tin", "vat", "pension", "itf", "nsitf", "bpp",
         "operating_licence", "insurance", "financial_statement", "award", "contract", "other")
SIZES = ("1-10", "11-50", "51-200", "201-500", "500+")
VIS = ("private", "staff", "public", "members", "partners")
MAGIC = (("data:image/jpeg;base64,", b"\xff\xd8\xff"), ("data:image/png;base64,", b"\x89PNG\r\n\x1a\n"), ("data:application/pdf;base64,", b"%PDF"))


def _file(v):
    if v is None:
        return v
    if len(v) > MAX_FILE:
        raise ValueError("That file is too big. Keep it under 1.8 MB")
    for prefix, magic in MAGIC:
        if v.startswith(prefix):
            return M.real_image(v, prefix, magic, "PDF, JPEG or PNG")
    raise ValueError("Upload a PDF, JPEG or PNG file")


def _img(v):
    if not v or v.startswith("https://"):
        return v
    if len(v) > 700_000:
        raise ValueError("That picture is too big")
    for prefix, magic in MAGIC[:2]:
        if v.startswith(prefix):
            return M.real_image(v, prefix, magic, "JPEG or PNG")
    raise ValueError("Use a JPEG or PNG picture")


def _day(v):
    if v in (None, ""):
        return None
    try:
        date.fromisoformat(v)
    except ValueError:
        raise ValueError("Use a date like 2026-12-31")
    return v


class Titled(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    text: str = Field("", max_length=600)


class Project(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    client: str = Field("", max_length=120)
    year: str = Field("", max_length=4)
    text: str = Field("", max_length=600)
    photo: str | None = Field(None, max_length=130_000)

    @field_validator("photo")
    @classmethod
    def _photo(cls, v):
        if not v or v.startswith("https://"):
            return v
        M.real_image(v, M.JPEG, b"\xff\xd8\xff", "JPEG")
        return v


class Leader(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    role: str = Field("", max_length=100)


class Profile(BaseModel):
    slug: str | None = Field(None, max_length=40)
    public: bool = False
    tagline: str = Field("", max_length=120)
    about: str = Field("", max_length=3000)
    mission: str = Field("", max_length=500)
    vision: str = Field("", max_length=500)
    founded: str = Field("", max_length=4)
    industry: str = Field("", max_length=80)
    size: str = ""
    rc_number: str = Field("", max_length=30)
    address: str = Field("", max_length=200)
    city: str = Field("", max_length=60)
    state: str = Field("", max_length=60)
    phone: str = Field("", max_length=40)
    email: str = Field("", max_length=120)
    website: str = Field("", max_length=120)
    leaders: list[Leader] = Field(default_factory=list, max_length=20)
    services: list[Titled] = Field(default_factory=list, max_length=30)
    projects: list[Project] = Field(default_factory=list, max_length=40)
    awards: list[Titled] = Field(default_factory=list, max_length=30)
    clients: list[str] = Field(default_factory=list, max_length=40)
    logo: str | None = None
    cover: str | None = None

    @field_validator("slug")
    @classmethod
    def _slug(cls, v):
        if v in (None, ""):
            return None
        v = v.lower()
        if not SLUG.match(v):
            raise ValueError("Use 3 to 40 letters, numbers or dashes for the page address")
        return v

    @field_validator("size")
    @classmethod
    def _size(cls, v):
        if v and v not in SIZES:
            raise ValueError("Pick a company size from the list")
        return v

    @field_validator("founded")
    @classmethod
    def _founded(cls, v):
        if v and not (v.isdigit() and 1800 <= int(v) <= 2100):
            raise ValueError("Use a year like 2019")
        return v

    @field_validator("clients")
    @classmethod
    def _clients(cls, v):
        return [x.strip()[:120] for x in v if x.strip()]

    @field_validator("logo", "cover")
    @classmethod
    def _pics(cls, v):
        return _img(v)


class DocIn(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    kind: str = "other"
    visibility: str = "private"
    number: str = Field("", max_length=60)
    issued: str | None = None
    expires: str | None = None
    file: str | None = None

    @field_validator("kind")
    @classmethod
    def _kind(cls, v):
        if v not in KINDS:
            raise ValueError("Pick a document type from the list")
        return v

    @field_validator("visibility")
    @classmethod
    def _vis(cls, v):
        if v not in VIS:
            raise ValueError("Pick who can see it")
        return v

    @field_validator("issued", "expires")
    @classmethod
    def _dates(cls, v):
        return _day(v)

    @field_validator("file")
    @classmethod
    def _files(cls, v):
        return _file(v)


def _state(expires):
    """(status, days_left) for an expiry date. status is none, ok, soon or expired."""
    if not expires:
        return "none", None
    left = (date.fromisoformat(expires) - datetime.now(timezone.utc).date()).days
    return ("expired" if left < 0 else "soon" if left <= SOON_DAYS else "ok"), left


def _doc_row(d):
    status, left = _state(d.get("expires"))
    return {"id": str(d["_id"]), "title": d["title"], "kind": d["kind"], "visibility": d["visibility"], "number": d.get("number", ""),
            "issued": d.get("issued"), "expires": d.get("expires"), "status": status, "days_left": left, "has_file": bool(d.get("file")),
            "file_type": (d.get("file") or "")[5:20].split(";")[0] if d.get("file") else None}


def _is_manager(c, user):
    return M.role_of(c, user) in ("admin", "hr")


async def _managers(c):
    ids = {c["owner"]} | {m["user"] for m in c["members"] if m["status"] == "active" and m.get("role") == "hr"}
    return list(ids)


async def _remind(c):
    """Tells admin and HR once when a paper comes within 30 days of expiring, and once when it has expired."""
    cid = str(c["_id"])
    async for d in M.db.company_docs.find({"company": c["_id"], "expires": {"$ne": None}}):
        status, left = _state(d["expires"])
        if status not in ("soon", "expired") or status in d.get("alerts", []):
            continue
        text = (f"{c['name']}: {d['title']} has expired" if status == "expired" else f"{c['name']}: {d['title']} expires in {left} day{'s' if left != 1 else ''}")
        for uid in await _managers(c):
            await M.notify(uid, text, f"/company/{cid}/profile")
        await M.db.company_docs.update_one({"_id": d["_id"]}, {"$addToSet": {"alerts": status}})


@router.get("/companies/{cid}/profile")
async def get_profile(cid: str, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    p = c.get("profile") or {}
    base = Profile().model_dump()
    return {**base, **{k: v for k, v in p.items() if k in base}, "name": c["name"], "verified": bool(c.get("verified")), "can_edit": _is_manager(c, user)}


@router.put("/companies/{cid}/profile")
async def save_profile(cid: str, data: Profile, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    if not _is_manager(c, user):
        raise HTTPException(403, "Only the company admin or HR can edit the profile")
    fields = data.model_dump()
    if fields["public"] and not fields["slug"]:
        raise HTTPException(422, "Choose a page address before making the profile public")
    if fields["slug"] and await M.db.companies.find_one({"profile.slug": fields["slug"], "_id": {"$ne": c["_id"]}}, {"_id": 1}):
        raise HTTPException(409, "That page address is taken. Try another")
    for k in ("logo", "cover"):
        if fields[k]:
            fields[k] = await M.store_image(fields[k], f"officials/companies/{cid}/{k}")
    for i, pr in enumerate(fields.get("projects") or []):
        if pr.get("photo"):
            pr["photo"] = await M.store_image(pr["photo"], f"officials/companies/{cid}/p{i}")
    await M.db.companies.update_one({"_id": c["_id"]}, {"$set": {"profile": fields}})
    return {"ok": True, "logo": fields["logo"], "cover": fields["cover"]}


# ---------- vault ----------
@router.get("/companies/{cid}/vault")
async def list_vault(cid: str, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    manager = _is_manager(c, user)
    if manager:
        await _remind(c)
    q = {"company": c["_id"]} if manager else {"company": c["_id"], "visibility": {"$in": ["staff", "public"]}}
    rows = [_doc_row(d) async for d in M.db.company_docs.find(q, {"file": 1, "title": 1, "kind": 1, "visibility": 1, "number": 1, "issued": 1, "expires": 1}).sort("created", -1)]
    return {"items": rows, "can_edit": manager}


@router.post("/companies/{cid}/vault")
async def add_doc(cid: str, data: DocIn, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    if not _is_manager(c, user):
        raise HTTPException(403, "Only the company admin or HR can add documents")
    if await M.db.company_docs.count_documents({"company": c["_id"]}) >= MAX_DOCS:
        raise HTTPException(409, f"A company can keep up to {MAX_DOCS} documents")
    M.limit(f"vault:{user['_id']}", 150, 3600)
    doc = {**data.model_dump(), "company": c["_id"], "by": user["username"], "created": datetime.now(timezone.utc), "alerts": []}
    res = await M.db.company_docs.insert_one(doc)
    await M.db.audit.insert_one({"user": user["_id"], "space": f"company:{cid}", "action": "vault_add", "detail": data.title[:80], "at": datetime.now(timezone.utc)})
    return {"id": str(res.inserted_id)}


async def _doc(c, did, user, need_manager=False):
    d = await M.db.company_docs.find_one({"_id": M.oid(did), "company": c["_id"]})
    if not d:
        raise HTTPException(404, "Document not found")
    manager = _is_manager(c, user)
    if (need_manager or d["visibility"] not in ("staff", "public")) and not manager:
        raise HTTPException(403, "You do not have access to this document")
    return d


@router.get("/companies/{cid}/vault/{did}")
async def open_doc(cid: str, did: str, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    d = await _doc(c, did, user)
    await M.db.audit.insert_one({"user": user["_id"], "space": f"company:{cid}", "action": "vault_open", "detail": d["title"][:80], "at": datetime.now(timezone.utc)})
    return {**_doc_row(d), "file": d.get("file")}


@router.put("/companies/{cid}/vault/{did}")
async def edit_doc(cid: str, did: str, data: DocIn, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    d = await _doc(c, did, user, need_manager=True)
    new = data.model_dump()
    if new["file"] is None:
        new.pop("file")            # no new file sent: keep the old one
    if new.get("expires") != d.get("expires"):
        new["alerts"] = []         # a renewed date can warn again
    await M.db.company_docs.update_one({"_id": d["_id"]}, {"$set": new})
    return {"ok": True}


@router.delete("/companies/{cid}/vault/{did}")
async def delete_doc(cid: str, did: str, user=Depends(M.current_user)):
    c = await M.member_company(cid, user)
    d = await _doc(c, did, user, need_manager=True)
    await M.db.company_docs.delete_one({"_id": d["_id"]})
    await M.db.audit.insert_one({"user": user["_id"], "space": f"company:{cid}", "action": "vault_delete", "detail": d["title"][:80], "at": datetime.now(timezone.utc)})
    return {"ok": True}


# ---------- public ----------
def _public_card(c):
    p = c.get("profile") or {}
    return {"slug": p["slug"], "name": c["name"], "tagline": p.get("tagline", ""), "industry": p.get("industry", ""), "city": p.get("city", ""),
            "state": p.get("state", ""), "logo": p.get("logo"), "verified": bool(c.get("verified"))}


@router.get("/c")
async def find_companies(q: str = Query("", max_length=60), city: str = Query("", max_length=60)):
    M.limit("cfind", 120, 60)
    f: dict = {"profile.public": True}
    if q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        f["$or"] = [{"name": rx}, {"profile.industry": rx}, {"profile.tagline": rx}]
    if city.strip():
        f["profile.city"] = {"$regex": re.escape(city.strip()), "$options": "i"}
    return [_public_card(c) async for c in M.db.companies.find(f).limit(30)]


@router.get("/c/{slug}")
async def public_company(slug: str):
    c = await M.db.companies.find_one({"profile.slug": slug.lower(), "profile.public": True})
    if not c:
        raise HTTPException(404, "Company page not found")
    p = c["profile"]
    docs = [_doc_row(d) async for d in M.db.company_docs.find({"company": c["_id"], "visibility": "public"}, {"file": 1, "title": 1, "kind": 1, "visibility": 1, "number": 1, "issued": 1, "expires": 1})]
    for d in docs:
        d.pop("days_left", None)
    b = await M.db.brands.find_one({"space": f"company:{c['_id']}"}) or {}
    look = {"primary": b.get("primary") or "#0f6b56", "secondary": b.get("secondary") or "#c99a2e", "font": b.get("font") or "DM Sans"}
    out = {**_public_card(c), "look": look, **{k: p.get(k) for k in ("about", "mission", "vision", "founded", "size", "rc_number", "address", "phone", "email", "website",
                                                          "leaders", "services", "projects", "awards", "clients", "cover")}, "documents": docs}
    out["projects"] = [{**pr, "photo": (pr["photo"] if str(pr["photo"]).startswith("https://") else f"/img/cp/{slug.lower()}/{n}") if pr.get("photo") else None}
                       for n, pr in enumerate(out["projects"] or [])]
    return out


@router.get("/c/{slug}/docs/{did}")
async def public_doc(slug: str, did: str):
    c = await M.db.companies.find_one({"profile.slug": slug.lower(), "profile.public": True}, {"_id": 1})
    d = c and await M.db.company_docs.find_one({"_id": M.oid(did), "company": c["_id"], "visibility": "public"})
    if not d:
        raise HTTPException(404, "Document not found")
    return {**_doc_row(d), "file": d.get("file")}
