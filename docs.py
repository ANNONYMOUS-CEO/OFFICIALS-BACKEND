"""A person's documents shown as pictures (JPEG): the CV, certificates, letters and anything else.
They appear as slides on the feed card and on the person's page, and can be zoomed. Pictures are public only while the CV is switched on."""
import base64
import io
import re
from datetime import datetime, timedelta, timezone

import jwt
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field

import cvimage
import main as M

router = APIRouter()
KINDS = ("cv", "certificate", "letter", "other")
MAX_DOCS = 12
ORDER = {k: i for i, k in enumerate(KINDS)}


class DocIn(BaseModel):
    kind: str = Field("other", pattern="^(cv|certificate|letter|other)$")
    title: str = Field("", max_length=60)
    data: str = Field(max_length=900_000)


def _sorted(rows):
    return sorted(rows, key=lambda d: (ORDER.get(d.get("kind"), 9), d["_id"]))


def _item(d, owner_token=""):
    q = f"?t={owner_token}" if owner_token else ""
    return {"id": str(d["_id"]), "kind": d.get("kind", "other"), "title": d.get("title", ""),
            "url": f"/img/d/{d['_id']}{q}", "thumb": f"/img/d/{d['_id']}?w=480" + (f"&t={owner_token}" if owner_token else "")}


async def docs_for(user_ids):
    """{user_id: [docs in display order]} for the feed, in one query."""
    out = {}
    async for d in M.db.user_docs.find({"owner": {"$in": list(user_ids)}}):
        out.setdefault(d["owner"], []).append(d)
    return {k: _sorted(v) for k, v in out.items()}


def cover_path(user, docs):
    """The picture shown big on the feed card: the CV picture, else another document, else the older single JPG CV, else None."""
    if docs:
        return f"/img/d/{docs[0]['_id']}?w=480"
    if user.get("cv_has_jpg"):
        return f"/img/cv/{user['username']}?w=480"
    return None


@router.get("/me/docs")
async def my_docs(user=Depends(M.current_user)):
    rows = _sorted([d async for d in M.db.user_docs.find({"owner": user["_id"]})])
    now = datetime.now(timezone.utc)
    tok = jwt.encode({"sub": str(user["_id"]), "pv": 1, "exp": now + timedelta(hours=2)}, M.SECRET, "HS256")  # only for previewing my own pictures
    return {"items": [_item(d, tok) for d in rows], "max": MAX_DOCS, "cv_on": bool(user.get("cv_public"))}


@router.post("/me/docs", dependencies=[M.limit("adddoc", 40, 3600)])
async def add_doc(data: DocIn, user=Depends(M.current_user)):
    try:
        M.real_image(data.data, M.JPEG, b"\xff\xd8\xff", "JPEG")
    except ValueError as e:
        raise HTTPException(422, str(e))
    if await M.db.user_docs.count_documents({"owner": user["_id"]}) >= MAX_DOCS:
        raise HTTPException(409, f"You can keep up to {MAX_DOCS} documents. Remove one first")
    did = ObjectId()
    stored = await M.store_image(data.data, f"officials/d/{did}")
    await M.db.user_docs.insert_one({"_id": did, "owner": user["_id"], "kind": data.kind, "title": data.title.strip() or data.kind.capitalize(),
                                     "image": stored, "created": datetime.now(timezone.utc)})
    return {"id": str(did)}


