"""Put clearly marked TEST data into the Officials database, and take it out again.

    PowerShell, inside the backend folder (once):   pip install pymongo bcrypt pillow
    $env:MONGODB_URL = "your Atlas connection string"      # you type the password yourself
    $env:DB_NAME     = "officials"
    python seed_test_data.py            # add the test users, pages and listings
    python seed_test_data.py --remove   # delete everything this script added, and what testers did to it

Every document it adds carries  seed: "officials-test"  so nothing real is ever touched. Pictures are simple
generated cards. The password for every test user is printed at the end (and listed in TEST_USERS.md).
"""
import base64
import io
import os
import sys
from datetime import datetime, timedelta, timezone

import bcrypt
from bson import ObjectId

TAG = "officials-test"
PASSWORD = "Test@12345"
NOW = datetime.now(timezone.utc)

CITIES = {  # approximate city centres
    "Abuja": ("FCT", 9.0765, 7.3986), "Lagos": ("Lagos", 6.5244, 3.3792), "Kano": ("Kano", 12.0022, 8.5919),
    "Port Harcourt": ("Rivers", 4.8156, 7.0498), "Kaduna": ("Kaduna", 10.5105, 7.4165), "Ibadan": ("Oyo", 7.3775, 3.9470),
    "Enugu": ("Enugu", 6.4584, 7.5464), "Lokoja": ("Kogi", 7.8023, 6.7333), "Jos": ("Plateau", 9.8965, 8.8583),
}
TINY = "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA="


def picture(text, color):
    """A small JPEG card with a label. Needs pillow; without it a plain one-pixel picture is used."""
    try:
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (480, 320), color)
        d = ImageDraw.Draw(im)
        d.rectangle([0, 230, 480, 320], fill=(0, 0, 0))
        d.text((16, 262), text[:40], fill=(255, 255, 255))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=70)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return "data:image/jpeg;base64," + TINY


def avatar(initials, color):
    try:
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (240, 240), color)
        ImageDraw.Draw(im).text((100, 110), initials, fill=(255, 255, 255))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=70)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return "data:image/jpeg;base64," + TINY


