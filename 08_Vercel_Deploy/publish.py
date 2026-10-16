"""Publish the current eBay Final Output Sales dashboard to Vercel production (static, read-only).

    python publish.py            copy the latest HTML to public/index.html and deploy to production
    python publish.py --stage    copy only, no deploy

Only public/index.html and vercel.json are uploaded (.vercelignore). The report itself is never
modified - index.html is a byte-for-byte copy. No database access, no credentials involved.
Run it after run_refresh.py has completed with status OK.
"""
import hashlib, os, pathlib, shutil, subprocess, sys

HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE.parent / "04_HTML_Report" / "eBay_Final_Output_Sales_September_2026.html"
DEST = HERE / "public" / "index.html"


def md5(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    if not SRC.exists():
        raise SystemExit(f"missing {SRC}")
    DEST.parent.mkdir(exist_ok=True)
    shutil.copy2(SRC, DEST)
    assert md5(SRC) == md5(DEST), "copy mismatch"
    print(f"staged {DEST} ({DEST.stat().st_size / 1048576:.2f} MB, md5 {md5(DEST)})")
    if "--stage" in sys.argv:
        return
    rc = subprocess.call(["vercel", "deploy", "--prod", "--yes"], cwd=HERE, shell=os.name == "nt")
    raise SystemExit(rc)


if __name__ == "__main__":
    main()
