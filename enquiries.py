"""Enquiries: someone without an account can write to a person or a shop and leave a phone number or email.
The owner sees them in an inbox with a safety warning. No anonymous chat is opened, so nobody can flood a conversation."""
import re
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator

import main as M

router = APIRouter()
WARNING = ("This person has no account on Officials. Be careful: do not pay before you have seen the work or met them, "
           "and never share your password or a code. Report anything that feels wrong.")


class EnquiryIn(BaseModel):
    to_user: str | None = Field(None, max_length=40)
    to_business: str | None = Field(None, max_length=40)
    name: str = Field(min_length=2, max_length=60)
    contact: str = Field(min_length=7, max_length=80)  # a phone number or an email
    text: str = Field(min_length=3, max_length=1000)
    website: str = Field("", max_length=100)  # hidden box: only robots fill it

    @model_validator(mode="after")
    def check(self):
        if bool(self.to_user) == bool(self.to_business):
            raise ValueError("Say who the message is for")
        c = self.contact.strip()
        if "@" in c:
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", c):
                raise ValueError("That email address does not look right")
        elif len(M.norm_phone(c)) < 10:
            raise ValueError("Give a phone number or an email so they can reach you")
        return self


@router.post("/enquiries", dependencies=[M.limit("enquiry", 8, 3600)])
async def send_enquiry(data: EnquiryIn):
    if data.website:  # a robot: pretend it worked
        return {"ok": True}
    if data.to_business:
        b = await M.db.businesses.find_one({"slug": data.to_business}, {"owner": 1, "name": 1})
        if not b:
            raise HTTPException(404, "No such page")
        owner, about = b["owner"], b["name"]
    else:
        u = await M.db.users.find_one({"username": data.to_user.lower()}, {"_id": 1, "profile.full_name": 1, "username": 1})
        if not u:
            raise HTTPException(404, "No such person")
        owner, about = u["_id"], (u.get("profile") or {}).get("full_name") or u["username"]
    await M.db.enquiries.insert_one({"owner": owner, "about": about, "name": data.name.strip(), "contact": data.contact.strip(),
                                     "text": data.text.strip(), "read": False, "created": datetime.now(timezone.utc)})
    await M.notify(owner, f"New enquiry from {data.name.strip()}", "/enquiries")
    return {"ok": True}


def _row(d):
    return {"id": str(d["_id"]), "about": d.get("about", ""), "name": d["name"], "contact": d["contact"], "text": d["text"],
            "read": bool(d.get("read")), "created": d["created"].isoformat(), "warning": WARNING}


@router.get("/me/enquiries")
async def my_enquiries(user=Depends(M.current_user)):
    rows = await M.db.enquiries.find({"owner": user["_id"]}).sort("_id", -1).limit(100).to_list(100)
    return {"items": [_row(d) for d in rows], "unread": sum(1 for d in rows if not d.get("read")), "warning": WARNING}


@router.post("/me/enquiries/{eid}/read")
async def read_enquiry(eid: str, user=Depends(M.current_user)):
    r = await M.db.enquiries.update_one({"_id": M.oid(eid), "owner": user["_id"]}, {"$set": {"read": True}})
    if not r.matched_count:
        raise HTTPException(404, "Not found")
    return {"ok": True}


@router.delete("/me/enquiries/{eid}")
async def delete_enquiry(eid: str, user=Depends(M.current_user)):
    r = await M.db.enquiries.delete_one({"_id": M.oid(eid), "owner": user["_id"]})
    if not r.deleted_count:
        raise HTTPException(404, "Not found")
    return {"ok": True}