PEOPLE = [  # username, full name, account type, headline, skills, city, bio, cv on, jobs
    ("adaobi", "Ada Obi", "individual", "Graphic designer and brand identity specialist", "Photoshop, Illustrator, Branding, Logo design", "Abuja", "Six years designing brands for restaurants and startups in Abuja.", True,
     [("Senior Designer", "Pixel House", "2021-2025", "Led brand projects for 30 clients"), ("Designer", "Studio Nine", "2019-2021", "Flyers, logos, social media")]),
    ("ibrahimdev", "Ibrahim Musa", "individual", "Full-stack software developer", "Python, React, FastAPI, MongoDB", "Kano", "I build web and mobile apps for small businesses.", True,
     [("Software Developer", "Kano Tech", "2022-2025", "APIs and dashboards")]),
    ("chiomaacc", "Chioma Eze", "individual", "Accountant (ICAN)", "Bookkeeping, Tax filing, Excel, Payroll", "Lagos", "Chartered accountant helping SMEs with books and tax.", True,
     [("Accountant", "Lagos Traders Ltd", "2018-2025", "Month-end close and VAT returns")]),
    ("tundefix", "Tunde Bakare", "individual", "Plumber, comes to your house", "Plumbing, Pipe fitting, Water heaters", "Abuja", "Fast and tidy plumbing work across Abuja.", False, []),
    ("musamech", "Musa Danjuma", "individual", "Mobile mechanic", "Engine repair, Diagnostics, Brakes", "Kaduna", "I come to you with my tools and scanner.", False, []),
    ("graceclinic", "Grace Okon", "individual", "Licensed therapist", "Counselling, Family therapy", "Port Harcourt", "Sessions in my office or online.", True,
     [("Therapist", "Calm Minds Clinic", "2019-2025", "Individual and couples sessions")]),
    ("bellohr", "Bello Hassan", "individual", "HR manager looking for talent", "Recruitment, Interviews", "Abuja", "Employer account for testing CV viewing.", False, []),
    ("mamafoods", "Funke Adebayo", "business", "Owner, Mama Funke Foods", "", "Lagos", "Foodstuff supplier.", False, []),
    ("techhubng", "Emeka Nwosu", "business", "Owner, TechHub Abuja", "", "Abuja", "Phones, laptops and accessories.", False, []),
    ("cleanpro", "Halima Yusuf", "business", "Owner, CleanPro Services", "", "Abuja", "Home and office cleaning.", False, []),
    ("acmeowner", "Segun Alabi", "company", "Managing director, Acme Works Ltd", "", "Lagos", "Company owner for testing company spaces.", False, []),
    ("staffamina", "Amina Sule", "individual", "Office administrator", "Admin, Filing", "Lagos", "Staff member at Acme Works.", False, []),
    ("staffpeter", "Peter Okoye", "individual", "Site engineer", "Civil works, Safety", "Lagos", "Staff member at Acme Works.", False, []),
    ("officialsadmin", "Officials Admin", "individual", "Platform administrator (test)", "Moderation", "Abuja", "Admin account for testing reports and moderation.", False, []),
    ("chefnaomi", "Naomi Gyang", "individual", "Caterer, baker and cook", "Baking, Catering, Cooking, Food safety", "Jos", "Ten years in hotel kitchens and events. Cakes, small chops and full event catering.", True,
     [("Head Baker", "Hill View Resort", "2020-2025", "Daily bread and pastries for 80 guests"), ("Cook", "Station Kitchen", "2016-2020", "Lunch service and events")]),
    ("hrmonday", "Monday Akwayi", "individual", "Human resource officer and lecturer", "HR management, Recruitment, Lecturing, ICT", "Abuja", "HR and administration, with a teaching background.", True,
     [("HR Officer", "Greater Kpaduma University", "2023-2026", "Staff records, recruitment and interviews"), ("Lecturer", "College of Health Technology", "2016-2022", "Taught English and computer studies")]),
    ("teachjoy", "Joy Bako", "individual", "Early-years teacher and records officer", "Child care, Lesson planning, Filing, Record keeping", "Kaduna", "Patient and organised, with home-tutoring and records experience.", True,
     [("Home Tutor", "Private families", "2022-2025", "Homework support for primary pupils"), ("Storekeeper", "Corner Store", "2021-2022", "Stock and sales records")]),
    ("driverlawal", "Lawal Garba", "individual", "Professional driver", "Driving, Vehicle checks, Route planning, Navigation", "Abuja", "Clean licence, 8 years driving staff and executives.", True,
     [("Executive Driver", "Maitama Holdings", "2019-2025", "Daily executive transport and vehicle upkeep")]),
    ("tailorbisi", "Bisi Ogunleye", "individual", "Fashion designer and tailor", "Sewing, Pattern making, Fashion design, Embroidery", "Ibadan", "Custom outfits for weddings and offices.", True,
     [("Fashion Designer", "Bisi Couture", "2017-2025", "Bridal and office wear")]),
    ("salesfatima", "Fatima Bello", "individual", "Sales executive", "Sales, Customer service, Negotiation, MS Office", "Kano", "Sales and customer care, retail and wholesale.", True,
     [("Sales Executive", "Arewa Distributors", "2020-2025", "Grew accounts by 40 percent")]),
]

# Real photo links (nothing is stored in the database, only the address). Portraits come from randomuser.me, a free
# placeholder-portrait service for test data; shop and product pictures come from loremflickr.com, which serves
# keyword-matched Flickr photos. Set SEED_PHOTOS=generated to use plain generated pictures instead (no internet needed).
PORTRAITS = {
    "adaobi": "women/44", "ibrahimdev": "men/32", "chiomaacc": "women/65", "tundefix": "men/45", "musamech": "men/52",
    "graceclinic": "women/68", "bellohr": "men/75", "mamafoods": "women/79", "techhubng": "men/22", "cleanpro": "women/26",
    "acmeowner": "men/61", "staffamina": "women/33", "staffpeter": "men/17", "officialsadmin": "men/86",
    "chefnaomi": "women/12", "hrmonday": "men/41", "teachjoy": "women/57", "driverlawal": "men/68", "tailorbisi": "women/90",
    "salesfatima": "women/21",
}
SHOP_PHOTOS = {"mama-funke-foods": "market,vegetables", "techhub-abuja": "electronics,shop", "cleanpro-services": "cleaning,office"}
LISTING_KEYS = ["rice,grain", "beans", "laptop", "charger", "cleaning,office", "plumber,pipes", "mechanic,car", "counseling,therapy", "graphic,design", "coding,computer"]


