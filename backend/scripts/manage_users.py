"""Run with uv run python -m scripts.manage_users from backend/."""

import argparse
import sys
import warnings
from getpass import GetPassWarning, getpass
from typing import Never

from app.config import Settings
from app.users import UserConfigError, UserStore


def confirmed_password() -> str:
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        first = getpass("Password: ")
        second = getpass("Confirm password: ")
    if first != second:
        raise ValueError("Passwords do not match")
    return first


class UserCommandParser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        super().error("Invalid command or arguments. Use --help.")


def main() -> int:
    parser = UserCommandParser(description="Manage preconfigured local accounts")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    for command in ("add", "reset-password", "disable", "enable"):
        commands.add_parser(command).add_argument("username")
    args = parser.parse_args()
    try:
        store = UserStore(Settings().user_file)
        if args.command == "list":
            for user in store.read().users:
                state = "enabled" if user.enabled else "disabled"
                print(user.username, state)
        elif args.command == "add":
            store.add(args.username, confirmed_password())
        elif args.command == "reset-password":
            store.change(args.username, password=confirmed_password())
        else:
            store.change(args.username, enabled=args.command == "enable")
    except (
        ValueError,
        UserConfigError,
        GetPassWarning,
        EOFError,
        KeyboardInterrupt,
    ) as exc:
        message = (
            exc
            if isinstance(exc, (ValueError, UserConfigError))
            else "Password input cancelled or unavailable"
        )
        print(message, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
