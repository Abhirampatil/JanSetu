from pathlib import Path
from random import Random

from .repository import connect

wards = [
    ("Model Colony", 32800, 36, 24600),
    ("Aundh", 42100, 46, 34400),
    ("Bopodi", 28400, 31, 15800),
    ("Gokhalenagar", 36800, 40, 24600),
    ("Khadki", 31600, 34, 18700),
    ("Shivajinagar", 39200, 43, 30600),
    ("Wakdewadi", 24700, 27, 15600),
    ("Pashan", 35700, 39, 27000),
]
issues = {
    "Water supply": "Low pressure in the morning near the community hall.",
    "Roads": "Potholes at the junction near the market.",
    "Sanitation": "Waste collection missed the last two rounds.",
    "Streetlights": "Lamp outside the bus stop needs a replacement.",
    "Drainage": "Standing water at the crossing after rain.",
    "Transport": "Bus stop shelter requires repairs.",
}


def seed():
    with connect() as db:
        db.executescript(Path(__file__).with_name("schema.sql").read_text())
        db.execute("BEGIN IMMEDIATE")
        if "password_hash" not in {
            r["name"] for r in db.execute("PRAGMA table_info(users)")
        }:
            db.execute("ALTER TABLE users ADD COLUMN password_hash TEXT")
        db.execute(
            "INSERT OR IGNORE INTO profile VALUES(1,'Siddharth Shirole','Shivajinagar','Pune')"
        )
        db.executemany(
            "INSERT OR IGNORE INTO users(id, username, role) VALUES(?,?,?)",
            [(1, "field", "Coordinator"), (2, "office", "Viewer")],
        )
        rng = Random(42)
        for i, (name, *counts) in enumerate(wards, 1):
            db.execute(
                "INSERT OR IGNORE INTO wards VALUES(?,1,?,?,?,?)", (i, name, *counts)
            )
        for n in range(184):
            w = rng.randint(1, 8)
            category = (
                rng.choice(list(issues)) if rng.random() < 0.58 else list(issues)[w % 6]
            )
            sentiment = rng.choices(["Positive", "Neutral", "Negative"], [32, 40, 28])[
                0
            ]
            status = (
                "Resolved" if rng.random() < (0.36 if w == 3 else 0.75) else "Pending"
            )
            citizen = (
                rng.choice(
                    [
                        "Asha",
                        "Rohan",
                        "Meera",
                        "Arjun",
                        "Tara",
                        "Ishaan",
                        "Anaya",
                        "Om",
                        "Kiran",
                        "Neha",
                    ]
                )
                + " "
                + rng.choice(
                    ["Patil", "Joshi", "Rao", "Shah", "Kale", "Kulkarni", "Jadhav"]
                )
            )
            age = f"-{(184 - n) * 4} hours"
            cur = db.execute(
                """INSERT OR IGNORE INTO grievances(citizen,mobile,ward_id,category,sentiment,notes,status,created,author,request_key,payload)
            VALUES(?,?,?,?,?,?,?,datetime('now',?),1,?,'seed')""",
                (
                    citizen,
                    f"000000{n:04d}",
                    w,
                    category,
                    sentiment,
                    issues[category],
                    status,
                    age,
                    f"seed:{n}",
                ),
            )
            if cur.rowcount:
                db.execute(
                    "INSERT INTO events(grievance_id,actor,status,at) VALUES(?,1,'Pending',datetime('now',?))",
                    (cur.lastrowid, age),
                )
                if status == "Resolved":
                    db.execute(
                        "INSERT INTO events(grievance_id,actor,status,at) VALUES(?,1,'Resolved',datetime('now',?,'+3 hours'))",
                        (cur.lastrowid, age),
                    )


if __name__ == "__main__":
    seed()
