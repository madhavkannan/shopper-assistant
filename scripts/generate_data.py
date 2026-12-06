"""Generate the mock Home & Kitchen catalog: SQLite tables, spec PDFs and ground truth.

Merchants fill in only a few listing fields (price, colour). The technical details
(induction, oven-safe temperature, materials, size...) exist ONLY in the spec PDF,
written in four different "supplier" layouts so retrieval has to cope with variety.
~15% of PDFs leave out key attributes on purpose, so the assistant must say "not stated".

Run:  python scripts/generate_data.py
"""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pypdf import PdfReader
from reportlab import rl_config
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.db import connect
from config import DB_PATH, GROUND_TRUTH_PATH, PDF_PAGES_PATH, PRICE_BANDS, SPECS_DIR

R = random.Random(42)
rl_config.invariant = 1  # byte-identical PDFs on every run, so re-indexing skips unchanged files
LISTINGS_PER_CATEGORY = 20
GAP_SHARE = 0.15

# Invented brands only. Each brand's supplier always uses the same sheet layout.
BRANDS = {
    "Panvera": "two_page", "Aurelia": "table", "Kitchora": "prose", "Tidewell": "features",
    "Orvik": "table", "Saffra": "prose", "Bramblecook": "features", "Halcyon Kitchen": "two_page",
    "Teratai": "table", "Pelangi Home": "prose", "Mekar": "features", "Nimbus & Co": "two_page",
}
LINES = ["Classic", "Everyday", "Pro", "Home", "Essential", "Signature", "Urban", "Comfort", "Daily", "Studio"]
COLOURS = ["Black", "Graphite", "Sage", "Cream", "Red", "Navy", "Silver", "Teal", "White"]
NONSTICK = ["PTFE non-stick", "ceramic non-stick", "granite-effect non-stick"]


def money(lo, hi):
    return round(R.uniform(lo, hi), 2)


# ---------------------------------------------------------------- category generators
# Each returns (title noun, attributes, price). Titles never mention the key specs.

def frying_pan():
    material = R.choice(["aluminium"] * 5 + ["stainless steel"] * 2 + ["cast iron"])
    if material == "aluminium":
        a = dict(coating=R.choice(NONSTICK), induction_compatible=R.random() < 0.4,
                 oven_safe_max_c=R.choice([0, 180, 200, 220]), dishwasher_safe=R.random() < 0.5)
    elif material == "stainless steel":
        a = dict(coating=R.choice(["none", "PTFE non-stick"]), induction_compatible=True,
                 oven_safe_max_c=R.choice([240, 260]), dishwasher_safe=True)
    else:
        a = dict(coating="none", induction_compatible=True, oven_safe_max_c=260, dishwasher_safe=False)
    a = dict(material=material, diameter_cm=R.choice([20, 24, 26, 28, 30]), **a)
    noun = "Non-Stick Frying Pan" if "non-stick" in a["coating"] else R.choice(["Frying Pan", "Skillet"])
    return noun, a, money(6, 28)


def wok():
    material = R.choice(["carbon steel"] * 4 + ["aluminium"] * 4 + ["cast iron", "stainless steel"])
    a = dict(material=material, diameter_cm=R.choice([28, 30, 32, 34, 36]),
             coating=R.choice(NONSTICK) if material == "aluminium" else "none",
             induction_compatible=R.random() < (0.7 if material != "aluminium" else 0.3),
             oven_safe_max_c=R.choice([0, 200, 230]), dishwasher_safe=material == "stainless steel")
    # Carbon-steel woks are never under $15: this is the unmet-demand gap in the demo.
    price = money(18, 29) if material == "carbon steel" else money(8, 26)
    return R.choice(["Wok", "Stir-Fry Wok"]), a, price


def saucepan():
    material = R.choice(["aluminium", "stainless steel", "stainless steel", "enamelled steel"])
    a = dict(material=material, coating=R.choice(NONSTICK) if material == "aluminium" else "none",
             diameter_cm=R.choice([16, 18, 20, 22]), capacity_l=R.choice([1.5, 2.0, 2.5, 3.0]),
             induction_compatible=material != "aluminium" or R.random() < 0.3,
             oven_safe_max_c=R.choice([0, 180, 220]), dishwasher_safe=material == "stainless steel")
    return R.choice(["Saucepan", "Saucepan with Lid"]), a, money(7, 26)


