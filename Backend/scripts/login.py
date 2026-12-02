#!/usr/bin/env python3
"""CLI helper to get a Supabase access token for testing the API (e.g. in Swagger UI).

Signs in directly against Supabase Auth using SUPABASE_URL and SUPABASE_ANON_KEY
from Backend/.env, then calls GET /api/auth/me on the FastAPI server.
Anonymous sign-ins are disabled.

Usage:
  python scripts/login.py --google-url
  python scripts/login.py --email driver@example.com
"""
import argparse
import getpass
import json
import sys
from pathlib import Path
from urllib.parse import urlencode

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Authenticate with Addis Fuel Tracker (no anonymous login).")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000", help="FastAPI base URL")
    parser.add_argument(
        "--redirect-to",
        default="http://localhost:3000/auth/callback",
        help="OAuth redirect URL (must be allowed in Supabase URL Configuration)",
    )
    parser.add_argument("--google-url", action="store_true", help="Print the Google OAuth login URL")
    parser.add_argument("--email", help="Registered user email")
    parser.add_argument("--password", help="Registered user password (prompted if omitted)")
    args = parser.parse_args()

    if not settings.supabase_url or not settings.supabase_anon_key:
        print("SUPABASE_URL and SUPABASE_ANON_KEY must be set in Backend/.env", file=sys.stderr)
        sys.exit(1)

    auth_base = f"{settings.supabase_url.rstrip('/')}/auth/v1"

    if args.google_url:
        query = urlencode({"provider": "google", "redirect_to": args.redirect_to})
        print("Open this Google OAuth URL in your browser:")
        print(f"{auth_base}/authorize?{query}")
        return

    email = args.email or input("Email: ").strip()
    password = args.password or getpass.getpass("Password: ")

    with httpx.Client(timeout=15.0) as client:
        res = client.post(
            f"{auth_base}/token",
            params={"grant_type": "password"},
            headers={"apikey": settings.supabase_anon_key},
            json={"email": email, "password": password},
        )
        if res.status_code >= 400:
            print(f"Login failed ({res.status_code}): {res.text}", file=sys.stderr)
            sys.exit(1)

        token_data = res.json()
        access_token = token_data["access_token"]
        print("\nLogin successful!")
        print(f"User ID: {(token_data.get('user') or {}).get('id')}")
        print(f"Access Token (paste into Swagger Authorize):\n{access_token}\n")

        api_url = args.api_url.rstrip("/")
        try:
            me_res = client.get(
                f"{api_url}/api/auth/me",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            print("GET /api/auth/me ->", me_res.status_code, json.dumps(me_res.json(), indent=2))
        except httpx.HTTPError as exc:
            print(f"Could not reach API at {api_url}: {exc}", file=sys.stderr)


if __name__ == "__main__":
    main()
