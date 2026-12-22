"""My files in the cloud: a person's documents and copied pictures kept on their account, so they can open them on any device after logging in.
Free for now (a small allowance per person). When paid space starts, a user can be given a bigger allowance with the field `cloud_mb` on their user record."""
import gzip
import os
import re
from datetime import datetime, timezone

from bson.binary import Binary
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import main as M

router = APIRouter()
FREE_MB = int(os.getenv("CLOUD_FREE_MB", "50"))
MAX_ITEM = 12 * 1024 * 1024  # one file, after packing
KINDS = ("doc", "clip")
ID = re.compile(r"^[A-Za-z0-9_-]{4,40}$")


class In(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    data: str = Field(min_length=2, max_length=30_000_000)


def _quota(user) -> int:
    return int(user.get("cloud_mb") or FREE_MB) * 1024 * 1024


def _check(kind: str, fid: str):
    if kind not in KINDS or not ID.match(fid):
        raise HTTPException(422, "That file name is not valid")


@router.get("/cloud/files")
async def cloud_list(user=Depends(M.current_user)):
    rows = await M.db.cloudfiles.find({"user": user["_id"]}, {"data": 0}).sort("updated", -1).to_list(2000)
    used = sum(r.get("size", 0) for r in rows)
    return {"items": [{"kind": r["kind"], "id": r["fid"], "name": r["name"], "updated": r["updated"], "size": r.get("size", 0)} for r in rows], "used": used, "quota": _quota(user)}


@router.put("/cloud/files/{kind}/{fid}")
async def cloud_put(kind: str, fid: str, body: In, user=Depends(M.current_user)):
    _check(kind, fid)
    packed = gzip.compress(body.data.encode("utf-8"), 6)
    if len(packed) > MAX_ITEM:
        raise HTTPException(413, "This file is too big to keep in the cloud. Remove some big pictures from it.")
    old = await M.db.cloudfiles.find_one({"user": user["_id"], "kind": kind, "fid": fid}, {"size": 1})
    rows = await M.db.cloudfiles.find({"user": user["_id"]}, {"size": 1}).to_list(5000)
    used = sum(r.get("size", 0) for r in rows) - (old.get("size", 0) if old else 0)
    if used + len(packed) > _quota(user):
        raise HTTPException(413, "Your free cloud space is full. Delete some files, or ask for more space when it is available.")
    now = datetime.now(timezone.utc).isoformat()
    await M.db.cloudfiles.update_one({"user": user["_id"], "kind": kind, "fid": fid}, {"$set": {"name": body.name, "data": Binary(packed), "size": len(packed), "updated": now}}, upsert=True)
    return {"ok": True, "updated": now, "size": len(packed), "used": used + len(packed), "quota": _quota(user)}


@router.get("/cloud/files/{kind}/{fid}")
async def cloud_get(kind: str, fid: str, user=Depends(M.current_user)):
    _check(kind, fid)
    r = await M.db.cloudfiles.find_one({"user": user["_id"], "kind": kind, "fid": fid})
    if not r:
        raise HTTPException(404, "That file is not in your cloud")
    return {"id": fid, "kind": kind, "name": r["name"], "updated": r["updated"], "data": gzip.decompress(bytes(r["data"])).decode("utf-8")}


@router.delete("/cloud/files/{kind}/{fid}")
async def cloud_del(kind: str, fid: str, user=Depends(M.current_user)):
    _check(kind, fid)
    await M.db.cloudfiles.delete_one({"user": user["_id"], "kind": kind, "fid": fid})
    return {"ok": True}