def real_photos():
    return os.environ.get("SEED_PHOTOS", "").lower() != "generated"


def portrait(username, name, i):
    if real_photos() and username in PORTRAITS:
        return f"https://randomuser.me/api/portraits/{PORTRAITS[username]}.jpg"
    return avatar("".join(w[0] for w in name.split()[:2]), COLORS[i % len(COLORS)])


def shop_photo(slug, name, j):
    if real_photos() and slug in SHOP_PHOTOS:
        return f"https://loremflickr.com/640/480/{SHOP_PHOTOS[slug]}?lock={30 + j}"
    return avatar(name[:2].upper(), COLORS[(j + 2) % len(COLORS)])


def item_photo(slug, title, n, j):
    """The first three things a shop sells get a picture, so the shop card and its slides have something to show."""
    if n > 2:
        return None
    if real_photos() and slug in SHOP_PHOTOS:
        return f"https://loremflickr.com/640/480/{SHOP_PHOTOS[slug]}?lock={70 + j * 5 + n}"
    return picture(title, COLORS[(j + n) % len(COLORS)])


def listing_photos(k, title, col):
    if real_photos():
        key = LISTING_KEYS[k % len(LISTING_KEYS)]
        return [f"https://loremflickr.com/800/600/{key}?lock={10 + k}", f"https://loremflickr.com/800/600/{key}?lock={50 + k}"]
    return [picture(title, COLORS[col]), picture(title + " 2", COLORS[(col + 1) % len(COLORS)])]

COLORS = [(15, 107, 86), (201, 154, 46), (60, 90, 160), (160, 60, 90), (90, 60, 160), (40, 130, 150)]


