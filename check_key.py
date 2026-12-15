"""Standalone Heroku API key checker (Python standard library only).

Run it on your own computer:   python check_key.py
It asks for your key (the typing is hidden), calls Heroku exactly like the bot does and
prints what Heroku answered. The key is only sent to api.heroku.com and is never stored.
"""
import getpass
import json
import re
import sys
import urllib.error
import urllib.request


def main() -> int:
    key = getpass.getpass("Paste your Heroku API key (hidden) and press Enter: ").strip().strip("`'\"").strip()
    if key.lower().startswith("bearer "):
        key = key[7:].strip()
    kind = ("HRKU token" if key.startswith("HRKU-")
            else "UUID" if re.fullmatch(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", key)
            else "unknown format")
    print(f"Key length: {len(key)} characters, format: {kind}")
    req = urllib.request.Request(
        "https://api.heroku.com/account",
        headers={"Accept": "application/vnd.heroku+json; version=3", "Authorization": f"Bearer {key}",
                 "User-Agent": "heroku-key-check"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
            print(f"\nHTTP {r.status}: the key WORKS. Account: {data.get('email')}")
            return 0
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        print(f"\nHTTP {e.code}: Heroku rejected the request.\nHeroku said: {body[:400]}")
        if e.code == 401:
            print("\nThis key is not valid for the Platform API. Create a new one with:\n"
                  '  heroku authorizations:create -d "bot"\nand copy the line that starts with "Token:" '
                  "(not the ID line).")
        return 1
    except Exception as e:
        print(f"\nCould not reach Heroku: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
