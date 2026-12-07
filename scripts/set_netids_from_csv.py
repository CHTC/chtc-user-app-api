#!/usr/bin/env python3
"""
Set netids for users who don't have one yet, from a CSV with `user_id` and
`user_netid` columns, through the API.

- Rows with a blank netid ('', 'null', 'none') are ignored.
- Rows that share a user_id or netid with another row, or whose netid already
  belongs to a different user, are skipped and listed in a warning to be
  handled manually.
- Nothing is written if a user_id doesn't exist, or if a user already has a
  different netid (pass --overwrite to replace those).

Reads USERAPP_API_URL and USERAPP_API_TOKEN from .env. The token needs
GET /users and PATCH /users/{user_id}.

Dry run by default; pass --apply to write.

    python scripts/set_netids_from_csv.py pis.csv [--apply] [--overwrite]
"""
import argparse
import csv
import os
import sys
from collections import Counter

import httpx
from dotenv import load_dotenv


def is_blank(netid: str | None) -> bool:
    return netid is None or netid.strip().lower() in ("", "null", "none")


def error(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = response.text
    return f"HTTP {response.status_code}: {detail}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv_path")
    parser.add_argument("--apply", action="store_true", help="write the changes (default is a dry run)")
    parser.add_argument("--overwrite", action="store_true", help="replace netids that users already have")
    args = parser.parse_args()

    load_dotenv()
    api_url = os.environ.get("USERAPP_API_URL")
    token = os.environ.get("USERAPP_API_TOKEN")
    if not api_url or not token:
        raise SystemExit("ERROR: set USERAPP_API_URL and USERAPP_API_TOKEN in .env")

    # Read the CSV
    with open(args.csv_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        reader.fieldnames = [name.strip() for name in reader.fieldnames or []]
        if not {"user_id", "user_netid"} <= set(reader.fieldnames):
            raise SystemExit("ERROR: CSV needs user_id and user_netid columns")
        rows = []
        for line_no, row in enumerate(reader, start=2):
            netid = (row["user_netid"] or "").strip()
            if is_blank(netid):
                continue
            try:
                rows.append((int(row["user_id"]), netid))
            except (TypeError, ValueError):
                raise SystemExit(f"ERROR: CSV line {line_no}: user_id {row['user_id']!r} is not an integer")

    # Rows that share a user_id or netid with another row are left for manual handling
    rows = list(dict.fromkeys(rows))
    id_counts = Counter(user_id for user_id, _ in rows)
    netid_counts = Counter(netid.lower() for _, netid in rows)
    skipped = [f"  user {user_id} -> {netid!r} (duplicated in the CSV)"
               for user_id, netid in sorted(rows, key=lambda row: row[1].lower())
               if id_counts[user_id] > 1 or netid_counts[netid.lower()] > 1]
    rows = [(user_id, netid) for user_id, netid in rows
            if id_counts[user_id] == 1 and netid_counts[netid.lower()] == 1]

    to_write, errors = [], []
    try:
        with httpx.Client(base_url=api_url.rstrip("/"), headers={"Authorization": f"Bearer {token}"}, timeout=30) as client:
            # Fetch the CSV's users and anyone already holding one of its netids, in batches to keep URLs short
            current_netids, holders = {}, {}
            netids = sorted({value for _, netid in rows for value in (netid, netid.lower())})
            user_ids = sorted({str(user_id) for user_id, _ in rows})
            for column, values in (("netid", netids), ("id", user_ids)):
                for start in range(0, len(values), 50):
                    response = client.get("/users", params={column: f"in.({','.join(values[start:start + 50])})",
                                                            "page_size": 1000})
                    if response.status_code != 200:
                        raise SystemExit(f"ERROR: could not look up users ({error(response)}); "
                                         "check USERAPP_API_TOKEN in .env and its permissions")
                    for user in response.json():
                        current_netids[user["id"]] = user["netid"]
                        if not is_blank(user["netid"]):
                            holders[user["netid"].strip().lower()] = user["id"]

            for user_id, netid in rows:
                holder = holders.get(netid.lower(), user_id)
                if holder != user_id:
                    skipped.append(f"  user {user_id} -> {netid!r} (already belongs to user {holder})")
                    continue
                if user_id not in current_netids:
                    errors.append(f"  user {user_id}: no such user")
                    continue
                current = current_netids[user_id]
                if is_blank(current):
                    to_write.append((user_id, netid, ""))
                elif current.strip().lower() == netid.lower():
                    print(f"user {user_id}: already has this netid, leaving it")
                elif args.overwrite:
                    to_write.append((user_id, netid, f" (replacing {current!r})"))
                else:
                    errors.append(f"  user {user_id}: already has netid {current!r}, CSV says {netid!r} "
                                  "(pass --overwrite to replace)")

            warning = ""
            if skipped:
                lines = [f"WARNING: skipped {len(skipped)} row(s). These users were not touched "
                         "and must be handled manually:", *skipped]
                bar = "=" * max(len(line) for line in lines)
                warning = "\n".join([bar, *lines, bar])
                if sys.stdout.isatty():
                    warning = f"\033[33m{warning}\033[0m"  # yellow
                print(warning + "\n")

            if errors:
                raise SystemExit("\n".join(["ERROR: these rows have problems:", *errors, "Nothing was changed."]))

            for written, (user_id, netid, replacing) in enumerate(to_write):
                if args.apply:
                    response = client.patch(f"/users/{user_id}", json={"netid": netid})
                    if response.status_code != 200:
                        raise SystemExit(f"ERROR: failed to set user {user_id} netid = {netid!r} ({error(response)}). "
                                         f"Stopped after updating {written} of {len(to_write)} user(s).")
                print(f"{'set' if args.apply else 'would set'} user {user_id} netid = {netid!r}{replacing}")
    except httpx.RequestError as exc:
        raise SystemExit(f"ERROR: could not reach the API at {api_url} ({exc}). "
                         "Any user printed as 'set' above was updated; nothing after it was.")

    if args.apply:
        print(f"\nUpdated {len(to_write)} user(s).")
    else:
        print(f"\nWould update {len(to_write)} user(s). Dry run: re-run with --apply to write.")
    if warning:
        print("\n" + warning)


if __name__ == "__main__":
    try:
        main()
    except SystemExit as exc:
        # Every error exits with its message; show it in red on a terminal
        if isinstance(exc.code, str) and sys.stderr.isatty():
            exc.code = f"\033[31m{exc.code}\033[0m"
        raise