def baking_tray():
    a = dict(material=R.choice(["carbon steel", "aluminised steel", "aluminium"]),
             coating=R.choice(NONSTICK[:2] + ["none"]), oven_safe_max_c=R.choice([220, 230, 250]),
             dimensions_cm=R.choice(["38 x 26", "33 x 23", "40 x 28"]), dishwasher_safe=R.random() < 0.4)
    return R.choice(["Baking Tray", "Oven Tray", "Roasting Tray"]), a, money(5, 18)


def kettle():
    a = dict(capacity_l=R.choice([1.0, 1.2, 1.5, 1.7]), wattage=R.choice([1500, 1800, 2000, 2200]),
             material=R.choice(["stainless steel", "borosilicate glass", "BPA-free plastic"]),
             auto_shut_off=R.random() < 0.85, boil_dry_protection=R.random() < 0.7)
    return R.choice(["Electric Kettle", "Cordless Kettle"]), a, money(8, 30)


def rice_cooker():
    a = dict(capacity_l=R.choice([0.6, 1.0, 1.5, 1.8]), wattage=R.choice([300, 400, 500, 700]),
             inner_pot_coating=R.choice(NONSTICK[:2]), keep_warm=R.random() < 0.8,
             auto_shut_off=R.random() < 0.7)
    return "Rice Cooker", a, money(12, 30)


def air_fryer():
    a = dict(capacity_l=R.choice([2.5, 3.5, 4.5, 5.5]), wattage=R.choice([1000, 1300, 1500, 1700]),
             max_temp_c=200, auto_shut_off=R.random() < 0.9, dishwasher_safe=R.random() < 0.6)
    return "Air Fryer", a, money(22, 45)


def knife():
    a = dict(blade_material=R.choice(["3Cr13 stainless steel", "X50CrMoV15 German steel", "ceramic"]),
             blade_length_cm=R.choice([9, 13, 15, 18, 20]),
             handle_material=R.choice(["pakkawood", "ABS plastic", "stainless steel"]),
             dishwasher_safe=R.random() < 0.3)
    return R.choice(["Chef's Knife", "Santoku Knife", "Utility Knife"]), a, money(5, 25)


def storage_container():
    material = R.choice(["borosilicate glass", "polypropylene", "Tritan", "stainless steel"])
    a = dict(material=material, capacity_l=R.choice([0.4, 0.8, 1.2, 2.0]),
             microwave_safe=material in ("borosilicate glass", "polypropylene"),
             dishwasher_safe=R.random() < 0.8, bpa_free=R.random() < 0.9)
    return R.choice(["Food Storage Container", "Lunch Box", "Meal Prep Container"]), a, money(5, 15)


def blender():
    a = dict(wattage=R.choice([300, 450, 600, 1000]), capacity_l=R.choice([0.6, 1.0, 1.5, 1.75]),
             jar_material=R.choice(["glass", "Tritan", "polycarbonate"]), speeds=R.choice([2, 3, 5]),
             auto_shut_off=R.random() < 0.5)
    return R.choice(["Blender", "Personal Blender"]), a, money(12, 30)


