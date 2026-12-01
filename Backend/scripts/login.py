#!/usr/bin/env python3
"""CLI helper for Addis Fuel Tracker authentication (Google OAuth URL or registered email/password).

Anonymous sign-ins are disabled.

Usage:
  python scripts/login.py --google-url
  python scripts/login.py --email driver@example.com --password secret
"""
import argparse
import getpass
import json
import sys
import httpx


def main() -> None:
    parser = argparse.ArgumentParser(description="Authenticate with Addis Fuel Tracker (no anonymous login).")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000", help="FastAPI base URL")
    parser.add_argument("--google-url", action="store_true", help="Print the Google OAuth login URL")
    parser.add_argument("--email", help="Registered user email")
    parser.add_argument("--password", help="Registered user password")
    args = parser.parse_args()

    api_url = args.api_url.rstrip("/")

    with httpx.Client(timeout=15.0) as client:
        if args.google_url:
            res = client.get(f"{api_url}/api/auth/google/url")
            if res.status_code >= 400:
                print(f"Error ({res.status_code}): {res.text}", file=sys.stderr)
                sys.exit(1)
            print("Open this Google OAuth URL in your browser:")
            print(res.json()["url"])
            return

        email = args.email or input("Email: ").strip()
        password = args.password or getpass.getpass("Password: ")
        res = client.post(
            f"{api_url}/api/auth/login",
            json={"email": email, "password": password},
        )

        if res.status_code >= 400:
            print(f"Login failed ({res.status_code}): {res.text}", file=sys.stderr)
            sys.exit(1)

        token_data = res.json()
        access_token = token_data["access_token"]
        print("\nLogin successful!")
        print(f"User ID: {token_data.get('user_id')}")
        print(f"Access Token (paste into Swagger Authorize):\n{access_token}\n")

        me_res = client.get(
            f"{api_url}/api/auth/me",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        print("GET /api/auth/me ->", me_res.status_code, json.dumps(me_res.json(), indent=2))


if __name__ == "__main__":
    main()
