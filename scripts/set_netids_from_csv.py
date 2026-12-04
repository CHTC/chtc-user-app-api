#!/usr/bin/env python3
"""
Set user netids from a CSV through the API.

Meant for PIs who do not have a netid yet. The CSV needs a `user_id` column
and a `user_netid` column. Rows whose `user_netid` is blank are ignored.
Blank means missing, empty, whitespace, or 'null' / 'none' in any case.

Every row is checked before anything is written. The run stops without
changing anything if any of these turn up:
  - a user already has a different netid (pass --overwrite to replace it)
  - a user_id that does not exist, or a user that cannot be read
  - a user_id or netid that appears more than once in the CSV
Users who already have the same netid (ignoring case and surrounding
whitespace) are left alone.

A netid that already belongs to a user outside the CSV is rejected by the API
on write. Writing stops at the first failure and reports what was already set.

Configuration is read from .env (or the environment):
  USERAPP_API_URL    API base URL; --api-url overrides it
  USERAPP_API_TOKEN  API token (`<id>.<secret>`) with permissions for
                     GET /users/{user_id} and PATCH /users/{user_id}

Dry run by default; pass --apply to write.

    python scripts/set_netids_from_csv.py pis.csv
    python scripts/set_netids_from_csv.py pis.csv --apply
"""
from __future__ import annotations

import argparse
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


def same_netid(a: str, b: str) -> bool:
    return a.strip().lower() == b.strip().lower()


def read_rows(path: str) -> list[tuple[int, str]]:
    """Return (user_id, netid) pairs for rows that carry a netid."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        reader.fieldnames = [name.strip() for name in reader.fieldnames or []]
        missing = {USER_ID_COLUMN, NETID_COLUMN} - set(reader.fieldnames)
        if missing:
            raise SystemExit(f"CSV is missing column(s): {', '.join(sorted(missing))}")

        rows = []
        for line_no, row in enumerate(reader, start=2):
            netid = (row[NETID_COLUMN] or "").strip()
            if is_blank(netid):
                continue
            raw_id = (row[USER_ID_COLUMN] or "").strip()
            try:
                user_id = int(raw_id)
            except ValueError:
                raise SystemExit(f"Line {line_no}: user_id {raw_id!r} is not an integer")
            rows.append((user_id, netid))
        return rows


def _error(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = response.text
    return f"HTTP {response.status_code}: {detail}"


def plan(client: httpx.Client, rows: list[tuple[int, str]]):
    """
    Read every user in the CSV without writing anything.

    Returns (changes, unchanged, overwrites, errors): changes and overwrites are
    (user_id, current_netid, new_netid) to write, unchanged are user_ids that
    already have the netid, and errors are reasons the run cannot go ahead.
    """
    id_counts = Counter(user_id for user_id, _ in rows)
    netid_counts = Counter(netid.lower() for _, netid in rows)
    changes, unchanged, overwrites, errors = [], [], [], []

    for user_id, netid in rows:
        if id_counts[user_id] > 1:
            errors.append(f"user {user_id}: appears {id_counts[user_id]} times in the CSV")
            continue
        if netid_counts[netid.lower()] > 1:
            errors.append(f"user {user_id}: netid {netid!r} appears {netid_counts[netid.lower()]} times in the CSV")
            continue

        response = client.get(f"/users/{user_id}")
        if response.status_code in (401, 403):
            raise SystemExit(f"Token rejected ({_error(response)}); check USERAPP_API_TOKEN and its permissions")
        if response.status_code == 404:
            errors.append(f"user {user_id}: no such user")
            continue
        if response.status_code != 200:
            errors.append(f"user {user_id}: could not read user, {_error(response)}")
            continue

        current = response.json().get("netid")
        if is_blank(current):
            changes.append((user_id, current, netid))
        elif same_netid(current, netid):
            unchanged.append(user_id)
        else:
            overwrites.append((user_id, current, netid))

    return changes, unchanged, overwrites, errors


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
        raise SystemExit("Set USERAPP_API_URL in .env or pass --api-url")
    token = os.environ.get("USERAPP_API_TOKEN")
    if not token:
        raise SystemExit("Set USERAPP_API_TOKEN in .env to an API token with GET and PATCH /users/{user_id} permissions")

    rows = read_rows(args.csv_path)
    if not rows:
        print("No rows with a netid; nothing to do.")
        return

    headers = {"Authorization": f"Bearer {token}"}
    with httpx.Client(base_url=api_url.rstrip("/"), headers=headers, timeout=30) as client:
        changes, unchanged, overwrites, errors = plan(client, rows)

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

        def describe(user_id: int, current: str | None, netid: str) -> str:
            old = f" (replacing {current!r})" if not is_blank(current) else ""
            return f"user {user_id} netid = {netid!r}{old}"

        if not args.apply:
            for change in to_write:
                print(f"would set {describe(*change)}")
            print(f"\nWould update {len(to_write)} user(s). Dry run: re-run with --apply to write.")
            return

        for written, (user_id, current, netid) in enumerate(to_write):
            response = client.patch(f"/users/{user_id}", json={"netid": netid})
            if response.status_code != 200:
                raise SystemExit(f"ERROR: failed to set user {user_id} netid = {netid!r} ({_error(response)})\n"
                                 f"Stopped after updating {written} of {len(to_write)} user(s).")
            print(f"set {describe(user_id, current, netid)}")

    print(f"\nUpdated {len(to_write)} user(s).")


if __name__ == "__main__":
    main()