@router.post("/me/docs/from-profile", dependencies=[M.limit("makecv", 10, 3600)])
async def cv_from_profile(user=Depends(M.current_user)):
    p, cv = user.get("profile", {}), user.get("cv") or {}
    if not p.get("full_name"):
        raise HTTPException(422, "Add your name and headline to your profile first")
    if await M.db.user_docs.count_documents({"owner": user["_id"]}) >= MAX_DOCS:
        raise HTTPException(409, f"You can keep up to {MAX_DOCS} documents. Remove one first")
    img = cvimage.render_cv(p.get("full_name"), p.get("headline", ""), p.get("bio", ""), p.get("skills", ""), cv.get("experience", []), cv.get("education", []),
                            (user.get("base") or {}).get("city") or (p.get("location") if p.get("show_location") else ""), p.get("phone") if p.get("show_phone") else "")
    did = ObjectId()
    stored = await M.store_image(img, f"officials/d/{did}")
    await M.db.user_docs.insert_one({"_id": did, "owner": user["_id"], "kind": "cv", "title": "My CV", "image": stored, "created": datetime.now(timezone.utc)})
    return {"id": str(did)}


@router.delete("/me/docs/{did}")
async def delete_doc(did: str, user=Depends(M.current_user)):
    d = await M.db.user_docs.find_one_and_delete({"_id": M.oid(did), "owner": user["_id"]})
    if not d:
        raise HTTPException(404, "Not found")
    await M.drop_images([f"officials/d/{did}"])
    return {"ok": True}


@router.get("/people/{username}/docs")
async def public_docs(username: str):
    u = await M.db.users.find_one({"username": username.lower()}, {"cv_public": 1, "cv_has_jpg": 1, "username": 1})
    if not u or not u.get("cv_public"):
        return {"items": []}
    rows = _sorted([d async for d in M.db.user_docs.find({"owner": u["_id"]})])
    items = [_item(d) for d in rows]
    if u.get("cv_has_jpg") and not any(i["kind"] == "cv" for i in items):
        items.insert(0, {"id": "cv", "kind": "cv", "title": "CV", "url": f"/img/cv/{u['username']}", "thumb": f"/img/cv/{u['username']}?w=480"})
    return {"items": items}


def _resize(data_url, w):
    from PIL import Image
    raw = base64.b64decode(data_url.split(",", 1)[1])
    im = Image.open(io.BytesIO(raw)).convert("RGB")
    if im.width > w:
        im = im.resize((w, max(1, round(im.height * w / im.width))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=78, optimize=True)
    return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "public, max-age=300"})


def _serve(stored, w):
    if not stored:
        raise HTTPException(404, "No image")
    if stored.startswith("https://"):
        url = stored.replace("/image/upload/", f"/image/upload/w_{w},c_limit,f_auto,q_auto/", 1) if w else stored
        return RedirectResponse(url, status_code=302, headers={"Cache-Control": "public, max-age=300"})
    if w:
        try:
            return _resize(stored, w)
        except Exception:
            raise HTTPException(404, "No image")
    return M.image_response(stored)


def _is_owner(token, owner_id):
    try:
        c = jwt.decode(token, M.SECRET, algorithms=["HS256"]) if token else {}
        return bool(c.get("pv")) and c.get("sub") == str(owner_id)
    except Exception:
        return False


@router.get("/img/d/{did}")
async def doc_image(did: str, w: int = Query(0, ge=0, le=1600), t: str = Query("", max_length=600)):
    try:
        d = await M.db.user_docs.find_one({"_id": M.oid(did)})
    except HTTPException:
        raise HTTPException(404, "No image")
    if not d:
        raise HTTPException(404, "No image")
    o = await M.db.users.find_one({"_id": d["owner"]}, {"cv_public": 1})
    if not (o and o.get("cv_public")) and not _is_owner(t, d["owner"]):
        raise HTTPException(404, "No image")
    return _serve(d.get("image"), w)


@router.get("/img/cv/{username}")
async def old_cv_image(username: str, w: int = Query(0, ge=0, le=1600)):
    u = await M.db.users.find_one({"username": username.lower()}, {"cv_public": 1, "cv_has_jpg": 1})
    if not u or not u.get("cv_public") or not u.get("cv_has_jpg"):
        raise HTTPException(404, "No image")
    f = await M.db.cv_files.find_one({"_id": u["_id"]}, {"jpg": 1})
    return _serve((f or {}).get("jpg"), w)
