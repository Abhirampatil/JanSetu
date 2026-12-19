import os
import re
import sqlite3
from contextlib import contextmanager


def safe_notes(notes):
    # Also redact phone-like digit strings in unstructured notes.
    return re.sub(r"(?:\d[ .()-]*){9,}\d", "[number removed]", notes)


@contextmanager
def connect(write=False):
    db = sqlite3.connect(os.getenv("DB_PATH", "jansetu.db"), timeout=8)
    db.row_factory = sqlite3.Row
    db.create_function("safe_notes", 1, safe_notes)
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
    finally:
        db.close()


def rows(db, sql, args=()):
    return [dict(row) for row in db.execute(sql, args)]


def profile():
    with connect() as db:
        data = rows(db, "SELECT * FROM profile")[0]
        wards = rows(
            db, "SELECT * FROM wards WHERE profile_id=? ORDER BY id", (data["id"],)
        )
        return {
            **data,
            "wards": wards,
            **{k: sum(w[k] for w in wards) for k in ("voters", "booths", "reached")},
        }


def provision(hashes):
    with connect(True) as db:
        db.executemany(
            "UPDATE users SET password_hash=? WHERE username=?",
            [(value, name) for name, value in hashes.items()],
        )


def user(username):
    with connect() as db:
        return db.execute(
            "SELECT * FROM users WHERE username=?", (username,)
        ).fetchone()


def stats():
    with connect() as db:
        return rows(
            db,
            """SELECT ward_id,category,sentiment,status,count(*) n
        FROM grievances GROUP BY ward_id,category,sentiment,status""",
        )


fields = "g.id,citizen,'******' || substr(mobile,-4) AS mobile,ward_id,w.name ward,category,sentiment,safe_notes(notes) AS notes,status,created,version"
source = " FROM grievances g JOIN wards w ON w.id=g.ward_id "


def search(q, ward, status, page, size):
    where = " WHERE (instr(lower(citizen),lower(?)) OR instr(lower(w.name),lower(?)))"
    params = [q, q]
    if ward is not None:
        where += " AND ward_id=?"
        params.append(ward)
    if status:
        where += " AND status=?"
        params.append(status)
    with connect() as db:
        db.execute("BEGIN")
        total = db.execute("SELECT count(*)" + source + where, params).fetchone()[0]
        items = rows(
            db,
            "SELECT "
            + fields
            + source
            + where
            + " ORDER BY g.id DESC LIMIT ? OFFSET ?",
            [*params, size, (page - 1) * size],
        )
        return {"total": total, "items": items, "page": page, "size": size}


def get(db, id):
    return db.execute("SELECT " + fields + source + " WHERE g.id=?", (id,)).fetchone()


def find_request(db, uid, key):
    return db.execute(
        "SELECT id,payload FROM grievances WHERE author=? AND request_key=?", (uid, key)
    ).fetchone()


def insert(db, data, uid, key, payload):
    id = db.execute(
        """INSERT INTO grievances(citizen,mobile,ward_id,category,sentiment,notes,author,request_key,payload)
    VALUES(:citizen,:mobile,:ward_id,:category,:sentiment,:notes,:author,:key,:payload)""",
        dict(data, author=uid, key=key, payload=payload),
    ).lastrowid
    event(db, id, uid, "Pending")
    return id


def event(db, id, uid, status):
    db.execute(
        "INSERT INTO events(grievance_id,actor,status) VALUES(?,?,?)", (id, uid, status)
    )


def change(db, id, uid, status):
    db.execute(
        "UPDATE grievances SET status=?,version=version+1 WHERE id=?", (status, id)
    )
    event(db, id, uid, status)


def history(id):
    with connect() as db:
        return rows(
            db,
            """SELECT e.status,e.at,u.username FROM events e JOIN users u ON e.actor=u.id
        WHERE grievance_id=? ORDER BY e.id DESC""",
            (id,),
        )
