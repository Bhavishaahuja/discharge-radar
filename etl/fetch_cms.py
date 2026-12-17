"""Download CMS Care Compare hospital readmission data.

Source: CMS Provider Data Catalog, "Hospital Readmissions Reduction Program"
(dataset id 9n3s-kdb3). One row per hospital x condition with the hospital's
predicted and expected 30-day readmission rates and excess readmission ratio.

    python etl/fetch_cms.py            # writes data/raw/cms/hrrp.csv
"""
import json
import pathlib
import sys
import urllib.request

DATASET_ID = "9n3s-kdb3"
META_URL = f"https://data.cms.gov/provider-data/api/1/metastore/schemas/dataset/items/{DATASET_ID}"
OUT = pathlib.Path(__file__).resolve().parents[1] / "data" / "raw" / "cms" / "hrrp.csv"


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(META_URL, timeout=60) as r:
        meta = json.load(r)
    url = next(d["downloadURL"] for d in meta["distribution"] if d.get("downloadURL", "").endswith(".csv"))
    print(f"Downloading {meta.get('title')} (modified {meta.get('modified')})\n  {url}")
    urllib.request.urlretrieve(url, OUT)
    (OUT.parent / "hrrp_metadata.json").write_text(json.dumps(
        {"title": meta.get("title"), "modified": meta.get("modified"), "url": url}, indent=2))
    print(f"Wrote {OUT} ({OUT.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
