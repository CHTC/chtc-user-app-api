#!/usr/bin/env python3
"""
Set user netids from a CSV through the API.

The CSV needs a `user_id` column and a `user_netid` column. Rows whose
`user_netid` is empty or the literal 'null' (any case) are skipped.

A row is only applied when the user exists and has no netid yet; a user who
already has a different netid is reported and skipped. Rows that repeat a
user_id or netid within the CSV are skipped. A netid that already belongs to
another user is rejected by the API, and the error is reported.

Auth is an API token (`<id>.<secret>`) in USERAPP_API_TOKEN with permissions
for GET /users/{user_id} and PATCH /users/{user_id}.

Dry run by default; pass --apply to write.

    USERAPP_API_TOKEN=... python scripts/set_netids_from_csv.py pis.csv --api-url https://.../api
    USERAPP_API_TOKEN=... python scripts/set_netids_from_csv.py pis.csv --api-url https://.../api --apply
"""
from __future__ import annotations

import argparse
import csv
import os
from collections import Counter

import httpx


USER_ID_COLUMN = "user_id"
NETID_COLUMN = "user_netid"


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
            if not netid or netid.lower() == "null":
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


def run(client: httpx.Client, rows: list[tuple[int, str]], apply: bool) -> tuple[int, int]:
    """Apply (or preview) each row. Returns (updated, skipped) counts."""
    id_counts = Counter(user_id for user_id, _ in rows)
    netid_counts = Counter(netid for _, netid in rows)
    updated = skipped = 0

    for user_id, netid in rows:
        if id_counts[user_id] > 1:
            reason = f"appears {id_counts[user_id]} times in the CSV"
        elif netid_counts[netid] > 1:
            reason = f"netid {netid!r} appears {netid_counts[netid]} times in the CSV"
        else:
            response = client.get(f"/users/{user_id}")
            if response.status_code in (401, 403):
                raise SystemExit(f"Token rejected ({_error(response)}); check USERAPP_API_TOKEN and its permissions")
            if response.status_code == 404:
                reason = "no such user"
            elif response.status_code != 200:
                reason = f"could not read user, {_error(response)}"
            elif (current := response.json().get("netid")) == netid:
                reason = f"already has netid {netid!r}"
            elif current is not None:
                reason = f"already has a different netid {current!r}, not overwriting with {netid!r}"
            elif not apply:
                print(f"would set user {user_id} netid = {netid!r}")
                updated += 1
                continue
            else:
                response = client.patch(f"/users/{user_id}", json={"netid": netid})
                if response.status_code == 200:
                    print(f"set user {user_id} netid = {netid!r}")
                    updated += 1
                    continue
                reason = f"failed to set netid {netid!r}, {_error(response)}"

        print(f"skip user {user_id}: {reason}")
        skipped += 1

    return updated, skipped


def main() -> None:
    parser = argparse.ArgumentParser(description="Set user netids from a CSV of user_id,user_netid through the API.")
    parser.add_argument("csv_path", help="CSV with user_id and user_netid columns")
    parser.add_argument("--api-url", required=True, help="API base URL, e.g. https://<host>/api")
    parser.add_argument("--apply", action="store_true", help="Write the changes (default is a dry run)")
    args = parser.parse_args()

    token = os.environ.get("USERAPP_API_TOKEN")
    if not token:
        raise SystemExit("Set USERAPP_API_TOKEN to an API token with GET and PATCH /users/{user_id} permissions")

    rows = read_rows(args.csv_path)
    if not rows:
        print("No rows with a netid; nothing to do.")
        return

    headers = {"Authorization": f"Bearer {token}"}
    with httpx.Client(base_url=args.api_url.rstrip("/"), headers=headers, timeout=30) as client:
        updated, skipped = run(client, rows, args.apply)

    verb = "Updated" if args.apply else "Would update"
    print(f"\n{verb} {updated} user(s); skipped {skipped} row(s).")
    if not args.apply:
        print("Dry run: re-run with --apply to write.")


if __name__ == "__main__":
    main()
