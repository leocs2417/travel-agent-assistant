"""Strict, local JSON account storage. Readers see only complete replacements."""

import fcntl
import os
import re
import stat
import tempfile
from collections.abc import Callable
from pathlib import Path
from uuid import UUID, uuid4

from argon2 import PasswordHasher, Type, extract_parameters
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

HASHER = PasswordHasher(type=Type.ID)
MAX_CONFIG_BYTES = 1024 * 1024


class UserConfigError(Exception):
    pass


def normalize_username(value: str) -> str:
    name = value.strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{2,31}", name):
        raise ValueError(
            "Username must have 3–32 ASCII letters, digits, dots, underscores or dashes"
        )
    return name.lower()


def hash_password(password: str) -> str:
    if not 12 <= len(password) <= 1024:
        raise ValueError("Password must have 12–1024 characters")
    return HASHER.hash(password)


def verify_password(encoded: str, password: str) -> bool:
    try:
        return HASHER.verify(encoded, password)
    except (VerificationError, InvalidHashError):
        return False


class User(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    id: UUID
    username: str
    password_hash: str
    enabled: bool
    credential_version: int = Field(ge=1)

    @field_validator("username")
    @classmethod
    def canonical_name(cls, value: str) -> str:
        if normalize_username(value) != value:
            raise ValueError("Stored usernames must use canonical lowercase")
        return value

    @field_validator("password_hash")
    @classmethod
    def argon2id(cls, value: str) -> str:
        try:
            parameters = extract_parameters(value)
        except (InvalidHashError, ValueError) as exc:
            raise ValueError("Invalid Argon2id hash") from exc
        if parameters.type != Type.ID:
            raise ValueError("Invalid Argon2id hash")
        return value


class UserConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    users: list[User]

    @model_validator(mode="after")
    def unique_accounts(self) -> "UserConfig":
        if len({u.id for u in self.users}) != len(self.users) or len(
            {u.username for u in self.users}
        ) != len(self.users):
            raise ValueError("Duplicate user ID or username")
        return self


class UserStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self) -> UserConfig:
        # Reading on each protected operation detects replacements and invalid files.
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return UserConfig(users=[])
        except OSError as exc:
            raise UserConfigError("Cannot open user configuration") from exc

        try:
            with os.fdopen(fd, "rb") as source:
                info = os.fstat(source.fileno())
                if (
                    not stat.S_ISREG(info.st_mode)
                    or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) & 0o077
                ):
                    raise UserConfigError("User configuration must be owner-only")
                data = source.read(MAX_CONFIG_BYTES + 1)
                if len(data) > MAX_CONFIG_BYTES:
                    raise UserConfigError("User configuration exceeds size limit")
            return UserConfig.model_validate_json(data)
        except (OSError, ValidationError) as exc:
            raise UserConfigError("Invalid or unreadable user configuration") from exc

    def _update(self, change: Callable[[list[User]], None]) -> None:
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            lock = self.path.with_name(self.path.name + ".lock")
            fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "rb") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX)
                config = self.read()
                change(config.users)
                temporary = None
                try:
                    with tempfile.NamedTemporaryFile(
                        mode="wb", dir=self.path.parent, delete=False
                    ) as output:
                        temporary = Path(output.name)
                        data = config.model_dump_json(indent=2).encode() + b"\n"
                        if len(data) > MAX_CONFIG_BYTES:
                            raise UserConfigError(
                                "User configuration exceeds size limit"
                            )
                        output.write(data)
                        output.flush()
                        os.fsync(output.fileno())
                    os.replace(temporary, self.path)
                finally:
                    if temporary is not None:
                        temporary.unlink(missing_ok=True)
        except OSError as exc:
            raise UserConfigError("Cannot write user configuration") from exc

    def add(self, username: str, password: str) -> None:
        name = normalize_username(username)
        encoded = hash_password(password)

        def add_user(users: list[User]) -> None:
            if any(user.username == name for user in users):
                raise ValueError("Username already exists")
            users.append(
                User(
                    id=uuid4(),
                    username=name,
                    password_hash=encoded,
                    enabled=True,
                    credential_version=1,
                )
            )

        self._update(add_user)

    def change(
        self, username: str, *, enabled: bool | None = None, password: str | None = None
    ) -> None:
        name = normalize_username(username)
        encoded = hash_password(password) if password is not None else None

        def change_user(users: list[User]) -> None:
            for index, user in enumerate(users):
                if user.username == name:
                    active = enabled if enabled is not None else user.enabled
                    if active != user.enabled or encoded is not None:
                        users[index] = User(
                            id=user.id,
                            username=user.username,
                            password_hash=encoded or user.password_hash,
                            enabled=active,
                            credential_version=user.credential_version + 1,
                        )
                    return
            raise ValueError("Username does not exist")

        self._update(change_user)