CATEGORIES = {
    "frying_pan": frying_pan, "wok": wok, "kettle": kettle, "rice_cooker": rice_cooker,
    "air_fryer": air_fryer, "knife": knife, "storage_container": storage_container,
    "blender": blender, "saucepan": saucepan, "baking_tray": baking_tray,
}
# Attributes a gap may remove (the ones shoppers actually ask about).
GAP_CANDIDATES = {
    "frying_pan": ["induction_compatible", "oven_safe_max_c", "dishwasher_safe"],
    "wok": ["induction_compatible", "oven_safe_max_c", "material"],
    "saucepan": ["induction_compatible", "oven_safe_max_c"],
    "baking_tray": ["oven_safe_max_c", "dishwasher_safe"],
    "kettle": ["auto_shut_off", "boil_dry_protection", "wattage"],
    "rice_cooker": ["keep_warm", "auto_shut_off", "wattage"],
    "air_fryer": ["auto_shut_off", "dishwasher_safe", "capacity_l"],
    "knife": ["dishwasher_safe", "blade_material"],
    "storage_container": ["microwave_safe", "bpa_free", "dishwasher_safe"],
    "blender": ["wattage", "auto_shut_off"],
}
# Listing descriptions: 2-3 marketing sentences, deliberately free of spec facts (material, coating,
# induction, capacity...), which live only in the PDFs. Picked with their own generator seeded by the
# listing ID, so the main R(42) sequence, the demo listings and the PDFs stay exactly the same.
DESCRIPTIONS = {
    "frying_pan": (["A dependable pan for everyday family cooking.", "Your go-to pan for busy weeknights.",
                    "A kitchen staple that earns its place on the stove."],
                   ["Fry eggs for breakfast, sear chicken for dinner or toss a quick nasi goreng.",
                    "Just the right size for omelettes, pancakes and pan-fried fish.",
                    "Heats up quickly so dinner is on the table sooner."],
                   ["The comfortable handle stays steady in your hand.", "Easy to clean after a long day.",
                    "Looks good enough to serve straight from the pan."]),
    "wok": (["Great for quick stir-fries and weeknight noodles.", "Bring the heat of a hawker stall home."],
            ["Toss vegetables, fry rice or make a big batch of mee goreng for the family.",
             "Deep enough for stir-fries, steaming and even a little deep-frying."],
            ["A well-balanced handle makes tossing easy.", "A favourite for cooks who like to move fast."]),
    "saucepan": (["A handy pan for sauces, soups and boiling eggs.", "The little pan you reach for every day."],
                 ["Warm milk, cook instant noodles or simmer a curry sauce.",
                  "Ideal for porridge, gravies and reheating leftovers."],
                 ["The pouring rim helps avoid drips.", "Easy to store and quick to wash up."]),
    "baking_tray": (["For cookies, roast vegetables and traybakes.", "A sturdy tray for weekend baking."],
                    ["Bake a batch of kuih, roast chicken wings or toast nuts.",
                     "Big enough for a family-size traybake."],
                    ["Stays flat in the oven.", "Wipe it down and it's ready for the next bake."]),
    "kettle": (["A simple kettle for tea, coffee and instant noodles.", "Fresh hot water in minutes.",
                "A neat, modern kettle for any kitchen counter."],
               ["Make teh tarik at home, brew a pour-over or fill a flask for the road.",
                "Perfect for the morning rush, from the first coffee to the kids' Milo.",
                "Boils water for the whole family's drinks at once."],
               ["The cordless design lifts straight off the base.", "The clear water window shows how much is left.",
                "The easy-grip handle makes pouring steady and safe."]),
    "rice_cooker": (["Fluffy rice with one button.", "Perfect rice, every time."],
                    ["Cook rice, porridge or a one-pot nasi lemak.", "Set it, forget it and get on with the rest of dinner."],
                    ["The inner pot lifts out for easy cleaning.", "A compact size that fits any counter."]),
    "air_fryer": (["Crispy snacks with little or no oil.", "Golden, crunchy food without the deep-fryer."],
                  ["Make fries, chicken wings, curry puffs and even reheat leftover pizza.",
                   "Ready in minutes for quick snacks and easy dinners."],
                  ["Simple controls anyone in the family can use.", "Less mess and less oil splatter in the kitchen."]),
    "knife": (["A sharp, comfortable knife for daily prep.", "Your everyday kitchen workhorse."],
              ["Slice onions, chop herbs and portion chicken with ease.", "Handles vegetables, meat and fish alike."],
              ["The balanced grip feels secure in the hand.", "Keep it sharp and it will last for years."]),
    "storage_container": (["Keeps leftovers and lunches fresh.", "Tidy storage for a busy kitchen."],
                          ["Pack tomorrow's lunch, store cut fruit or keep sambal fresh in the fridge.",
                           "Great for meal prep and organising the pantry."],
                          ["The lids snap on securely.", "Stacks neatly to save space."]),
    "blender": (["Smoothies, sauces and sambal in seconds.", "Blend, chop and puree with one machine."],
                ["Whip up a mango smoothie, blend chilli paste or make baby food.",
                 "From breakfast shakes to rempah for dinner."],
                ["Simple controls and easy to rinse after use.", "Compact enough to leave out on the counter."]),
}


def description(listing_id: str, category: str) -> str:
    """2-3 sentences for a listing; its own generator, so the main random sequence is untouched."""
    r = random.Random(f"desc:{listing_id}")
    opener, use, extra = DESCRIPTIONS[category]
    parts = [r.choice(opener), r.choice(use)] + ([r.choice(extra)] if r.random() < 0.8 else [])
    return " ".join(parts)

