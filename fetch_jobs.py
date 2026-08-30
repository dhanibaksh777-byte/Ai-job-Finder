"""
Fetches REAL, live job listings from the Remotive public API (no API key
needed) and inserts them into the `jobs` table. Replaces the CSV-import
approach entirely — no file, no encoding issues.

Usage:
    python fetch_jobs.py
    python fetch_jobs.py "python"      # optional search keyword
"""
import sys
import requests

from app.database import SessionLocal, Base, engine
from app.models.job import Job

REMOTIVE_URL = "https://remotive.com/api/remote-jobs"


def main(search: str | None = None):
    Base.metadata.create_all(bind=engine)

    params = {"search": search} if search else {}
    resp = requests.get(REMOTIVE_URL, params=params, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    jobs_raw = data.get("jobs", [])

    print(f"Fetched {len(jobs_raw)} real jobs from Remotive.")

    db = SessionLocal()
    inserted = 0

    for j in jobs_raw:
        # Remotive gives tags as a list already — that's our skills_required.
        skills = j.get("tags") or []
        # description comes as HTML — strip tags crudely for cleanliness.
        import re
        raw_desc = j.get("description") or ""
        clean_desc = re.sub("<[^<]+?>", " ", raw_desc)
        clean_desc = " ".join(clean_desc.split())[:1000]  # trim to keep it readable

        job = Job(
            title=j.get("title") or "Untitled",
            company=j.get("company_name"),
            location=j.get("candidate_required_location") or "Remote",
            skills_required=skills,
            experience_level=j.get("job_type"),  # remotive doesn't give exp level; reuse job_type as a hint
            job_type=j.get("job_type"),
            description=clean_desc,
            source_url=j.get("url"),
        )
        db.add(job)
        inserted += 1

    db.commit()
    db.close()
    print(f"Done. Inserted {inserted} real jobs into the database.")


if __name__ == "__main__":
    keyword = sys.argv[1] if len(sys.argv) > 1 else None
    main(keyword)