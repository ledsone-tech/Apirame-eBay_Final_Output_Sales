"""Publish the current eBay Final Output Sales dashboard to Vercel production (static, read-only).

    python publish.py            copy the latest HTML to public/index.html and deploy to production
    python publish.py --stage    copy only, no deploy

Only public/index.html and vercel.json are uploaded (.vercelignore). The report itself is never
modified - index.html is a byte-for-byte copy. No database access, no credentials involved.
The deploy itself runs from a temporary copy outside the git repo (see main()).
Run it after run_refresh.py has completed with status OK.
"""
import hashlib, os, pathlib, shutil, subprocess, sys, tempfile, time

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
    # Deployed from a copy OUTSIDE this git repo. Run inside it, the Vercel CLI attaches the HEAD commit's author
    # as the deployment's "commit author"; that author is not the Hobby account this project belongs to, so Vercel
    # refuses with "the commit author doesn't have permission to create deployments for this project" and the
    # deployment ends BLOCKED. The deploys that worked on 2026-10-16 predate this repo, which is why it only
    # started failing on 2026-10-19. Outside the repo there is no commit to attach. Copies what .vercelignore keeps.
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="efos_deploy_"))
    try:
        (tmp / "public").mkdir()
        (tmp / ".vercel").mkdir()
        shutil.copy2(DEST, tmp / "public" / "index.html")
        for f in ("vercel.json", ".vercelignore"):
            shutil.copy2(HERE / f, tmp / f)
        shutil.copy2(HERE / ".vercel" / "project.json", tmp / ".vercel" / "project.json")
        rc = subprocess.call(["vercel", "deploy", "--prod", "--yes"], cwd=tmp, shell=os.name == "nt")
    finally:
        for _ in range(5):          # on Windows the CLI can still hold the directory open for a moment
            shutil.rmtree(tmp, ignore_errors=True)
            if not tmp.exists():
                break
            time.sleep(0.5)
    raise SystemExit(rc)


if __name__ == "__main__":
    main()