def build():
    """Returns {collection: [documents]} without touching any database."""
    out = {k: [] for k in ("users", "businesses", "listings", "companies", "cv_files", "listing_comments", "jobs", "user_docs", "portfolio")}
    hashed = bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt())
    ids = {}
    for i, (u, name, kind, head, skills, city, bio, cv, jobs) in enumerate(PEOPLE):
        st, lat, lng = CITIES[city]
        uid = ids[u] = ObjectId()
        out["users"].append({
            "_id": uid, "seed": TAG, "email": f"{u}.test@example.com", "username": u, "password": hashed, "account_type": kind, "email_verified": True,
            "photo": portrait(u, name, i),
            "profile": {"full_name": name, "headline": head, "bio": bio, "skills": skills, "location": f"{city}, {st}", "phone": f"0803000{1000 + i}",
                        "show_phone": True, "show_location": True, "listed": cv},
            "cv": {"experience": [{"role": r, "company": c, "period": p, "details": d} for r, c, p, d in jobs],
                   "education": [{"school": "University of " + city, "qualification": "B.Sc.", "period": "2012-2016"}] if jobs else []},
            "cv_public": cv, "base": {"state": st, "city": city, "street": "", "lat": round(lat, 3), "lng": round(lng, 3)},
            "views": 5 + i * 3, "likes": i % 4})
        if cv:  # the CV as a picture, and a certificate for some, so the feed card and slides have something to show
            import cvimage
            exp = [{"role": r, "company": c, "period": p, "details": d} for r, c, p, d in jobs]
            edu = [{"school": "University of " + city, "qualification": "B.Sc.", "period": "2012-2016"}] if jobs else []
            out["user_docs"].append({"_id": ObjectId(), "seed": TAG, "owner": uid, "kind": "cv", "title": "My CV", "created": datetime.now(timezone.utc),
                                     "image": cvimage.render_cv(name, head, bio, skills, exp, edu, city, f"0803000{1000 + i}")})
            if i % 2 == 0:
                out["user_docs"].append({"_id": ObjectId(), "seed": TAG, "owner": uid, "kind": "certificate", "title": "Certificate", "created": datetime.now(timezone.utc),
                                         "image": cvimage.render_certificate(name)})
    for u, titles in (("tundefix", ("Bathroom pipe fitting", "Kitchen water heater")), ("musamech", ("Engine rebuild", "Brake service")), ("adaobi", ("Restaurant brand identity", "Startup logo set")),
                      ("ibrahimdev", ("Delivery tracking app",)), ("teachjoy", ("Home tutoring plan",))):
        for k, t in enumerate(titles):
            out["portfolio"].append({"_id": ObjectId(), "seed": TAG, "user": ids[u], "title": t, "text": "A recent job.", "year": "2025", "link": "", "public": True,
                                     "images": [picture(t, COLORS[(len(t) + k) % len(COLORS)])], "created": NOW - timedelta(days=k + 1)})
    biz = [  # slug, owner, name, category, offer, modes, city, text, items
        ("mama-funke-foods", "mamafoods", "Mama Funke Foods", "Foodstuff", "products", [], "Lagos", "Rice, beans, garri and more, delivered across Lagos.", ["Rice 50kg", "Beans 25kg", "Garri 10kg"]),
        ("techhub-abuja", "techhubng", "TechHub Abuja", "Electronics", "products", [], "Abuja", "Phones, laptops and accessories with warranty.", ["Laptop", "Phone", "Charger"]),
        ("cleanpro-services", "cleanpro", "CleanPro Services", "Cleaning", "services", ["walk_in", "comes_to_you"], "Abuja", "Home and office cleaning by trained staff.", ["Office cleaning", "Home deep clean"]),
    ]
    for j, (slug, owner, name, cat, offer, modes, city, text, items) in enumerate(biz):
        st, lat, lng = CITIES[city]
        out["businesses"].append({
            "_id": ObjectId(), "seed": TAG, "owner": ids[owner], "slug": slug, "name": name, "category": cat, "description": text, "city": city, "state": st,
            "address": f"{10 + j} Test Street, {city}", "phone": f"0805000{2000 + j}", "whatsapp": f"23480500{20000 + j}", "email": None, "website": None,
            "instagram": slug.replace("-", ""), "facebook": "", "tiktok": "", "x": "", "logo": shop_photo(slug, name, j),
            "items": [{"title": t, "price": "NGN " + str(5000 * (n + 1)), "description": "", "photo": item_photo(slug, t, n, j)} for n, t in enumerate(items)],
            "offer": offer, "service_modes": modes, "location": {"type": "Point", "coordinates": [round(lng + 0.01 * j, 4), round(lat + 0.01 * j, 4)]},
            "views": 20 + j, "likes": j, "verified": j == 0})
    L = [  # owner, business slug, type, title, price, category, modes, city, text, color
        ("mamafoods", "mama-funke-foods", "product", "Rice 50kg bag (local)", "NGN 85,000", "Foodstuff", [], "Lagos", "Clean stone-free local rice. Delivery within Lagos.", 0),
        ("mamafoods", "mama-funke-foods", "product", "Brown beans 25kg", "NGN 48,000", "Foodstuff", [], "Lagos", "Fresh brown beans, bulk discounts available.", 1),
        ("techhubng", "techhub-abuja", "product", "Used laptop, 8GB RAM", "NGN 210,000", "Electronics", [], "Abuja", "Tested and cleaned, 3 months warranty.", 2),
        ("techhubng", "techhub-abuja", "product", "Phone charger 65W", "NGN 12,000", "Electronics", [], "Abuja", "Fast charger, original.", 3),
        ("cleanpro", "cleanpro-services", "service", "Office cleaning, per visit", "from NGN 25,000", "Cleaning", ["walk_in", "comes_to_you"], "Abuja", "Weekly or one-off cleaning of offices up to 200 sqm.", 4),
        ("tundefix", None, "service", "Plumber, I come to your house", "from NGN 5,000", "Plumbing", ["comes_to_you"], "Abuja", "Leaks, blocked drains, tap and heater installation.", 5),
        ("musamech", None, "service", "Mobile mechanic, I come to you", "from NGN 8,000", "Mechanic", ["comes_to_you"], "Kaduna", "Diagnostics and repairs at your location.", 0),
        ("graceclinic", None, "service", "Counselling session, 1 hour", "NGN 20,000", "Therapy", ["walk_in", "online"], "Port Harcourt", "In my office or by video call.", 1),
        ("adaobi", None, "service", "Logo and brand identity design", "from NGN 60,000", "Design", ["online"], "Abuja", "Logo, colours, business cards and social media kit.", 2),
        ("ibrahimdev", None, "service", "Website or mobile app development", "Quote on request", "Software", ["online"], "Kano", "Websites, shops and apps built end to end.", 3),
    ]
    for k, (owner, slug, typ, title, price, cat, modes, city, text, col) in enumerate(L):
        st, lat, lng = CITIES[city]
        out["listings"].append({
            "_id": ObjectId(), "seed": TAG, "owner": ids[owner], "by": owner, "business": slug, "status": "active", "type": typ, "title": title, "price": price,
            "description": text, "category": cat, "photos": listing_photos(k, title, col), "modes": modes,
            "city": city, "state": st, "location": {"type": "Point", "coordinates": [round(lng + 0.02 * k, 4), round(lat - 0.01 * k, 4)]},
            "likes": k % 3, "views": 10 + k, "comments": 0, "created": NOW - timedelta(hours=k * 5)})
    for t, d, c, typ, pay in [("Driver needed", "Drive our delivery van around Abuja on weekdays. Clean licence required.", "Abuja", "full-time", "NGN 120,000 monthly"),
                              ("Shop assistant", "Serve customers and keep the stock book up to date.", "Abuja", "full-time", "NGN 90,000 monthly"),
                              ("Event caterer (weekends)", "Cook and serve at weddings and parties.", "Jos", "part-time", "NGN 15,000 per event")]:
        out["jobs"].append({"_id": ObjectId(), "seed": TAG, "owner": ids["bellohr"], "company": None, "title": t, "description": d, "city": c,
                            "state": CITIES[c][0], "type": typ, "pay": pay, "company_name": "Bello Hassan", "company_verified": False, "page": "/u/bellohr",
                            "status": "open", "views": 3, "created": NOW - timedelta(hours=7)})
    cid = ObjectId()
    def co_profile(slug, tagline, industry, city, size, founded):
        st = CITIES[city][0]
        return {"slug": slug, "public": True, "tagline": tagline, "about": tagline + ". A test company on Officials.", "industry": industry, "city": city, "state": st,
                "size": size, "founded": founded, "logo": avatar(slug[:2].upper(), COLORS[len(slug) % len(COLORS)]), "cover": picture(slug.replace("-", " ").title(), COLORS[(len(slug) + 2) % len(COLORS)]),
                "projects": [{"title": t, "client": c, "year": "2024", "text": "Completed on time.", "photo": picture(t, COLORS[(len(slug) + k) % len(COLORS)])} for k, (t, c) in enumerate((("Head office fit-out", "First Bank"), ("Warehouse expansion", "Dangote")))]}
    for slug, name, owner, tag, ind, city, size, yr in (
            ("brightpath-logistics", "BrightPath Logistics Ltd", "techhubng", "Reliable delivery across northern Nigeria", "Logistics", "Kano", "11-50", "2016"),
            ("greenfield-agro", "Greenfield Agro Ltd", "mamafoods", "Farm produce from field to market", "Agriculture", "Kaduna", "51-200", "2012")):
        out["companies"].append({"_id": ObjectId(), "seed": TAG, "name": name, "owner": ids[owner], "stamp": None,
                                 "members": [{"user": ids[owner], "username": owner, "status": "active"}], "profile": co_profile(slug, tag, ind, city, size, yr)})
    out["companies"].append({"_id": cid, "seed": TAG, "name": "Acme Works Ltd", "owner": ids["acmeowner"], "stamp": None,
                             "profile": co_profile("acme-works", "Engineering and facilities services for businesses", "Engineering", "Abuja", "11-50", "2018"), "members": [
        {"user": ids["acmeowner"], "username": "acmeowner", "status": "active"},
        {"user": ids["staffamina"], "username": "staffamina", "status": "active"},
        {"user": ids["staffpeter"], "username": "staffpeter", "status": "active"}]})
    return out


