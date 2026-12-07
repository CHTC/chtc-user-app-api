#!/usr/bin/env python3
"""
Set user netids from a CSV through the API.

Meant for PIs who do not have a netid yet. The CSV needs a `user_id` column
and a `user_netid` column. Rows whose `user_netid` is blank are ignored.
Blank means missing, empty, whitespace, or 'null' / 'none' in any case.

Rows are skipped, and reported in a loud warning before anything is written
and again at the end of the run, when they share a user_id or a netid with
another row, or when their netid already belongs to a different user (for
example two accounts for one person). Those are handled manually.

Every other row is checked before anything is written. The run stops without
changing anything if any of these turn up:
  - a user already has a different netid (pass --overwrite to replace it)
  - a user_id that does not exist, or a user that cannot be read
Users who already have the same netid (ignoring case and surrounding
whitespace) are left alone.

If a write still fails, writing stops there and reports what was already set.

Configuration is read from .env (or the environment):
  USERAPP_API_URL    API base URL; --api-url overrides it
  USERAPP_API_TOKEN  API token (`<id>.<secret>`) with permissions for
                     GET /users, GET /users/{user_id} and PATCH /users/{user_id}

Dry run by default; pass --apply to write.

    python scripts/set_netids_from_csv.py pis.csv
    python scripts/set_netids_from_csv.py pis.csv --apply
"""
from __future__ import annotations

import argparse
import atexit
import csv
import os
import sys
from collections import Counter

import httpx
from dotenv import load_dotenv


USER_ID_COLUMN = "user_id"
NETID_COLUMN = "user_netid"
BLANK_NETIDS = {"", "null", "none"}


def is_blank(netid: str | None) -> bool:
    """True for a missing, empty, whitespace-only, 'null' or 'none' netid."""
    return netid is None or netid.strip().lower() in BLANK_NETIDS


def read_rows(path: str) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """
    Return (rows, duplicates) of (user_id, netid) pairs for rows that carry a
    netid. A row whose user_id or netid (ignoring case) appears on another row
    goes to duplicates instead of rows. Exactly repeated rows count once.
    """
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        reader.fieldnames = [name.strip() for name in reader.fieldnames or []]
        missing = {USER_ID_COLUMN, NETID_COLUMN} - set(reader.fieldnames)
        if missing:
            raise SystemExit(f"ERROR: CSV is missing column(s): {', '.join(sorted(missing))}")

        rows = []
        for line_no, row in enumerate(reader, start=2):
            netid = (row[NETID_COLUMN] or "").strip()
            if is_blank(netid):
                continue
            raw_id = (row[USER_ID_COLUMN] or "").strip()
            try:
                user_id = int(raw_id)
            except ValueError:
                raise SystemExit(f"ERROR: CSV line {line_no}: user_id {raw_id!r} is not an integer")
            rows.append((user_id, netid))

    rows = list(dict.fromkeys(rows))
    id_counts = Counter(user_id for user_id, _ in rows)
    netid_counts = Counter(netid.lower() for _, netid in rows)
    duplicates = sorted(
        (row for row in rows if id_counts[row[0]] > 1 or netid_counts[row[1].lower()] > 1),
        key=lambda row: (row[1].lower(), row[0]),
    )
    return [row for row in rows if row not in duplicates], duplicates


