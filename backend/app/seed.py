"""Fills the database with SYNTHETIC demo data only (made-up names, example.org emails).

  python -m app.seed
Safe to run twice: it does nothing if cycles already exist.
"""
import random
from datetime import date, timedelta

from sqlalchemy import select

from . import admission_service as adm
from . import alumni_service as alu
from .db import Base, get_engine, new_session
from .models import Cycle, Student
from .utils import utcnow

FIRST = ["Aarav", "Diya", "Kavin", "Meena", "Ishaan", "Lakshmi", "Rohan", "Sana", "Tarun",
         "Uma", "Vikram", "Yazhini", "Arjun", "Bhavya", "Charan", "Deepa"]
LAST = ["Raman", "Iyer", "Kumar", "Nair", "Patel", "Das", "Menon", "Rao", "Singh", "Joseph"]
PROGRAMS = ["B.Sc Computer Science", "B.Com", "B.A Economics", "B.Tech Information Technology"]
# Same company, written the way different people write it.
COMPANY_SPELLINGS = [
    ["Acme Pvt. Ltd.", "ACME Private Limited", "Acme"],
    ["Globex Corporation", "Globex Corp.", "GLOBEX"],
    ["Initech Limited", "Initech", "The Initech Company"],
]
TITLES = ["Software Engineer", "Data Analyst", "Support Lead", "Product Associate"]


def main():
    Base.metadata.create_all(get_engine())
    db = new_session()
    if db.execute(select(Cycle)).first():
        print("Database already has data, nothing to do.")
        return
    rng = random.Random(7)
    now = utcnow()
    cycles = [
        adm.create_cycle(db, 2025, "Intake 2025", now - timedelta(days=400), now + timedelta(days=30)),
        adm.create_cycle(db, 2026, "Intake 2026", now - timedelta(days=5), now + timedelta(days=60)),
    ]
    db.commit()

    for cycle, count in ((cycles[0], 40), (cycles[1], 24)):
        submitted = []
        for i in range(count):
            first, last = rng.choice(FIRST), rng.choice(LAST)
            email = f"{first}.{last}.{cycle.year}.{i}@example.org".lower()
            app = adm.create_draft(db, cycle.id, f"{first} {last}", email,
                                   {"program": rng.choice(PROGRAMS),
                                    "phone": f"90000{rng.randint(10000, 99999)}"})
            db.commit()
            if i % 9 != 8:          # every ninth applicant leaves a draft
                adm.submit(db, app)
                db.commit()
                submitted.append(app.id)
        shortlist = submitted[: len(submitted) * 2 // 3]
        adm.decide(db, shortlist, "shortlist", None, "seed")
        adm.decide(db, shortlist[: len(shortlist) // 2], "select", "Strong interview", "seed")
        adm.decide(db, shortlist[len(shortlist) // 2: len(shortlist) // 2 + 3], "reject",
                   "Did not meet the interview bar", "seed")
        adm.decide(db, submitted[len(shortlist): len(shortlist) + 3], "reject",
                   "Incomplete documents", "seed")
        db.commit()

    # the 2025 cycle is finished: close it
    cycles[0].closes_at = now - timedelta(days=200)
    db.commit()

    # alumni: students from the 2025 cycle, each with a career written with mixed spellings
    students = db.execute(select(Student).where(Student.cycle_id == cycles[0].id)
                          .order_by(Student.id).limit(9)).scalars().all()
    for index, student in enumerate(students):
        alumnus = alu.create_alumnus(db, student.name, student.email, student.id)
        spellings = COMPANY_SPELLINGS[index % len(COMPANY_SPELLINGS)]
        alu.add_career(db, alumnus, spellings[index % 3], rng.choice(TITLES),
                       date(2024, 7, 1), None, "placement" if index % 2 == 0 else "referral")
        if index % 3 == 0:  # an earlier job, already ended
            alu.add_career(db, alumnus, "Hooli Inc", "Intern", date(2023, 6, 1),
                           date(2023, 12, 31), "self_reported")
    db.commit()
    print("Seeded: 2 cycles, applications, students and alumni (synthetic data).")


if __name__ == "__main__":
    main()
