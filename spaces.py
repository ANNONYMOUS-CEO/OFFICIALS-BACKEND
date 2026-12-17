"""Spaces: one login, many accounts.

A person has one login. What they can open is a list of spaces, worked out from what they own or belong to:
  personal           everyone
  business:{slug}    each business page they own
  company:{cid}      each company they are an active member of (shown as "Company" for admins, "Staff" for others)
  member:{cid}, partner:{cid}   each company that invited them as a member or partner and they accepted (see links.py)

Each space can hold its own display details (how that company or the public sees them) and an optional PIN.
A PIN-protected space needs an unlock token (header X-Space-Token) for sensitive actions. Companies can require
a PIN from all their staff. Imported by main.py at the very end, so everything from main is already defined.
"""
import re
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import main as M

router = APIRouter()
UNLOCK_HOURS = 12


# ---------- finding the spaces a person holds ----------
async def user_spaces(user) -> list[dict]:
    pins = user.get("space_pins") or {}
    details = user.get("space_details") or {}
    p = user.get("profile", {})
    out = [{"id": "personal", "kind": "personal", "label": p.get("full_name") or user["username"],
            "sub": "Personal", "has_pin": False, "pin_required": False, "details": details.get("personal", {})}]
    async for b in M.db.businesses.find({"owner": user["_id"]}, {"slug": 1, "name": 1}).limit(10):
        sid = f"business:{b['slug']}"
        out.append({"id": sid, "kind": "business", "label": b["name"], "sub": "Business", "slug": b["slug"],
                    "has_pin": sid in pins, "pin_required": False, "details": details.get(sid, {})})
    async for c in M.db.companies.find({"members": {"$elemMatch": {"user": user["_id"], "status": "active"}}}).limit(20):
        sid = f"company:{c['_id']}"
        role = M.role_of(c, user)
        admin = role == "admin"
        out.append({"id": sid, "kind": "company" if admin else "staff", "label": c["name"],
                    "sub": "Company admin" if admin else f"Staff ({role})", "company_id": str(c["_id"]), "role": role,
                    "has_pin": sid in pins, "pin_required": bool(c.get("require_pin")), "details": details.get(sid, {})})
    async for l in M.db.company_links.find({"user": user["_id"], "status": "active"}).limit(20):
        sid = f"{l['type']}:{l['company']}"
        out.append({"id": sid, "kind": l["type"], "label": l.get("company_name", ""), "sub": ("Member" if l["type"] == "member" else "Partner") + (f" {l['number']}" if l.get("number") else ""),
                    "link_id": str(l["_id"]), "company_id": str(l["company"]), "has_pin": False, "pin_required": False, "no_pin": True, "details": details.get(sid, {})})
    return out


async def find_space(user, space_id: str) -> dict:
    for s in await user_spaces(user):
        if s["id"] == space_id:
            return s
    raise HTTPException(404, "You do not have that account")


async def audit(user, action: str, space: str):
    try:
        await M.db.audit.insert_one({"user": user["_id"], "action": action, "space": space, "at": datetime.now(timezone.utc)})
    except Exception:
        pass  # a log failure must never block the person


# ---------- PIN checks used by the rest of the app ----------
def _unlocked(user, space_id: str) -> bool:
    raw = user.get("_space_token")
    if not raw:
        return False
    try:
        claims = jwt.decode(raw, M.SECRET, algorithms=["HS256"])
    except Exception:
        return False
    return (claims.get("kind") == "space" and claims.get("sub") == str(user["_id"])
            and claims.get("space") == space_id and claims.get("iat", 0) >= user.get("pw_changed", 0))


def company_gate(company, user):
    sid = f"company:{company['_id']}"
    has_pin = sid in (user.get("space_pins") or {})
    if company.get("require_pin") and not has_pin:
        raise HTTPException(403, "This company requires a PIN. Set yours under Switch account.")
    if has_pin and not _unlocked(user, sid):
        raise HTTPException(403, "Enter your PIN to open this account.")


def business_gate(user, slug: str):
    sid = f"business:{slug}"
    if sid in (user.get("space_pins") or {}) and not _unlocked(user, sid):
        raise HTTPException(403, "Enter your PIN to open this account.")


# ---------- routes ----------
@router.get("/spaces")
async def list_spaces(user=Depends(M.current_user)):
    return {"spaces": await user_spaces(user), "default": "personal"}