def _error(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = response.text
    return f"HTTP {response.status_code}: {detail}"


def plan(client: httpx.Client, rows: list[tuple[int, str]]):
    """
    Read every user in the CSV without writing anything.

    Returns (changes, unchanged, overwrites, held, errors): changes and
    overwrites are (user_id, current_netid, new_netid) to write, unchanged are
    user_ids that already have the netid, held are (user_id, netid, holder_id)
    for netids that belong to a different user, and errors are reasons the run
    cannot go ahead.
    """
    changes, unchanged, overwrites, held, errors = [], [], [], [], []

    # Who already holds each netid, looked up in batches to keep URLs short
    holders = {}
    netids = sorted({value for _, netid in rows for value in (netid, netid.lower())})
    for start in range(0, len(netids), 50):
        batch = ",".join(netids[start:start + 50])
        response = client.get("/users", params={"netid": f"in.({batch})", "page_size": 1000})
        if response.status_code in (401, 403):
            raise SystemExit(f"ERROR: token rejected ({_error(response)}); check USERAPP_API_TOKEN in .env and its permissions")
        if response.status_code != 200:
            raise SystemExit(f"ERROR: could not look up existing netids, {_error(response)}")
        holders.update({user["netid"].strip().lower(): user["id"] for user in response.json()})

    for user_id, netid in rows:
        holder = holders.get(netid.lower())
        if holder is not None and holder != user_id:
            held.append((user_id, netid, holder))
            continue

        response = client.get(f"/users/{user_id}")
        if response.status_code in (401, 403):
            raise SystemExit(f"ERROR: token rejected ({_error(response)}); check USERAPP_API_TOKEN in .env and its permissions")
        if response.status_code == 404:
            errors.append(f"user {user_id}: no such user")
            continue
        if response.status_code != 200:
            errors.append(f"user {user_id}: could not read user, {_error(response)}")
            continue

        current = response.json().get("netid")
        if is_blank(current):
            changes.append((user_id, current, netid))
        elif current.strip().lower() == netid.lower():
            unchanged.append(user_id)
        else:
            overwrites.append((user_id, current, netid))

    return changes, unchanged, overwrites, held, errors


def main() -> None:
    parser = argparse.ArgumentParser(description="Set user netids from a CSV of user_id,user_netid through the API.")
    parser.add_argument("csv_path", help="CSV with user_id and user_netid columns")
    parser.add_argument("--api-url", help="API base URL, e.g. https://<host>/api (default: USERAPP_API_URL)")
    parser.add_argument("--apply", action="store_true", help="Write the changes (default is a dry run)")
    parser.add_argument("--overwrite", action="store_true", help="Replace netids that users already have")
    args = parser.parse_args()

    load_dotenv()
    api_url = args.api_url or os.environ.get("USERAPP_API_URL")
    if not api_url:
        raise SystemExit("ERROR: set USERAPP_API_URL in .env or pass --api-url")
    token = os.environ.get("USERAPP_API_TOKEN")
    if not token:
        raise SystemExit("ERROR: set USERAPP_API_TOKEN in .env to an API token with GET /users and "
                         "GET and PATCH /users/{user_id} permissions")

    rows, duplicates = read_rows(args.csv_path)
    if not rows and not duplicates:
        print("No rows with a netid; nothing to do.")
        return

    headers = {"Authorization": f"Bearer {token}"}
    try:
        with httpx.Client(base_url=api_url.rstrip("/"), headers=headers, timeout=30) as client:
            changes, unchanged, overwrites, held, errors = plan(client, rows) if rows else ([], [], [], [], [])

            if duplicates or held:
                bar = "!" * 78
                warning = "\n".join([
                    bar,
                    f"!!! WARNING: SKIPPED {len(duplicates) + len(held)} ROW(S). THESE MUST BE HANDLED MANUALLY.",
                    *(["!!! Shares a user_id or netid with another row in the CSV:"] if duplicates else []),
                    *(f"!!!   user {user_id} -> {netid!r}" for user_id, netid in duplicates),
                    *(["!!! NetID already belongs to a different user:"] if held else []),
                    *(f"!!!   user {user_id} -> {netid!r} (held by user {holder})" for user_id, netid, holder in held),
                    "!!! None of these users were touched.",
                    bar,
                ])
                # Printed now and again at the end, so it is not lost above a long run
                print(warning + "\n", file=sys.stderr)
                atexit.register(lambda: print("\n" + warning, file=sys.stderr))

            if errors:
                print("ERROR: these rows have problems:", file=sys.stderr)
                for reason in errors:
                    print(f"  {reason}", file=sys.stderr)
                raise SystemExit("Nothing was changed. Fix the CSV and re-run.")

            if overwrites and not args.overwrite:
                print(f"ERROR: {len(overwrites)} user(s) already have a different netid:", file=sys.stderr)
                for user_id, current, netid in overwrites:
                    print(f"  user {user_id}: has {current!r}, CSV says {netid!r}", file=sys.stderr)
                raise SystemExit("Nothing was changed. This script is meant for users without a netid; "
                                 "pass --overwrite to replace these.")

            for user_id in unchanged:
                print(f"user {user_id}: already has this netid, leaving it")

            to_write = changes + overwrites
            for written, (user_id, current, netid) in enumerate(to_write):
                if args.apply:
                    response = client.patch(f"/users/{user_id}", json={"netid": netid})
                    if response.status_code != 200:
                        raise SystemExit(f"ERROR: failed to set user {user_id} netid = {netid!r} ({_error(response)})\n"
                                         f"Stopped after updating {written} of {len(to_write)} user(s).")
                replacing = "" if is_blank(current) else f" (replacing {current!r})"
                print(f"{'set' if args.apply else 'would set'} user {user_id} netid = {netid!r}{replacing}")
    except httpx.RequestError as exc:
        raise SystemExit(f"ERROR: could not reach the API at {api_url} ({exc}). "
                         "Any user printed as 'set' above was updated; nothing after it was.")

    if args.apply:
        print(f"\nUpdated {len(to_write)} user(s).")
    else:
        print(f"\nWould update {len(to_write)} user(s). Dry run: re-run with --apply to write.")

if __name__ == "__main__":
    main()
