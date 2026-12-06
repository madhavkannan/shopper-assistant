"""Index every spec PDF into one OpenAI vector store, with per-file attributes.

Each file gets attributes {listing_id, category, merchant_id} so file_search can be
filtered to a single product when the shopper is on its product page.

Safe to re-run: a PDF is uploaded only if it is new or its content hash changed;
an outdated copy is removed first, so files are never duplicated.

PRODUCTION NOTE: in production a merchant's PDF is indexed ONCE, ON UPLOAD, and
re-indexed only when the PDF changes. This script does the same thing in bulk for
the demo catalog; there is no per-question indexing cost.

Run:  python scripts/index_specs.py
"""
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from openai import NotFoundError, OpenAI

from app.db import connect
from config import INDEX_STATE_PATH, SPECS_DIR

client = OpenAI()
# Small chunks keep citations precise: a quote points at one section of the sheet.
CHUNKING = {"type": "static", "static": {"max_chunk_size_tokens": 300, "chunk_overlap_tokens": 100}}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_state() -> dict:
    if INDEX_STATE_PATH.exists():
        return json.loads(INDEX_STATE_PATH.read_text())
    return {"vector_store_id": None, "files": {}}  # files: listing_id -> {file_id, sha256}


def get_vector_store(state: dict) -> str:
    if state["vector_store_id"]:
        try:
            return client.vector_stores.retrieve(state["vector_store_id"]).id
        except NotFoundError:
            print("Saved vector store no longer exists; creating a new one.")
            state["files"] = {}
    vs = client.vector_stores.create(name="meridian-spec-sheets", chunking_strategy=CHUNKING)
    state["vector_store_id"] = vs.id
    return vs.id


def files_in_store(vs_id: str) -> set[str]:
    ids, after = set(), None
    while True:
        page = client.vector_stores.files.list(vs_id, limit=100, **({"after": after} if after else {}))
        ids |= {f.id for f in page.data if f.status == "completed"}
        if not page.has_more:
            return ids
        after = page.data[-1].id


def main():
    state = load_state()
    vs_id = get_vector_store(state)
    present = files_in_store(vs_id)
    listings = {r["listing_id"]: dict(r) for r in connect().execute(
        "SELECT listing_id, category, merchant_id FROM listings")}

    todo, skipped = [], 0
    for lid in sorted(listings):
        path = SPECS_DIR / f"{lid}.pdf"
        digest = sha256(path)
        known = state["files"].get(lid)
        if known and known["sha256"] == digest and known["file_id"] in present:
            skipped += 1
            continue
        if known:  # changed or broken: remove the old copy so nothing is duplicated
            for call in (lambda: client.vector_stores.files.delete(known["file_id"], vector_store_id=vs_id),
                         lambda: client.files.delete(known["file_id"])):
                try:
                    call()
                except NotFoundError:
                    pass
        todo.append((lid, path, digest))

    def upload(item):
        lid, path, digest = item
        with open(path, "rb") as f:
            return lid, digest, client.files.create(file=f, purpose="assistants").id

    print(f"vector store {vs_id}: {skipped} unchanged, {len(todo)} to upload")
    failures = []
    if todo:
        with ThreadPoolExecutor(max_workers=8) as pool:
            uploaded = list(pool.map(upload, todo))
        batch = client.vector_stores.file_batches.create_and_poll(
            vs_id,
            files=[{"file_id": fid, "chunking_strategy": CHUNKING,
                    "attributes": {k: listings[lid][k] for k in ("listing_id", "category", "merchant_id")}}
                   for lid, _, fid in uploaded],
        )
        failed_ids = {f.id for f in client.vector_stores.file_batches.list_files(
            batch.id, vector_store_id=vs_id, filter="failed", limit=100).data}
        for lid, digest, fid in uploaded:
            if fid in failed_ids:
                failures.append(lid)
            else:
                state["files"][lid] = {"file_id": fid, "sha256": digest}
        print(f"batch {batch.status}: {batch.file_counts.completed} completed, {batch.file_counts.failed} failed")

    state["file_to_listing"] = {v["file_id"]: lid for lid, v in state["files"].items()}
    INDEX_STATE_PATH.write_text(json.dumps(state, indent=1))
    print(f"files indexed: {len(state['files'])}/{len(listings)}   failures: {failures or 'none'}")
    print(f"saved vector_store_id and file_id -> listing_id map to {INDEX_STATE_PATH.name}")


if __name__ == "__main__":
    main()
