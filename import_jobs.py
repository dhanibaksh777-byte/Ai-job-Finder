"""
One-time importer: reads a jobs CSV (LinkedIn dataset) and inserts rows
into the `jobs` table. Adjust COLUMN_MAP below if your CSV's column
names differ from the guesses here — print(df.columns) will show you
the real names on first run if it errors.

Usage:
    python import_jobs.py data/jobs.csv
"""
import sys
import pandas as pd

from app.database import SessionLocal, Base, engine
from app.models.job import Job

# Map: our Job field -> CSV column name. Edit the right-hand side to match
# your actual CSV headers (run once, check the printed columns if it fails).
COLUMN_MAP = {
    "title": "title",
    "company": "company",
    "location": "location",
    "experience_level": "experience_level",
    "job_type": "job_type",
    "description": "description",
    "source_url": "job_url",
    "skills_required": "skills",  # expected to be a comma-separated string
}


def main(csv_path: str):
    Base.metadata.create_all(bind=engine)  # ensure jobs table exists

    if csv_path.endswith(".xlsx"):
        df = pd.read_excel(csv_path)
    else:
        try:
            df = pd.read_csv(csv_path, encoding="utf-8")
        except UnicodeDecodeError:
            df = pd.read_csv(csv_path, encoding="latin-1")
    print("CSV columns found:", list(df.columns))

    db = SessionLocal()
    inserted = 0
    skipped = 0

    for _, row in df.iterrows():
        try:
            skills_raw = row.get(COLUMN_MAP["skills_required"], "")
            if pd.isna(skills_raw):
                skills_raw = ""
            skills = [s.strip() for s in str(skills_raw).split(",") if s.strip()]

            job = Job(
                title=str(row.get(COLUMN_MAP["title"], "")).strip() or "Untitled",
                company=str(row.get(COLUMN_MAP["company"], "")).strip() or None,
                location=str(row.get(COLUMN_MAP["location"], "")).strip() or None,
                experience_level=str(row.get(COLUMN_MAP["experience_level"], "")).strip() or None,
                job_type=str(row.get(COLUMN_MAP["job_type"], "")).strip() or None,
                description=str(row.get(COLUMN_MAP["description"], "")).strip() or None,
                source_url=str(row.get(COLUMN_MAP["source_url"], "")).strip() or None,
                skills_required=skills,
            )
            db.add(job)
            inserted += 1
        except Exception as e:
            print("Skipped a row:", e)
            skipped += 1

    db.commit()
    db.close()
    print(f"Done. Inserted {inserted} jobs, skipped {skipped}.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python import_jobs.py <path_to_csv>")
        sys.exit(1)
    main(sys.argv[1])
