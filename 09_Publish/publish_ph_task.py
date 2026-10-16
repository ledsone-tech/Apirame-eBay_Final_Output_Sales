#!/usr/bin/env python
"""Publish the eBay Final Output Sales dashboard to tech_team_outputs.ph_task.

The EFOS rows already exist (registered 2026-10-09, one per ph_priors recipient).
This refreshes their html_content in place, in a SINGLE transaction, with every
assertion checked before COMMIT. Any failure rolls back: there is no partial publish.

SAFETY
  - UPDATE only. Never INSERT, DELETE, DROP or TRUNCATE. The rows are found by
    project_code = 'EFOS'; if the expected number is not there the run aborts loudly
    rather than creating anything, because a missing row means a human changed
    something and an automation must not paper over that.
  - Every row NOT carrying our project_code is fingerprinted (md5 over id, updated_at
    and html_content) before and after; if a single one moves, the whole transaction
    is rolled back.
  - The row-count guard is scoped to our own project_code. ph_task is written by other
    projects continuously, so a whole-table count(*) guard false-aborts against a
    concurrent publisher.
  - task_id is left untouched, so repeated daily runs refresh the same three rows
    instead of accumulating a new set every day.
  - The DSN is read from DATABASE_URL (or resolved from the pipeline credential file)
    and is never printed or written anywhere.

IDEMPOTENCY
  Re-running is safe. If the same HTML is already published to every recipient the run
  exits 0 without writing.

Usage:
  python publish_ph_task.py --dry-run
  python publish_ph_task.py
Run it only after run_refresh.py has completed with status OK - it publishes whatever
HTML is on disk and performs no validation of its own.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import os
import re
import sys
from pathlib import Path

import psycopg2

BASE = Path(__file__).resolve().parent.parent
DEFAULT_HTML = BASE / "04_HTML_Report" / "eBay_Final_Output_Sales_September_2026.html"

TABLE = "tech_team_outputs.ph_task"
PROJECT_CODE = "EFOS"
ASSIGNED_USER_TEAM = "ph_priors"
VERSION_STATUS = "released"
EXPECTED_ROWS = 3  # utharsika, Abinayaa, Arudchelvi - ids 2226-2228

FINGERPRINT_SQL = f"""
select md5(string_agg(id::text || '|' || coalesce(updated_at::text, '') || '|'
                      || coalesce(md5(html_content), ''), ',' order by id))
  from {TABLE} where project_code is distinct from %s
