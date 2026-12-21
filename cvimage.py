"""Draws a CV (and a simple certificate) as a JPEG picture, so a person without a designed CV still has one to show on the feed."""
import base64
import io

from PIL import Image, ImageDraw, ImageFont

W, H = 720, 1018  # A4 proportions
INK, MUTED, GREEN, GOLD, LINE = (24, 38, 34), (100, 115, 110), (15, 107, 86), (201, 154, 46), (220, 228, 224)


def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def _wrap(d, text, font, width):
    lines, line = [], ""
    for word in str(text).split():
        t = (line + " " + word).strip()
        if d.textlength(t, font=font) <= width:
            line = t
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def _data_url(img):
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=82, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def render_cv(name, headline="", bio="", skills="", experience=(), education=(), location="", phone=""):
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 170], fill=GREEN)
    d.rectangle([0, 170, W, 178], fill=GOLD)
    d.text((40, 38), (name or "Your name")[:34], font=_font(40), fill="white")
    y = 92
    for ln in _wrap(d, headline, _font(20), W - 80)[:2]:
        d.text((40, y), ln, font=_font(20), fill=(225, 240, 235)); y += 26
    contact = "   ".join(x for x in (location, phone) if x)
    if contact:
        d.text((40, 144), contact[:70], font=_font(15), fill=(200, 225, 215))
    y = 205

    def heading(t):
        nonlocal y
        d.text((40, y), t.upper(), font=_font(16), fill=GREEN)
        d.line([40, y + 24, W - 40, y + 24], fill=LINE, width=2)
        y += 38

    if bio:
        heading("Profile")
        for ln in _wrap(d, bio, _font(17), W - 80)[:5]:
            d.text((40, y), ln, font=_font(17), fill=INK); y += 24
        y += 14
    sk = [s.strip() for s in str(skills).split(",") if s.strip()][:10]
    if sk:
        heading("Skills")
        x = 40
        for s in sk:
            w = d.textlength(s, font=_font(15)) + 26
            if x + w > W - 40:
                x, y = 40, y + 38
            d.rounded_rectangle([x, y, x + w, y + 30], radius=15, fill=(232, 244, 239))
            d.text((x + 13, y + 6), s, font=_font(15), fill=GREEN)
            x += w + 8
        y += 52
    if experience:
        heading("Experience")
        for e in list(experience)[:4]:
            d.text((40, y), f"{e.get('role', '')}", font=_font(18), fill=INK)
            per = e.get("period", "")
            d.text((W - 40 - d.textlength(per, font=_font(15)), y + 3), per, font=_font(15), fill=MUTED)
            y += 26
            d.text((40, y), e.get("company", ""), font=_font(16), fill=GREEN); y += 22
            for ln in _wrap(d, e.get("details", ""), _font(15), W - 80)[:2]:
                d.text((40, y), ln, font=_font(15), fill=MUTED); y += 20
            y += 14
    if education:
        heading("Education")
        for e in list(education)[:3]:
            d.text((40, y), f"{e.get('qualification', '')}, {e.get('school', '')}"[:62], font=_font(17), fill=INK)
            per = e.get("period", "")
            d.text((W - 40 - d.textlength(per, font=_font(15)), y + 3), per, font=_font(15), fill=MUTED)
            y += 30
    return _data_url(img)


def render_certificate(person, title="Certificate of Achievement", issuer="Officials Test Academy"):
    img = Image.new("RGB", (W, int(W * 0.72)), (253, 251, 245))
    d = ImageDraw.Draw(img)
    h = img.size[1]
    d.rectangle([14, 14, W - 14, h - 14], outline=GOLD, width=5)
    d.rectangle([28, 28, W - 28, h - 28], outline=GREEN, width=2)
    f1, f2, f3 = _font(34), _font(20), _font(40)
    d.text(((W - d.textlength(title, font=f1)) / 2, 80), title, font=f1, fill=GREEN)
    t = "This is proudly presented to"
    d.text(((W - d.textlength(t, font=f2)) / 2, 160), t, font=f2, fill=MUTED)
    d.text(((W - d.textlength(person, font=f3)) / 2, 205), person, font=f3, fill=INK)
    d.line([160, 262, W - 160, 262], fill=GOLD, width=2)
    t = f"Issued by {issuer}"
    d.text(((W - d.textlength(t, font=f2)) / 2, 300), t, font=f2, fill=MUTED)
    d.ellipse([W / 2 - 42, h - 150, W / 2 + 42, h - 66], outline=GOLD, width=4)
    return _data_url(img)
