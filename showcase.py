"""Pictures for the feed cards of shops, services and companies: a cover, a round logo, and slides (gallery) to tap through."""
from fastapi import APIRouter, HTTPException, Query

import main as M
from docs import _serve

router = APIRouter()


def biz_cover(d):
    """(path, True) for the first shop item that has a picture, else the logo."""
    for n, it in enumerate(d.get("items") or []):
        if it.get("photo"):
            return (it["photo"] if str(it["photo"]).startswith("https://") else f"/img/bi/{d['slug']}/{n}?w=480"), True
    return (M.feed_image(d.get("logo"), f"/img/b/{d['slug']}", 480) if d.get("logo") else None), bool(d.get("logo"))


def company_images(c):
    """(cover path, logo path) for a company with a public page."""
    p = c.get("profile") or {}
    slug = p.get("slug")
    cover = (f"/img/c/{slug}/cover?w=480" if p.get("cover") else None) or (f"/img/c/{slug}/logo?w=480" if p.get("logo") else None)
    return cover, (f"/img/c/{slug}/logo?w=160" if p.get("logo") else None)


@router.get("/img/bi/{slug}/{n}")
async def shop_item_image(slug: str, n: int, w: int = Query(0, ge=0, le=1600)):
    d = await M.db.businesses.find_one({"slug": slug, "hidden": {"$ne": True}}, {"items": 1})
    items = (d or {}).get("items") or []
    return _serve(items[n].get("photo") if 0 <= n < len(items) else None, w)


@router.get("/img/c/{slug}/{which}")
async def company_image(slug: str, which: str, w: int = Query(0, ge=0, le=1600)):
    if which not in ("logo", "cover"):
        raise HTTPException(404, "No image")
    c = await M.db.companies.find_one({"profile.slug": slug.lower(), "profile.public": True}, {"profile": 1})
    return _serve(((c or {}).get("profile") or {}).get(which), w)


@router.get("/b/{slug}/gallery")
async def shop_gallery(slug: str):
    d = await M.db.businesses.find_one({"slug": slug, "hidden": {"$ne": True}}, {"items": 1, "logo": 1, "name": 1})
    if not d:
        raise HTTPException(404, "No such page")
    out = []
    for n, it in enumerate(d.get("items") or []):
        if it.get("photo"):
            out.append({"url": it["photo"] if str(it["photo"]).startswith("https://") else f"/img/bi/{slug}/{n}", "title": it.get("title", "")})
    if d.get("logo"):
        out.append({"url": f"/img/b/{slug}", "title": f"{d.get('name', '')} logo"})
    return {"items": out[:12]}


@router.get("/c/{slug}/gallery")
async def company_gallery(slug: str):
    c = await M.db.companies.find_one({"profile.slug": slug.lower(), "profile.public": True}, {"profile": 1, "name": 1})
    if not c:
        raise HTTPException(404, "Company page not found")
    p = c.get("profile") or {}
    out = []
    if p.get("cover"):
        out.append({"url": f"/img/c/{slug}/cover", "title": "Cover"})
    if p.get("logo"):
        out.append({"url": f"/img/c/{slug}/logo", "title": f"{c['name']} logo"})
    return {"items": out}
