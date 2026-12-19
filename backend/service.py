import hashlib
from collections import Counter
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from . import repository as repo

Status = Literal["Pending", "Resolved"]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Login(Body):
    username: Literal["field", "office"]
    password: SecretStr = Field(min_length=1, max_length=256)


class Ticket(Body):
    model_config = ConfigDict(str_strip_whitespace=True)
    citizen: str = Field(min_length=2, max_length=80)
    mobile: str = Field(pattern=r"^[0-9]{10}$")
    ward_id: int = Field(gt=0, lt=100000)
    category: Literal[
        "Water supply",
        "Roads",
        "Streetlights",
        "Sanitation",
        "Drainage",
        "Transport",
        "Other",
    ]
    sentiment: Literal["Positive", "Neutral", "Negative"]
    notes: str = Field(min_length=5, max_length=1000)

    @field_validator("citizen")
    @classmethod
    def name(cls, v):
        import unicodedata

        if not any(c.isalpha() for c in v) or any(
            not (c.isalpha() or unicodedata.category(c).startswith("M") or c in " .’-'")
            for c in v
        ):
            raise ValueError("Use a citizen name with letters")
        return v


class Update(Body):
    status: Status
    version: int = Field(gt=0, lt=2**63)


def create(data, key, uid):
    digest = hashlib.sha256(data.model_dump_json().encode()).hexdigest()
    with repo.connect(True) as db:
        old = repo.find_request(db, uid, key)
        if old:
            if old["payload"] != digest:
                raise HTTPException(
                    409, "Request key already used with different details"
                )
            return dict(repo.get(db, old["id"])), False
        if not db.execute("SELECT 1 FROM wards WHERE id=?", (data.ward_id,)).fetchone():
            raise HTTPException(400, "Select a valid ward")
        id = repo.insert(db, data.model_dump(), uid, key, digest)
        return dict(repo.get(db, id)), True


def update(id, body, uid):
    with repo.connect(True) as db:
        row = repo.get(db, id)
        if not row:
            raise HTTPException(404, "Grievance not found")
        if body.version != row["version"]:
            raise HTTPException(
                409, "Another coordinator updated this case. Review the latest status."
            )
        if body.status != row["status"]:
            repo.change(db, id, uid, body.status)
        return dict(repo.get(db, id))


def analytics(ward):
    wards = repo.profile()["wards"]
    if ward is not None:
        wards = [w for w in wards if w["id"] == ward]
    if not wards:
        raise HTTPException(404, "Ward not found")
    data = repo.stats()

    def summarize(group):
        records = [r for r in data if r["ward_id"] in {w["id"] for w in group}]
        total = sum(r["n"] for r in records)
        resolved = sum(r["n"] for r in records if r["status"] == "Resolved")

        def pct(a, b):
            return round(100 * a / b, 1) if b else 0

        issues = Counter()
        for r in records:
            issues[r["category"]] += r["n"]
        return dict(
            total=total,
            resolved=resolved,
            pending=total - resolved,
            resolution=pct(resolved, total),
            outreach=pct(
                sum(w["reached"] for w in group), sum(w["voters"] for w in group)
            ),
            sentiment={
                s: pct(sum(r["n"] for r in records if r["sentiment"] == s), total)
                for s in ["Positive", "Neutral", "Negative"]
            },
            issues=dict(issues.most_common()),
        )

    return {**summarize(wards), "wards": [{**w, **summarize([w])} for w in wards]}