# ---------------------------------------------------------------- wording per attribute
# (table labels in three variants, prose sentences). Variation is deliberate.

def yn(v):
    return "Yes" if v else "No"


def c(v):
    return f"{v}°C"


ATTR_TEXT = {
    "induction_compatible": (
        ["Induction compatible", "Hob compatibility", "Suitable for induction"],
        [yn, lambda v: "Gas, electric, ceramic, induction" if v else "Gas, electric, ceramic", yn],
        [lambda v: "Suitable for all hobs including induction." if v else "Not suitable for induction hobs.",
         lambda v: ("Works on gas, electric, ceramic and induction cooktops alike." if v
                    else "For gas, electric and ceramic hobs only; it will not work on induction.")]),
    "oven_safe_max_c": (
        ["Oven safe (max)", "Max oven temperature", "Oven use"],
        [lambda v: c(v) if v else "Not oven safe", lambda v: c(v) if v else "Not oven safe",
         lambda v: f"Up to {c(v)}" if v else "Not suitable"],
        [lambda v: f"Oven safe up to {c(v)}." if v else "This item is not oven safe.",
         lambda v: (f"It can go into the oven at temperatures up to {v} degrees Celsius." if v
                    else "Please do not place it in the oven.")]),
    "material": (["Material", "Body material", "Construction"], [str, str, str],
                 [lambda v: f"Made from {v}.", lambda v: f"The body is {v}."]),
    "coating": (["Coating", "Cooking surface", "Interior finish"],
                [lambda v: "Uncoated" if v == "none" else v] * 3,
                [lambda v: "The cooking surface is uncoated." if v == "none" else f"Finished with a {v} coating.",
                 lambda v: "No coating is applied." if v == "none" else f"Features a {v} interior."]),
    "diameter_cm": (["Diameter", "Size (Ø)", "Top diameter"], [lambda v: f"{v} cm"] * 3,
                    [lambda v: f"Measures {v} cm across.", lambda v: f"The diameter is {v} cm."]),
    "dishwasher_safe": (["Dishwasher safe", "Cleaning", "Dishwasher"],
                        [yn, lambda v: "Dishwasher safe" if v else "Hand wash only", yn],
                        [lambda v: "Dishwasher safe." if v else "Hand wash only; not dishwasher safe.",
                         lambda v: "Can be cleaned in the dishwasher." if v else "Please wash by hand."]),
    "capacity_l": (["Capacity", "Volume", "Capacity (L)"], [lambda v: f"{v} L"] * 3,
                   [lambda v: f"Holds {v} litres.", lambda v: f"Capacity is {v} L."]),
    "wattage": (["Power", "Rated power", "Wattage"], [lambda v: f"{v} W"] * 3,
                [lambda v: f"Rated at {v} watts.", lambda v: f"Power: {v} W."]),
    "auto_shut_off": (["Auto shut-off", "Automatic switch-off", "Auto off"], [yn] * 3,
                      [lambda v: ("Switches off automatically when finished." if v
                                  else "There is no automatic shut-off; switch it off manually."),
                       lambda v: "Includes an automatic shut-off function." if v else "Auto shut-off is not included."]),
    "boil_dry_protection": (["Boil-dry protection", "Dry-boil protection", "Boil-dry cut-out"], [yn] * 3,
                            [lambda v: "Protected against boiling dry." if v else "No boil-dry protection.",
                             lambda v: "A boil-dry cut-out is fitted." if v else "Does not have boil-dry protection."]),
    "keep_warm": (["Keep-warm function", "Keep warm", "Warm mode"], [yn] * 3,
                  [lambda v: "Keeps rice warm after cooking." if v else "No keep-warm mode.",
                   lambda v: "A keep-warm mode is included." if v else "Keep-warm is not available."]),
    "inner_pot_coating": (["Inner pot", "Inner pot coating", "Pot finish"], [str] * 3,
                          [lambda v: f"The inner pot has a {v} coating.", lambda v: f"Inner pot: {v}."]),
    "max_temp_c": (["Max temperature", "Temperature range", "Top temperature"],
                   [c, lambda v: f"80–{c(v)}", c],
                   [lambda v: f"Cooks at up to {c(v)}.", lambda v: f"Adjustable up to {v} degrees Celsius."]),
    "blade_material": (["Blade", "Blade material", "Steel"], [str] * 3,
                       [lambda v: f"The blade is {v}.", lambda v: f"Forged from {v}."]),
    "blade_length_cm": (["Blade length", "Blade", "Length (blade)"], [lambda v: f"{v} cm"] * 3,
                        [lambda v: f"Blade length is {v} cm.", lambda v: f"A {v} cm blade."]),
    "handle_material": (["Handle", "Handle material", "Grip"], [str] * 3,
                        [lambda v: f"The handle is {v}.", lambda v: f"Comfortable {v} handle."]),
    "microwave_safe": (["Microwave safe", "Microwave", "Microwave use"], [yn] * 3,
                       [lambda v: "Microwave safe (lid off)." if v else "Not suitable for the microwave.",
                        lambda v: "Can be used in the microwave." if v else "Do not microwave."]),
    "bpa_free": (["BPA free", "BPA-free", "Food safety"], [yn, yn, lambda v: "BPA free" if v else "Contains BPA"],
                 [lambda v: "BPA free." if v else "Not BPA free.", lambda v: "Free from BPA." if v else "Contains BPA."]),
    "dimensions_cm": (["Dimensions", "Size", "Tray size"], [lambda v: f"{v} cm"] * 3,
                      [lambda v: f"Measures {v} cm.", lambda v: f"Overall size {v} cm."]),
    "jar_material": (["Jar", "Jar material", "Jug"], [str] * 3,
                     [lambda v: f"The jar is made of {v}.", lambda v: f"{v.capitalize()} jar."]),
    "speeds": (["Speeds", "Speed settings", "Settings"], [str] * 3,
               [lambda v: f"Offers {v} speed settings.", lambda v: f"{v} speeds plus pulse."]),
}
# On two-page sheets these go on page 2 ("Care & Use"), in prose only.
PAGE2_ATTRS = {"induction_compatible", "oven_safe_max_c", "dishwasher_safe", "auto_shut_off",
               "boil_dry_protection", "keep_warm", "microwave_safe"}