class Details(BaseModel):
    display_name: str = Field("", max_length=80)
    title: str = Field("", max_length=80)
    phone: str = Field("", max_length=30)
    email: str = Field("", max_length=120)
    bio: str = Field("", max_length=500)


@router.put("/spaces/{space_id}/details")
async def save_details(space_id: str, data: Details, user=Depends(M.current_user)):
    await find_space(user, space_id)
    await M.db.users.update_one({"_id": user["_id"]}, {"$set": {f"space_details.{_key(space_id)}": data.model_dump()}})
    return {"ok": True}


def _key(space_id: str) -> str:
    # Mongo field names must not contain dots; our ids use ":" only, which is fine, but keep a guard.
    if "." in space_id or "$" in space_id:
        raise HTTPException(404, "You do not have that account")
    return space_id


class PinIn(BaseModel):
    pin: str = Field(pattern=r"^\d{4,8}$")
    password: str = Field(max_length=72)


class PasswordOnly(BaseModel):
    password: str = Field(max_length=72)


class Unlock(BaseModel):
    pin: str = Field(max_length=8)


def _check_password(user, password: str):
    if not bcrypt.checkpw(password.encode()[:72], user["password"]):
        raise HTTPException(403, "That password is not right")


@router.put("/spaces/{space_id}/pin", dependencies=[M.limit("space-pin", 10, 3600)])
async def set_pin(space_id: str, data: PinIn, user=Depends(M.current_user)):
    s = await find_space(user, space_id)
    if s["kind"] == "personal":
        raise HTTPException(400, "Your personal account uses the app lock instead of a PIN")
    if s.get("no_pin"):
        raise HTTPException(400, "Member and partner accounts do not use a PIN")
    _check_password(user, data.password)
    hashed = bcrypt.hashpw(data.pin.encode(), bcrypt.gensalt())
    await M.db.users.update_one({"_id": user["_id"]}, {"$set": {f"space_pins.{_key(space_id)}": hashed}})
    await audit(user, "pin_set", space_id)
    return {"ok": True}


@router.delete("/spaces/{space_id}/pin", dependencies=[M.limit("space-pin", 10, 3600)])
async def remove_pin(space_id: str, data: PasswordOnly, user=Depends(M.current_user)):
    s = await find_space(user, space_id)
    _check_password(user, data.password)
    if s["pin_required"]:
        raise HTTPException(409, "This company requires a PIN, so it cannot be removed")
    await M.db.users.update_one({"_id": user["_id"]}, {"$unset": {f"space_pins.{_key(space_id)}": ""}})
    await audit(user, "pin_removed", space_id)
    return {"ok": True}


@router.post("/spaces/{space_id}/unlock", dependencies=[M.limit("space-unlock", 10, 300)])
async def unlock(space_id: str, data: Unlock, user=Depends(M.current_user)):
    await find_space(user, space_id)
    stored = (user.get("space_pins") or {}).get(space_id)
    if not stored:
        return {"space_token": None, "pin": False}  # nothing to unlock
    if not bcrypt.checkpw(data.pin.encode(), stored):
        await audit(user, "unlock_failed", space_id)
        raise HTTPException(403, "Wrong PIN")
    now = datetime.now(timezone.utc)
    claims = {"kind": "space", "sub": str(user["_id"]), "space": space_id, "iat": int(now.timestamp()),
              "exp": now + timedelta(hours=UNLOCK_HOURS)}
    await audit(user, "unlocked", space_id)
    return {"space_token": jwt.encode(claims, M.SECRET, "HS256"), "pin": True, "hours": UNLOCK_HOURS}


class Policy(BaseModel):
    require_pin: bool


@router.put("/companies/{cid}/pin-policy")
async def pin_policy(cid: str, data: Policy, user=Depends(M.current_user)):
    """Only the company admin. Turning it on means staff must set a PIN before opening the company."""
    result = await M.db.companies.update_one({"_id": M.oid(cid), "owner": user["_id"]}, {"$set": {"require_pin": data.require_pin}})
    if not result.matched_count:
        raise HTTPException(404, "Company not found")
    await audit(user, "pin_policy_on" if data.require_pin else "pin_policy_off", f"company:{cid}")
    return {"ok": True}


@router.get("/spaces/activity")
async def recent_activity(user=Depends(M.current_user)):
    rows = M.db.audit.find({"user": user["_id"]}).sort("at", -1).limit(30)
    return [{"action": r["action"], "space": r["space"], "at": r["at"].isoformat()} async for r in rows]
