#!/usr/bin/env python3
"""Fetch the freshest emailed verification code from Gmail (read-only).

Reads the Hermes google_token (gmail.readonly scope), searches the newest
messages matching a Gmail query, and prints the LAST code-like token found in
them. The code is the only thing printed to stdout (never the message body), so
an orchestrating engine can capture it without leaking mail contents to logs.

Exit codes: 0 = code printed; 3 = no code found yet (caller should retry).

Usage: fetch_code.py --query "newer_than:2h subject:(verification)" [--regex 'REGEX'] [--index N]
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
DEFAULT_TOKEN = Path(
    os.path.expanduser("~/.hermes/google_token.json")
)


def _load_credentials(token_path: Path):
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request

    creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
    return creds


def _codes_from_message(service, message_id: str, pattern: re.Pattern) -> list[str]:
    msg = (
        service.users()
        .messages()
        .get(userId="me", id=message_id, format="full")
        .execute()
    )
    payload = msg.get("payload") or {}
    parts = payload.get("parts") or []
    snippet = msg.get("snippet") or ""
    texts = [snippet]
    # multi-part: gather text/plain + text/html bodies
    def walk(node):
        if node.get("mimeType") == "text/plain" and node.get("body", {}).get("data"):
            import base64
            texts.append(base64.urlsafe_b64decode(node["body"]["data"])
                         .decode("utf-8", "ignore"))
        for child in node.get("parts") or []:
            walk(child)
    for part in parts:
        walk(part)
    body = payload.get("body", {}).get("data")
    if body and payload.get("mimeType") == "text/plain":
        import base64
        texts.append(base64.urlsafe_b64decode(body).decode("utf-8", "ignore"))
    codes = []
    for text in texts:
        codes.extend(pattern.findall(text or ""))
    return codes


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", required=True, help="Gmail search query")
    parser.add_argument("--regex", default=r"\b([A-Za-z0-9]{6,10})\b")
    parser.add_argument("--index", type=int, default=0, help="0 = last match (default)")
    parser.add_argument("--token", default=str(DEFAULT_TOKEN))
    parser.add_argument("--max", type=int, default=10)
    args = parser.parse_args(argv)

    try:
        import googleapiclient.discovery as discovery
    except Exception as exc:  # pragma: no cover
        print(f"DEP_ERROR: {exc}", file=sys.stderr)
        return 2

    creds = _load_credentials(Path(args.token))
    service = discovery.build("gmail", "v1", credentials=creds, cache_discovery=False)
    try:
        results = (
            service.users().messages()
            .list(userId="me", q=args.query, maxResults=args.max)
            .execute()
        )
    except Exception as exc:
        print(f"GMAIL_ERROR: {exc}", file=sys.stderr)
        return 2

    messages = results.get("messages") or []
    pattern = re.compile(args.regex)
    all_codes: list[str] = []
    for meta in messages:
        try:
            all_codes.extend(_codes_from_message(service, meta["id"], pattern))
        except Exception:
            continue
    # oldest-of-newest ordering: strip surrounding code wrappers, prefer the tail
    if not all_codes:
        print("NO_CODE")
        return 3
    chosen = all_codes[args.index] if -len(all_codes) <= args.index < len(all_codes) \
        else all_codes[-1]
    # safety: only emit a bounded alphanumeric token
    chosen = re.sub(r"[^A-Za-z0-9]", "", chosen)[-10:]
    print(chosen)
    return 0


if __name__ == "__main__":
    sys.exit(main())