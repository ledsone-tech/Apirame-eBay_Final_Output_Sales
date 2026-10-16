"""Daily refresh of the eBay Final Output Sales dashboard (existing pipeline + Price & SKU tab + daily data).

    python run_refresh.py               full refresh: PH map, sales/traffic/ads, day-level data, prices, build, all validations
    python run_refresh.py --prices-only  new BOS/BLOS price snapshot + rebuild + validations (no sales re-extract)

Each step must succeed before the next runs. The dashboard and its data files are backed up first and RESTORED if any
step fails, so a failed run never leaves an unvalidated dashboard in place (dated snapshot files stay, they are history).
Every run appends one line to logs/run_log.jsonl. It never commits to Git.
Once every validation has passed, the validated dashboard is DELIVERED: to the PH Dashboard (tech_team_outputs.ph_task
rows 2226-2228) and to Vercel production. A delivery failure never rolls the dashboard back - the build is good, only
the delivery failed - so the run is logged as PUBLISH_FAILED and the next run retries (both publishers are idempotent).
Scheduled daily at 08:00 by the Windows task "EFOS_Daily_Final_Output_Sales_Refresh" (logs/scheduled_task.xml).
"""
import datetime, json, os, re, shutil, subprocess, sys, tempfile, time
from urllib.parse import quote

BASE = os.path.dirname(os.path.abspath(__file__))
# order_management_copy moved host: the stored DATABASE_URL still points at the retired 149.28.134.54
# replica, which stopped answering. The live DSN is resolved per run from the credential file below
# (or NEW_DATABASE_URL if set); the password is read at runtime and never printed.
CREDS = r"C:\Users\LED 222\Downloads\temp_user new-Server.py"
FULL = [("03_SQL", "extract_ph.py"), ("03_SQL", "extract.py"), ("06_Validation", "validate_data.py"),
        ("03_SQL", "extract_daily.py"), ("03_SQL", "extract_prices.py"), ("03_SQL", "extract_listing_prices.py"), ("04_HTML_Report", "build.py"),
        ("06_Validation", "validate_html.py"), ("06_Validation", "validate_ph.py"), ("06_Validation", "validate_price_tab.py"),
        ("06_Validation", "validate_main_daily.py")]
PRICES_ONLY = [s for s in FULL if s[1] not in ("extract_ph.py", "extract.py", "validate_data.py", "extract_daily.py")]
# delivery, attempted only once every validation above has passed; never triggers the restore.
# Both run every day on the owner's instruction (2026-10-16): the PH Dashboard first, because that is the
# audience that depends on it, then the public Vercel mirror. Each is attempted even if the other failed.
POST = [("09_Publish", "publish_ph_task.py"), ("08_Vercel_Deploy", "publish.py")]
# outputs restored on failure (relative to BASE)
GUARDED = ["04_HTML_Report/eBay_Final_Output_Sales_September_2026.html", "04_HTML_Report/data/dataset.json",
           "04_HTML_Report/data/id_rows.json", "04_HTML_Report/data/ph_map.json", "04_HTML_Report/data/daily_detail.json", "04_HTML_Report/data/listing_prices.json",
           "06_Validation/reports/reconciliation.json"]
LOG = os.path.join(BASE, "logs", "run_log.jsonl")


def live_dsn():
    """DSN of the current order_management_copy host, or None if it cannot be resolved."""
    if os.environ.get("NEW_DATABASE_URL"):
        return os.environ["NEW_DATABASE_URL"]
    if not os.path.exists(CREDS):
        return None
    with open(CREDS, encoding="utf-8") as f:
        cfg = dict(re.findall(r'"(host|port|dbname|user|password)":\s*os\.getenv\("[A-Z]+",\s*"([^"]*)"\)', f.read()))
    if set(cfg) != {"host", "port", "dbname", "user", "password"}:
        return None
    return (f"postgresql://{quote(cfg['user'])}:{quote(cfg['password'])}"
            f"@{cfg['host']}:{cfg['port']}/{cfg['dbname']}")


def main():
    mode = "prices-only" if "--prices-only" in sys.argv else "full"
    steps = PRICES_ONLY if mode == "prices-only" else FULL
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    dsn = live_dsn()
    if dsn:
        env["DATABASE_URL"] = dsn
        print(f"DATABASE_URL -> {dsn.split('@')[-1]}", flush=True)
    else:
        print("WARNING: live DSN not resolved, using stored DATABASE_URL", flush=True)
    started = datetime.datetime.now()
    bak = tempfile.mkdtemp(prefix="efos_backup_")
    for f in GUARDED:
        src = os.path.join(BASE, f)
        if os.path.exists(src):
            os.makedirs(os.path.dirname(os.path.join(bak, f)), exist_ok=True); shutil.copy2(src, os.path.join(bak, f))
    done, failed, published_failed = [], None, None
    for folder, script in steps:
        t = time.time()
        print(f"== {folder}/{script}", flush=True)
        rc = subprocess.call([sys.executable, script], cwd=os.path.join(BASE, folder), env=env)
        print(f"   exit {rc} in {time.time() - t:.0f}s", flush=True)
        done.append({"step": f"{folder}/{script}", "exit": rc, "secs": round(time.time() - t)})
        if rc:
            failed = f"{folder}/{script}"
            break
    if failed:
        for f in GUARDED:
            b = os.path.join(bak, f)
            if os.path.exists(b):
                shutil.copy2(b, os.path.join(BASE, f))
        print(f"STOPPED at {failed}: previous dashboard and data restored", flush=True)
    else:
        print("refresh complete - all validations passed", flush=True)
        # Deliver the validated dashboard. A delivery failure is NOT a build failure: the HTML passed
        # every validation, so it is kept, and the publishers are idempotent so the next run retries.
        for folder, script in POST:
            t = time.time()
            print(f"== {folder}/{script}", flush=True)
            rc = subprocess.call([sys.executable, script], cwd=os.path.join(BASE, folder), env=env)
            print(f"   exit {rc} in {time.time() - t:.0f}s", flush=True)
            done.append({"step": f"{folder}/{script}", "exit": rc, "secs": round(time.time() - t)})
            if rc and not published_failed:
                published_failed = f"{folder}/{script}"
        if published_failed:
            print(f"PUBLISH FAILED at {published_failed}: the dashboard is valid and kept, "
                  "but it was not fully delivered", flush=True)
        else:
            print("published to the PH Dashboard and Vercel production", flush=True)
    shutil.rmtree(bak, ignore_errors=True)
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps({"started": started.isoformat(timespec="seconds"), "finished": datetime.datetime.now().isoformat(timespec="seconds"),
                            "mode": mode, "status": "FAILED" if failed else ("PUBLISH_FAILED" if published_failed else "OK"),
                            "failed_step": failed or published_failed, "steps": done}) + "\n")
    if failed or published_failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
