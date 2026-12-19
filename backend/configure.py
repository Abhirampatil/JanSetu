"""Provision login hashes without putting passwords in command arguments or logs."""

import argparse
import os
import secrets
from getpass import getpass
from pathlib import Path
from tempfile import NamedTemporaryFile

from argon2 import PasswordHasher, Type

hasher = PasswordHasher(time_cost=3, memory_cost=32768, parallelism=1, type=Type.ID)


def ask(role):
    password = getpass(f"New {role} password (15–256 characters): ")
    if not 15 <= len(password.strip()) <= 256 or len(password) > 256:
        raise SystemExit("Choose a longer passphrase, up to 256 characters.")
    if getpass("Confirm password: ") != password:
        raise SystemExit("Passwords differ. No changes made.")
    return password


def generate(field, office):
    if field == office:
        raise ValueError("Choose different passwords for the two roles.")
    return {
        "COORDINATOR_HASH": hasher.hash(field),
        "VIEWER_HASH": hasher.hash(office),
        "JWT_SECRET": secrets.token_hex(32),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rotate",
        action="store_true",
        help="replace existing local credentials and signing key",
    )
    parser.add_argument(
        "--ci",
        action="store_true",
        help="generate inaccessible random accounts for disposable CI",
    )
    parser.add_argument(
        "--render",
        action="store_true",
        help="print fresh deployment secrets for a private dashboard",
    )
    args = parser.parse_args()
    target = Path(".env")
    if not args.render and target.exists() and not args.rotate:
        raise SystemExit(".env exists. To replace local credentials use --rotate.")
    if args.ci and (args.render or args.rotate):
        raise SystemExit("--ci is only for a new disposable environment.")
    if args.ci:
        values = generate(secrets.token_urlsafe(), secrets.token_urlsafe())
    else:
        if not os.isatty(0):
            raise SystemExit("Run in a private interactive terminal.")
        try:
            values = generate(ask("Coordinator (field)"), ask("Viewer (office)"))
        except ValueError as error:
            raise SystemExit(str(error)) from None
    if args.render:
        print("Private values for the hosting dashboard. Never share or commit these.")
        for name, value in values.items():
            print(f"{name}={value}")
        return
    # Literal single quotes preserve the dollar signs in Argon2 PHC strings.
    with NamedTemporaryFile(mode="w", dir=".", prefix=".env.", delete=False) as f:
        f.write("APP_ORIGIN=http://localhost:8080\n")
        for name, value in values.items():
            f.write(f"{name}='{value}'\n")
    os.replace(f.name, target)
    print("Private .env created with mode 0600. Restart the server to apply.")


if __name__ == "__main__":
    main()
