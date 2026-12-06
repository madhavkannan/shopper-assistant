"""Generate product photos for the demo categories (frying pans, kettles) with the OpenAI Images API.

Each prompt is built from the listing's true attributes (material, coating, colour), so the
photo is consistent with its spec sheet. No text, logos or brand names. Images are saved to
app/static/images/<listing_id>.jpg and committed, so they are generated once. Existing
files are skipped, so it is safe to re-run.

Run:  python scripts/generate_images.py
"""
import base64
import io
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from openai import OpenAI
from PIL import Image

from app.db import connect
from config import GROUND_TRUTH_PATH, ROOT

CATEGORIES = ("frying_pan", "kettle")
IMAGE_MODEL = "gpt-image-2"
OUT = ROOT / "app" / "static" / "images"
STYLE = ("Studio product photograph for an online marketplace listing. Three-quarter view from slightly above, "
         "product centred and filling most of the frame, soft natural daylight, warm cream seamless background, "
         "gentle soft shadow. Photorealistic. No text, no labels, no logos, no brand names, no people, no food.")

client = OpenAI()


def describe(category: str, a: dict, colour: str) -> str:
    if category == "frying_pan":
        coating = a.get("coating", "none")
        interior = {"PTFE non-stick": "smooth black non-stick interior",
                    "ceramic non-stick": "light cream ceramic non-stick interior",
                    "granite-effect non-stick": "speckled grey granite-effect non-stick interior"}.get(coating)
        if a["material"] == "cast iron":
            return "a heavy black cast-iron skillet with a short integrated handle and a helper handle"
        if a["material"] == "stainless steel":
            inside = interior or "polished uncoated stainless-steel interior"
            return f"a brushed stainless-steel frying pan with a {inside} and a riveted stainless handle"
        return (f"a lightweight aluminium frying pan with a {colour.lower()} exterior, a {interior or 'non-stick interior'} "
                f"and a {colour.lower()} soft-touch handle")
    # kettle
    if a["material"] == "borosilicate glass":
        return (f"a cordless electric kettle with a clear borosilicate glass body, {colour.lower()} lid and handle, "
                "on a round power base")
    if a["material"] == "stainless steel":
        return f"a cordless electric kettle with a {colour.lower()} painted stainless-steel body, on a round power base"
    return f"a cordless electric kettle with a matte {colour.lower()} plastic body, on a round power base"


def generate(item):
    lid, prompt = item
    r = client.images.generate(model=IMAGE_MODEL, prompt=prompt, size="1024x1024", quality="medium",
                               output_format="jpeg")
    img = Image.open(io.BytesIO(base64.b64decode(r.data[0].b64_json))).convert("RGB")
    img.thumbnail((640, 640))
    img.save(OUT / f"{lid}.jpg", "JPEG", quality=82, optimize=True)
    return lid


def main(only: list[str] | None = None):
    OUT.mkdir(parents=True, exist_ok=True)
    truth = json.loads(GROUND_TRUTH_PATH.read_text())["listings"]
    rows = connect().execute(f"SELECT listing_id, category, colour FROM listings WHERE category IN "
                             f"({','.join('?' * len(CATEGORIES))})", CATEGORIES).fetchall()
    todo = [(r["listing_id"], f"{STYLE} The product: {describe(r['category'], truth[r['listing_id']]['attributes'], r['colour'])}.")
            for r in rows if not (OUT / f"{r['listing_id']}.jpg").exists() and (not only or r["listing_id"] in only)]
    print(f"{len(rows)} listings in {CATEGORIES}; {len(todo)} images to generate")
    failures = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for item, fut in [(i, pool.submit(generate, i)) for i in todo]:
            try:
                print("  saved", fut.result())
            except Exception as e:  # keep going; re-run to retry the failures
                failures.append(item[0])
                print("  failed", item[0], str(e)[:120])
    print(f"done; failures: {failures or 'none'}")


if __name__ == "__main__":
    main(sys.argv[1:] or None)