def label(attr, variant):
    return ATTR_TEXT[attr][0][variant]


def table_value(attr, v, variant):
    return ATTR_TEXT[attr][1][variant](v)


def sentence(attr, v):
    return R.choice(ATTR_TEXT[attr][2])(v)


# ---------------------------------------------------------------- PDF rendering

STYLES = getSampleStyleSheet()
BODY = STYLES["BodyText"]


def spec_table(rows):
    t = Table([["Specification", "Detail"]] + rows, colWidths=[60 * mm, 100 * mm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9e4dc")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
    ]))
    return t


def build_pdf(path, item):
    style, stated = item["pdf_style"], item["stated"]
    total_pages = 2 if style == "two_page" else 1
    footer = f"{item['supplier']} - {item['model']}"

    def on_page(canvas, doc):
        canvas.setFont("Helvetica", 8)
        canvas.drawString(20 * mm, 12 * mm, f"{footer}    Page {doc.page} of {total_pages}")

    story = [
        Paragraph(f"<b>{item['supplier']}</b> - Product Specification Sheet", STYLES["Title"]),
        Paragraph(f"<b>Product:</b> {item['title']}<br/><b>Model:</b> {item['model']}", BODY),
        Spacer(1, 6 * mm),
    ]
    attrs = list(stated)

    if style == "table":
        story.append(spec_table([[label(a, 0), table_value(a, stated[a], 0)] for a in attrs]))
        story += [Spacer(1, 5 * mm), Paragraph(
            f"The {item['title']} is built for daily use in busy home kitchens. "
            "Please read the care instructions before first use.", BODY)]

    elif style == "prose":
        story.append(Paragraph("<b>About this product</b>", STYLES["Heading3"]))
        text = f"The {item['title']} has been designed with home cooks in mind. "
        text += " ".join(sentence(a, stated[a]) for a in attrs)
        story += [Paragraph(text, BODY), Spacer(1, 4 * mm),
                  spec_table([["Model number", item["model"]], ["Pack contents", "1 x product, user guide"]])]

    elif style == "features":
        half = len(attrs) // 2
        story.append(Paragraph("<b>Key features</b>", STYLES["Heading3"]))
        story += [Paragraph(f"- {sentence(a, stated[a])}", BODY) for a in attrs[:half]]
        story += [Spacer(1, 4 * mm), Paragraph("<b>Technical data</b>", STYLES["Heading3"]),
                  spec_table([[label(a, 1), table_value(a, stated[a], 1)] for a in attrs[half:]])]

    else:  # two_page: dimensions and materials in a table; heat/care facts only in page-2 prose
        p1 = [a for a in attrs if a not in PAGE2_ATTRS]
        p2 = [a for a in attrs if a in PAGE2_ATTRS]
        story += [spec_table([[label(a, 2), table_value(a, stated[a], 2)] for a in p1]), Spacer(1, 5 * mm),
                  Paragraph("Care and use guidance is provided on the following page.", BODY), PageBreak(),
                  Paragraph("<b>Care &amp; Use</b>", STYLES["Heading2"])]
        care = "Before first use, wash in warm soapy water and dry thoroughly. "
        care += " ".join(sentence(a, stated[a]) for a in p2)
        care += " Avoid sudden temperature changes and use wooden or silicone utensils to extend its life."
        story += [Paragraph(care, BODY), Spacer(1, 5 * mm),
                  Paragraph("Warranty: 12 months against manufacturing defects.", BODY)]

    SimpleDocTemplate(str(path), pagesize=A4, topMargin=18 * mm, bottomMargin=20 * mm).build(
        story, onFirstPage=on_page, onLaterPages=on_page)


