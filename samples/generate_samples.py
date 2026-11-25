"""Generiert Beispiel-Belege als JPG, um die OCR-Pipeline zu testen."""
import os
from PIL import Image, ImageDraw, ImageFont

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)))

def font(sz, bold=False):
    return ImageFont.truetype(BOLD if bold else FONT, sz)

def receipt(lines, name, w=420):
    # lines: list of (text, size, bold, center)
    draw_lines = []
    total_h = 40
    fcache = {}
    for spec in lines:
        text, sz, bold, center = spec
        f = ImageFont.truetype(BOLD if bold else FONT, sz)
        fcache[sz] = f
        _, th = f.getsize(text) if hasattr(f, "getsize") else f.getbbox(text)[2:4]
        draw_lines.append((text, sz, bold, center))
        total_h += th + 8
    img = Image.new("RGB", (w, total_h + 30), "white")
    d = ImageDraw.Draw(img)
    y = 24
    for text, sz, bold, center in draw_lines:
        f = ImageFont.truetype(BOLD if bold else FONT, sz)
        tw = d.textlength(text, font=f)
        x = (w - tw) // 2 if center else 24
        d.text((x, y), text, fill="black", font=f)
        y += f.getbbox(text)[3] + 8
    path = os.path.join(OUT, name)
    img.save(path, "JPEG", quality=92)
    print("saved", path)
    return path

# 1) Aral Tankstelle
receipt([
    ("ARAL Tankstelle", 26, True, True),
    ("Hauptstrasse 12, 28195 Bremen", 14, False, True),
    ("", 6, False, False),
    ("Datum: 14.03.2026   18:42", 16, False, False),
    ("", 6, False, False),
    ("Super E10         1,000 L   1,62", 16, False, False),
    ("Diesel            20,000 L  28,40", 16, False, False),
    ("", 6, False, False),
    ("ZWISCHENSUMME      30,02", 16, False, False),
    ("MwSt 19%            4,81", 16, False, False),
    ("", 6, False, False),
    ("GESAMT             34,83 EUR", 20, True, False),
    ("", 6, False, False),
    ("Bezahlt: BAR", 16, False, False),
    ("Kasse 03  Bon 88213", 13, False, True),
], "beleg_aral_2026-03-14.jpg")

# 2) Edeka Einkauf
receipt([
    ("EDEKA Markt Fischer", 24, True, True),
    ("", 6, False, False),
    ("28.02.2026", 16, False, False),
    ("", 6, False, False),
    ("Tomaten 1kg          3,49", 16, False, False),
    ("Mozzarella            4,99", 16, False, False),
    ("Mehl 5kg              6,49", 16, False, False),
    ("Olivenoel             8,99", 16, False, False),
    ("", 6, False, False),
    ("SUMME               23,96 EUR", 20, True, False),
    ("MwSt 7%              1,57", 15, False, False),
    ("", 6, False, False),
    ("EC-Karte            23,96", 16, False, False),
], "beleg_edeka_2026-02-28.jpg")

# 3) Pizzeria Lieferant (Gastronomie)
receipt([
    ("Pizza & Pasta Grosshandel", 22, True, True),
    ("Gastronomiebedarf GmbH", 14, False, True),
    ("", 6, False, False),
    ("Rechnung Nr. 2026-1188", 15, False, False),
    ("Leistungsdatum: 05.03.2026", 15, False, False),
    ("", 6, False, False),
    ("Pizzateig frisch 50x   39,90", 16, False, False),
    ("Tomatenpassata 10x     22,50", 16, False, False),
    ("Käse gerieben 5kg      41,00", 16, False, False),
    ("", 6, False, False),
    ("Netto                 103,40", 16, False, False),
    ("MwSt 19%               19,65", 16, False, False),
    ("BETRAG                123,05", 20, True, False),
    ("", 6, False, False),
    ("Ueberweisung / SEPA", 15, False, False),
], "beleg_pizzalieferant_2026-03-05.jpg")

# 4) Barzettel (Restaurant Barzahlung)
receipt([
    ("Ristorante Bella Napoli", 22, True, True),
    ("", 6, False, False),
    ("11.03.2026", 16, False, False),
    ("", 6, False, False),
    ("2x Pizza Margherita    17,80", 16, False, False),
    ("1x Cola                 3,50", 16, False, False),
    ("", 6, False, False),
    ("SUMME                 21,30", 20, True, False),
    ("BAR                   21,30", 16, False, False),
    ("Trinkgeld dankeschön", 13, False, True),
], "beleg_barzettel_2026-03-11.jpg")