"""


class Abort(RuntimeError):
    pass


def resolve_dsn() -> str:
    """The live order_management_copy DSN, resolved exactly as run_refresh.py resolves it.

    live_dsn() is tried FIRST and the ambient DATABASE_URL only as a fallback. The
    stored user-level DATABASE_URL still points at the retired 149.28.134.54 replica,
    so preferring it would make a standalone run hang and then fail. Under
    run_refresh.py the two agree, because the runner overrides DATABASE_URL per step.
    """
    spec = importlib.util.spec_from_file_location("rr", BASE / "run_refresh.py")
    rr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rr)
    dsn = rr.live_dsn() or os.environ.get("DATABASE_URL")
    if not dsn:
        raise Abort("the live DSN could not be resolved and DATABASE_URL is not set")
    return dsn


def build_description(html: str) -> str:
    """Describe the build actually being published, measured from the HTML itself.

    Reading the dates off the file means the task text can never claim the dashboard
    is fresher than the data it was built from.
    """
    gen = re.search(r'"generated_at":"([^"]+)"', html)
    end = re.search(r'"end_date":"([^"]+)"', html)
    trf = re.search(r'"traffic_end":"([^"]+)"', html)
    lines = [
        "eBay Final Output Sales September 2026 dashboard "
        "(Final Output Sales table + Price & SKU Sales Analysis).",
        "",
        f"Generated {gen.group(1) if gen else 'unknown'}.",
    ]
    if end:
        lines.append(f"Sales data up to {end.group(1)}"
                     + (f"; traffic data up to {trf.group(1)}." if trf else "."))
    lines += [
        "",
        "Open the file directly - it needs no folder, data file, server or database.",
        "Read-only report; nothing is written back to eBay.",
    ]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", default=str(DEFAULT_HTML), help="dashboard to publish")
    ap.add_argument("--dry-run", action="store_true",
                    help="show exactly what would be written, then roll back")
    args = ap.parse_args()

    html_path = Path(args.html)
    if not html_path.is_file():
        raise Abort(f"not a file: {html_path}")

    raw = html_path.read_bytes()
    html = html_path.read_text(encoding="utf-8")       # LF-normalised, as ph_task stores it
    file_md5 = hashlib.md5(html.encode("utf-8")).hexdigest()
    description = build_description(html)

    print("=" * 78)
    print("SOURCE DASHBOARD")
    print("=" * 78)
    print(f"  path       : {html_path}")
    print(f"  on disk    : {len(raw):,} bytes = {len(raw) / 1048576:.2f} MB")
    print(f"  as text    : {len(html):,} chars")
    print(f"  md5(text)  : {file_md5}  <- stored in html_content")
    print("\n  description that will be stored:")
    for line in description.splitlines():
        print(f"    | {line}")

    conn = psycopg2.connect(resolve_dsn(), connect_timeout=30)
    conn.autocommit = False
    # REPEATABLE READ, deliberately. ph_task is written continuously by other projects;
    # under READ COMMITTED a row another project commits mid-transaction becomes visible
    # and trips the "nothing else changed" guards with a change that is not ours.
    conn.set_session(isolation_level="REPEATABLE READ")
    cur = conn.cursor()
    cur.execute("set local statement_timeout = 1800000")   # 30 min, for a 14 MB payload

    try:
        cur.execute("select current_user, current_database()")
        role, db = cur.fetchone()
        print(f"\n  target     : {db}.{TABLE} as role {role}")

        # ---- 1. the rows that already exist -----------------------------
        cur.execute(f"""select id, assigned_user, task_id, assigned_user_team,
                               char_length(html_content), md5(html_content), updated_at
                          from {TABLE} where project_code = %s order by id""",
                    (PROJECT_CODE,))
        rows = cur.fetchall()
        print("\n" + "=" * 78)
        print("EXISTING EFOS ROWS")
        print("=" * 78)
        for r in rows:
            print(f"  id={r[0]:<5} {r[1]:<11} {r[2]:<40} chars={r[4]:,} "
                  f"md5={r[5][:12]} updated={r[6]:%Y-%m-%d %H:%M}")
        if len(rows) != EXPECTED_ROWS:
            raise Abort(f"expected {EXPECTED_ROWS} EFOS rows, found {len(rows)}. "
                        "Refusing to publish - a row was added or removed by hand.")
        off_team = [r[1] for r in rows if r[3] != ASSIGNED_USER_TEAM]
        if off_team:
            raise Abort(f"EFOS rows not on team {ASSIGNED_USER_TEAM}: {off_team}")
        ids = [r[0] for r in rows]

        # ---- 2. already published? --------------------------------------
        if all(r[5] == file_md5 for r in rows):
            conn.rollback()
            print(f"\nThis exact dashboard is already published to all {len(rows)} "
                  "recipient(s). Nothing to do.")
            return 0

        # ---- 3. baseline -------------------------------------------------
        cur.execute(f"select count(*) from {TABLE} where project_code is distinct from %s",
                    (PROJECT_CODE,))
        others_count_before = cur.fetchone()[0]
        cur.execute(FINGERPRINT_SQL, (PROJECT_CODE,))
        others_before = cur.fetchone()[0]
        print(f"\n  ph_task before: {len(rows)} EFOS row(s), "
              f"{others_count_before} row(s) belonging to other projects")

        # ---- 4. refresh each row in place --------------------------------
        print("\n" + "=" * 78)
        print("ROWS")
        print("=" * 78)
        for r in rows:
            cur.execute(
                f"""update {TABLE}
                       set html_content = %s, description = %s,
                           version_status = %s,
                           action_took_by = null, action_took_date_time = null,
                           updated_at = now()
                     where id = %s and project_code = %s
                 returning id""",
                (html, description, VERSION_STATUS, r[0], PROJECT_CODE))
            got = cur.fetchall()
            if len(got) != 1:
                raise Abort(f"id {r[0]} matched {len(got)} rows - aborting")
            print(f"  UPDATE id={r[0]:<5} {r[1]:<11} {r[2]}")

        # ---- 5. pre-commit assertions ------------------------------------
        cur.execute(
            f"""select count(*), count(distinct assigned_user),
                       count(*) filter (where project_code = %s),
                       count(*) filter (where assigned_user_team = %s),
                       count(*) filter (where version_status = %s),
                       count(*) filter (where action_took_by is null),
                       count(*) filter (where action_took_date_time is null),
                       count(*) filter (where html_content is not null
                                          and char_length(html_content) > 0),
                       count(distinct md5(html_content)),
                       count(distinct task_id)
                  from {TABLE} where id = any(%s)""",
            (PROJECT_CODE, ASSIGNED_USER_TEAM, VERSION_STATUS, ids))
        (n, n_users, n_code, n_team, n_status,
         n_actor, n_actdt, n_html, n_md5, n_tids) = cur.fetchone()

        cur.execute(f"select distinct md5(html_content) from {TABLE} where id = any(%s)", (ids,))
        db_md5 = cur.fetchone()[0]
        cur.execute(f"select count(*) from {TABLE} where project_code = %s", (PROJECT_CODE,))
        own_after = cur.fetchone()[0]
        cur.execute(f"select count(*) from {TABLE} where project_code is distinct from %s",
                    (PROJECT_CODE,))
        others_count_after = cur.fetchone()[0]
        cur.execute(FINGERPRINT_SQL, (PROJECT_CODE,))
        others_after = cur.fetchone()[0]

        checks = [
            (f"one row per recipient ({EXPECTED_ROWS})", n == EXPECTED_ROWS, str(n)),
            ("no duplicate assigned_user", n_users == n, f"{n_users}/{n}"),
            ("distinct task_id per recipient", n_tids == n, str(n_tids)),
            (f"project_code = {PROJECT_CODE}", n_code == n, str(n_code)),
            (f"assigned_user_team = {ASSIGNED_USER_TEAM}", n_team == n, str(n_team)),
            (f"version_status = {VERSION_STATUS}", n_status == n, str(n_status)),
            ("action_took_by IS NULL", n_actor == n, str(n_actor)),
            ("action_took_date_time IS NULL", n_actdt == n, str(n_actdt)),
            ("html_content populated", n_html == n, str(n_html)),
            ("identical HTML in every row", n_md5 == 1, f"{n_md5} distinct"),
            ("HTML matches the source file", db_md5 == file_md5, str(db_md5)[:12]),
            ("EFOS row count unchanged", own_after == EXPECTED_ROWS, f"{own_after} rows"),
            ("no other project's row count changed",
             others_count_before == others_count_after,
             f"{others_count_before} -> {others_count_after}"),
            ("no other project's row content changed", others_before == others_after,
             "unchanged" if others_before == others_after else "CHANGED"),
        ]
        print("\n" + "=" * 78)
        print("PRE-COMMIT VALIDATION")
        print("=" * 78)
        for name, ok, detail in checks:
            print(f"  [{'PASS' if ok else 'FAIL'}] {name:<44} {detail}")
        failed = [c for c in checks if not c[1]]
        if failed:
            conn.rollback()
            raise Abort("validation failed - ROLLED BACK, nothing published: "
                        + "; ".join(f"{nm} ({d})" for nm, _o, d in failed))

        if args.dry_run:
            conn.rollback()
            print(f"\nDRY RUN - transaction rolled back, nothing was written. "
                  f"Would update {len(ids)} row(s): {ids}")
            return 0

        conn.commit()
        print(f"\nCOMMIT - {len(ids)} row(s) updated.")

        # ---- 6. post-commit verification ---------------------------------
        cur.execute(
            f"""select id, assigned_user, task_id, version_status,
                       char_length(html_content), md5(html_content), updated_at
                  from {TABLE} where project_code = %s order by id""",
            (PROJECT_CODE,))
        print("\n" + "=" * 78)
        print("POST-COMMIT - rows now in ph_task")
        print("=" * 78)
        for r in cur.fetchall():
            ok = "OK" if r[5] == file_md5 else "MISMATCH"
            print(f"  id={r[0]:<5} {r[1]:<11} {r[3]:<9} chars={r[4]:,} "
                  f"md5={r[5][:12]} [{ok}] updated={r[6]:%Y-%m-%d %H:%M:%S}")
        print(f"\n  source file md5(text): {file_md5}")
        return 0

    except Abort:
        conn.rollback()
        raise
    except psycopg2.Error as exc:
        conn.rollback()
        raise Abort(f"database error, rolled back: {(exc.pgerror or str(exc)).strip()}") from exc
    finally:
        conn.close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Abort as e:
        print(f"\nABORTED: {e}", file=sys.stderr)
        sys.exit(1)