SEEDED = ("users", "businesses", "listings", "companies")


def connect():
    url = os.environ.get("MONGODB_URL")
    if os.environ.get("SEED_USE_MOCK"):
        import mongomock
        return mongomock.MongoClient()["officials"]
    if not url:
        sys.exit("Set MONGODB_URL first (see the top of this file).")
    from pymongo import MongoClient
    return MongoClient(url)[os.environ.get("DB_NAME", "officials")]


def add(db, quiet=False):
    if db.users.count_documents({"seed": TAG}):
        if quiet:
            return None
        sys.exit("Test data is already there. Run with --remove first if you want a fresh set.")
    docs = build()
    for coll, rows in docs.items():
        if rows:
            db[coll].insert_many(rows)
    return docs


def refresh_photos(db):
    """Test data that is already there keeps its likes and views; only the pictures are brought up to date."""
    docs = build()
    for u in docs["users"]:
        db.users.update_one({"username": u["username"], "seed": TAG}, {"$set": {"photo": u["photo"]}})
    for b in docs["businesses"]:
        db.businesses.update_one({"slug": b["slug"], "seed": TAG}, {"$set": {"logo": b["logo"]}})
    for l in docs["listings"]:
        db.listings.update_one({"title": l["title"], "seed": TAG}, {"$set": {"photos": l["photos"]}})
    for b in docs["businesses"]:
        db.businesses.update_one({"slug": b["slug"], "seed": TAG}, {"$set": {"items": b["items"]}})
    real_u = {u["username"]: u["_id"] for u in db.users.find({"seed": TAG}, {"username": 1})}
    fresh = {u["_id"]: u["username"] for u in docs["users"]}
    for p in docs.get("portfolio", []):
        row = real_u.get(fresh.get(p["user"]))
        if row and not db.portfolio.count_documents({"user": row, "title": p["title"], "seed": TAG}):
            db.portfolio.insert_one({**p, "user": row})
    for c in docs["companies"]:
        if not db.companies.count_documents({"name": c["name"], "seed": TAG}):
            real = {u["username"]: u["_id"] for u in db.users.find({"seed": TAG}, {"username": 1})}
            mem = [{**m, "user": real[m["username"]]} for m in c["members"] if m.get("username") in real]
            if mem:
                db.companies.insert_one({**c, "members": mem, "owner": mem[0]["user"]})
        else:
            db.companies.update_one({"name": c["name"], "seed": TAG}, {"$set": {"profile": c["profile"]}})
    uid = {u["username"]: db.users.find_one({"username": u["username"], "seed": TAG}, {"_id": 1}) for u in docs["users"]}
    old = {u["_id"]: u["username"] for u in docs["users"]}
    for d in docs.get("user_docs", []):
        name = old.get(d["owner"])
        row = uid.get(name)
        if row and not db.user_docs.count_documents({"owner": row["_id"], "kind": d["kind"], "seed": TAG}):
            db.user_docs.insert_one({**d, "owner": row["_id"]})