# ---------------------------------------------------------------- catalog assembly

def price_band(price):
    return next(b for b, (lo, hi) in PRICE_BANDS.items() if lo <= price < hi)


def make_merchants():
    first = ["Rumah", "Dapur", "Kedai", "Toko", "Casa", "Sinar", "Ria", "Harmoni", "Cahaya", "Bunga"]
    second = ["Home", "Kitchen", "Living", "Store", "Mart", "Supplies", "Corner", "Depot"]
    names = R.sample([f"{a} {b}" for a in first for b in second], 50)
    cats = list(CATEGORIES)
    merchants = []
    for i, name in enumerate(names):
        # Every category gets ~10 merchants; each merchant sells 2 categories.
        mine = [cats[i % 10], cats[(i * 3 + 1) % 10]]
        if mine[0] == mine[1]:
            mine[1] = cats[(i + 5) % 10]
        merchants.append({"merchant_id": f"M{i + 1:03d}", "name": name, "categories": mine})
    return merchants


def make_listings(merchants):
    listings, n = [], 0
    for cat, gen in CATEGORIES.items():
        sellers = [m for m in merchants if cat in m["categories"]]
        for _ in range(LISTINGS_PER_CATEGORY):
            n += 1
            brand = R.choice(list(BRANDS))
            noun, attrs, price = gen()
            lid = f"L{n:04d}"
            listings.append({
                "listing_id": lid, "merchant_id": R.choice(sellers)["merchant_id"], "category": cat,
                "title": f"{brand} {R.choice(LINES)} {noun}", "brand": brand, "price_usd": price,
                "colour": R.choice(COLOURS), "stock_qty": R.randint(0, 250),
                "short_description": description(lid, cat), "attributes": attrs, "missing": [],
                "pdf_style": BRANDS[brand], "supplier": f"{brand} Housewares Ltd",
                "model": f"{brand[:3].upper()}-{cat[:2].upper()}{R.randint(100, 999)}",
            })
    return listings


def seed_demo(listings):
    """Pin the listings the demo script relies on."""
    pans = [l for l in listings if l["category"] == "frying_pan"]
    pan28 = pans[0]
    pan28.update(brand="Panvera", title="Panvera Everyday Non-Stick Frying Pan", pdf_style="two_page",
                 supplier="Panvera Housewares Ltd", model="PAN-FP280", price_usd=18.90, colour="Graphite",
                 stock_qty=64)
    pan28["attributes"] = dict(material="aluminium", diameter_cm=28, coating="PTFE non-stick",
                               induction_compatible=True, oven_safe_max_c=200, dishwasher_safe=False)

    # Several non-stick pans; only some are induction-compatible (facts live only in the PDFs).
    nonstick = [l for l in pans[1:] if "non-stick" in l["attributes"]["coating"]]
    for i, l in enumerate(nonstick[:8]):
        l["attributes"]["induction_compatible"] = i % 2 == 0

    kettle = next(l for l in listings if l["category"] == "kettle")
    kettle.update(brand="Tidewell", title="Tidewell Morning Electric Kettle", pdf_style="features",
                  supplier="Tidewell Housewares Ltd", model="TID-KE170", price_usd=14.50, colour="Cream")
    kettle["attributes"]["auto_shut_off"] = False  # true value unknown to shoppers: the PDF never says
    kettle["missing"] = ["auto_shut_off"]
    return {"pan_28cm_induction": pan28["listing_id"], "kettle_no_auto_shut_off": kettle["listing_id"]}


