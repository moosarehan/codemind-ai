"""Domain models used by the service layer."""
from dataclasses import dataclass
from enum import Enum


class Role(str, Enum):
    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"


@dataclass
class User:
    id: int
    email: str
    password_hash: str
    role: Role
    is_active: bool = True

    @classmethod
    def from_row(cls, row) -> "User":
        return cls(id=row["id"], email=row["email"], password_hash=row["password_hash"],
                   role=Role(row["role"]), is_active=bool(row["is_active"]))


@dataclass
class StoredFile:
    id: int
    owner_id: int
    filename: str
    stored_name: str
    size_bytes: int
    content_type: str

    @classmethod
    def from_row(cls, row) -> "StoredFile":
        return cls(id=row["id"], owner_id=row["owner_id"], filename=row["filename"], stored_name=row["stored_name"],
                   size_bytes=row["size_bytes"], content_type=row["content_type"])