def remove(db):
    uids = [u["_id"] for u in db.users.find({"seed": TAG}, {"_id": 1})]
    slugs = [b["slug"] for b in db.businesses.find({"seed": TAG}, {"slug": 1})]
    lids = [l["_id"] for l in db.listings.find({"$or": [{"seed": TAG}, {"owner": {"$in": uids}}]}, {"_id": 1})]
    cids = [c["_id"] for c in db.companies.find({"$or": [{"seed": TAG}, {"owner": {"$in": uids}}]}, {"_id": 1})]
    conv = [c["_id"] for c in db.conversations.find({"members": {"$in": uids}}, {"_id": 1})]
    jobs = [j["_id"] for j in db.jobs.find({"$or": [{"company": {"$in": cids}}, {"owner": {"$in": uids}}]}, {"_id": 1})]
    n = {}

    def kill(coll, flt):
        if coll in db.list_collection_names():
            n[coll] = n.get(coll, 0) + db[coll].delete_many(flt).deleted_count
    kill("listing_comments", {"$or": [{"listing": {"$in": lids}}, {"user": {"$in": uids}}]})
    kill("likes", {"$or": [{"user": {"$in": uids}}, {"kind": "listing", "ref": {"$in": [str(x) for x in lids]}}, {"kind": "business", "ref": {"$in": slugs}}, {"kind": "person", "ref": {"$in": [u["username"] for u in db.users.find({"_id": {"$in": uids}}, {"username": 1})]}}]})
    kill("saves", {"$or": [{"user": {"$in": uids}}, {"kind": "listing", "ref": {"$in": [str(x) for x in lids]}}, {"kind": "business", "ref": {"$in": slugs}}]})
    kill("messages", {"conv": {"$in": conv}})
    kill("conversations", {"_id": {"$in": conv}})
    kill("cv_events", {"$or": [{"owner": {"$in": uids}}, {"viewer": {"$in": uids}}]})
    kill("cv_files", {"_id": {"$in": uids}})
    kill("user_docs", {"owner": {"$in": uids}})
    kill("notifications", {"user": {"$in": uids}})
    kill("devices", {"user": {"$in": uids}})
    kill("reviews", {"$or": [{"slug": {"$in": slugs}}, {"user": {"$in": uids}}]})
    kill("requests", {"$or": [{"slug": {"$in": slugs}}, {"customer": {"$in": uids}}]})
    kill("follows", {"$or": [{"slug": {"$in": slugs}}, {"user": {"$in": uids}}]})
    kill("reports", {"$or": [{"by": {"$in": uids}}, {"kind": "b", "ref": {"$in": slugs}}]})
    kill("applications", {"$or": [{"applicant": {"$in": uids}}, {"job": {"$in": jobs}}]})
    kill("jobs", {"$or": [{"company": {"$in": cids}}, {"owner": {"$in": uids}}]})
    for coll in ("company_staff", "company_docs", "company_links", "company_posts", "company_channels", "channel_msgs", "meetings", "id_cards", "company_letters"):
        kill(coll, {"company": {"$in": cids}})
    kill("company_links", {"user": {"$in": uids}})
    kill("company_staff", {"user": {"$in": uids}})
    for coll in ("personal_docs", "portfolio", "letters", "audit", "resets", "verifications", "trust_requests", "calls"):
        flt = {"$or": [{"caller": {"$in": uids}}, {"callee": {"$in": uids}}]} if coll == "calls" else {"$or": [{"user": {"$in": uids}}, {"owner": {"$in": uids}}]}
        kill(coll, flt)
    kill("designs", {"space": {"$regex": "^(personal:(" + "|".join(str(u) for u in uids) + ")|business:(" + "|".join(slugs) + "))"}} if uids else {"_id": None})
    for coll in SEEDED:
        flt = {"seed": TAG} if coll != "listings" else {"_id": {"$in": lids}}
        kill(coll, flt)
    kill("users", {"_id": {"$in": uids}})
    return n