def add_gaps(listings, demo_ids):
    pinned = set(demo_ids.values())
    target = round(len(listings) * GAP_SHARE) - 1  # the demo kettle is already one gap
    for l in R.sample([l for l in listings if l["listing_id"] not in pinned], target):
        cands = GAP_CANDIDATES[l["category"]]
        l["missing"] = R.sample(cands, R.choice([1, 1, 2]) if len(cands) > 1 else 1)


def main():
    SPECS_DIR.mkdir(parents=True, exist_ok=True)
    for f in SPECS_DIR.glob("*.pdf"):
        f.unlink()
    if DB_PATH.exists():
        DB_PATH.unlink()

    merchants = make_merchants()
    listings = make_listings(merchants)
    demo_ids = seed_demo(listings)
    add_gaps(listings, demo_ids)

    # Guard the unmet-demand beat: no carbon-steel wok under $15 anywhere.
    assert not any(l["category"] == "wok" and l["attributes"]["material"] == "carbon steel"
                   and l["price_usd"] < 15 for l in listings)

    pdf_pages = {}
    for l in listings:
        l["stated"] = {k: v for k, v in l["attributes"].items() if k not in l["missing"]}
        path = SPECS_DIR / f"{l['listing_id']}.pdf"
        build_pdf(path, l)
        pdf_pages[l["listing_id"]] = [p.extract_text() for p in PdfReader(path).pages]

    for m in merchants:  # price band = the band of the merchant's average listing price
        prices = [l["price_usd"] for l in listings if l["merchant_id"] == m["merchant_id"]]
        m["avg_price_band"] = price_band(sum(prices) / len(prices)) if prices else "mid"

    conn = connect()
    conn.executemany("INSERT INTO merchants VALUES (?,?,?,?)",
                     [(m["merchant_id"], m["name"], ",".join(m["categories"]), m["avg_price_band"])
                      for m in merchants])
    conn.executemany("INSERT INTO listings VALUES (?,?,?,?,?,?,?,?)",
                     [(l["listing_id"], l["merchant_id"], l["title"], l["category"], l["price_usd"],
                       l["colour"], l["stock_qty"], l["short_description"]) for l in listings])
    conn.commit()

    truth = {
        "demo": demo_ids,
        "listings": {l["listing_id"]: {k: l[k] for k in (
            "title", "category", "merchant_id", "price_usd", "pdf_style", "attributes", "missing")}
            for l in listings},
    }
    GROUND_TRUTH_PATH.write_text(json.dumps(truth, indent=2))
    PDF_PAGES_PATH.write_text(json.dumps(pdf_pages, indent=1))

    # Summary
    gaps = [l for l in listings if l["missing"]]
    print(f"merchants: {len(merchants)}   listings: {len(listings)}   PDFs: {len(listings)}")
    print(f"PDFs with deliberate gaps: {len(gaps)} ({len(gaps) / len(listings):.0%})")
    print("PDF layouts:", {s: sum(l["pdf_style"] == s for l in listings) for s in set(BRANDS.values())})
    ns = [l for l in listings if l["category"] == "frying_pan" and "non-stick" in l["attributes"]["coating"]]
    ind = [l for l in ns if l["attributes"]["induction_compatible"] and "induction_compatible" not in l["missing"]]
    print(f"non-stick frying pans: {len(ns)}, of which induction (stated in PDF): {len(ind)}")
    cs = sorted(l["price_usd"] for l in listings if l["category"] == "wok"
                and l["attributes"]["material"] == "carbon steel")
    print(f"carbon-steel woks: {len(cs)}, cheapest ${cs[0]:.2f}  (none under $15)")
    print("demo listings:", demo_ids)


if __name__ == "__main__":
    main()