def run_from_env():
    """Used by the server at start-up. SEED_TEST_DATA=1 adds the test data (once), SEED_TEST_DATA=remove deletes it.
    Never raises: a problem here must not stop the app from starting."""
    mode = (os.environ.get("SEED_TEST_DATA") or "").strip().lower()
    if mode not in ("1", "true", "yes", "add", "remove"):
        return "off"
    try:
        db = connect()
        if mode == "remove":
            n = remove(db)
            return "test data removed: " + (", ".join(f"{v} {k}" for k, v in sorted(n.items())) or "nothing was there")
        docs = add(db, quiet=True)
        if docs is None:
            refresh_photos(db)
        return "test data already present (pictures refreshed)" if docs is None else "test data added: " + ", ".join(f"{len(v)} {k}" for k, v in docs.items() if v)
    except BaseException as e:  # noqa: BLE001 - includes SystemExit from connect()
        return f"test data step skipped: {e}"


if __name__ == "__main__":
    db = connect()
    print("Database:", db.name)
    if "--remove" in sys.argv:
        for k, v in sorted(remove(db).items()):
            print(f"  removed {v:3d} from {k}")
        print("Done. All test data is gone.")
    else:
        docs = add(db)
        print("Added: " + ", ".join(f"{len(v)} {k}" for k, v in docs.items() if v))
        print(f"\nEvery test user signs in with the email shown in TEST_USERS.md and the password  {PASSWORD}")
