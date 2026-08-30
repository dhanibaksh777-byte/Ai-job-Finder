"""
AI Job Finder — Standalone Seed Script
Seeds the jobs table from the built-in dataset or an external CSV/JSON file.

Usage:
  python seed_jobs.py                          # Interactive: register + seed
  python seed_jobs.py --file jobs.csv          # Import from CSV
  python seed_jobs.py --file jobs.json         # Import from JSON
"""

import asyncio
import argparse
import csv
import json
import sys
import os

# Ensure the backend package is on the path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
load_dotenv()

from database import engine, Base, async_session
from models import User, UserProfile, Job
from dependencies import hash_password
from routers.jobs import SEED_JOBS_DATA, compute_match_score
from sqlalchemy import select, func


async def create_tables():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_or_create_user(session, email="demo@jobfinder.local", name="Demo User", password="password123"):
    result = await session.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if user:
        print(f"  Using existing user: {email}")
        return user

    user = User(
        name=name,
        email=email,
        password_hash=hash_password(password),
        company_name=None,
        country=None,
    )
    session.add(user)
    await session.flush()

    profile = UserProfile(user_id=user.id, user_skills=["Python", "React", "SQL"], experience_level="mid")
    session.add(profile)
    await session.flush()

    print(f"  Created user: {email} (password: {password})")
    return user


async def load_jobs_from_file(filepath: str) -> list[dict]:
    """Load job data from a CSV, JSON, or XLSX file."""
    ext = os.path.splitext(filepath)[1].lower()

    if ext == ".json":
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
            raise ValueError("JSON file must contain a list of job objects.")

    elif ext == ".csv":
        jobs = []
        with open(filepath, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                job = {
                    "title": row.get("title", row.get("Title", "")),
                    "company": row.get("company", row.get("Company", "")),
                    "location": row.get("location", row.get("Location", "")),
                    "skills_required": [
                        s.strip() for s in
                        row.get("skills_required", row.get("Skills", "")).split(";")
                        if s.strip()
                    ],
                    "experience_level": row.get("experience_level", row.get("Experience Level", "")),
                    "job_type": row.get("job_type", row.get("Job Type", "full-time")),
                    "description": row.get("description", row.get("Description", "")),
                    "source_url": row.get("source_url", row.get("Source URL", row.get("URL", ""))),
                }
                if job["title"] and job["company"]:
                    jobs.append(job)
        return jobs

    elif ext == ".xlsx":
        import openpyxl
        jobs = []
        wb = openpyxl.load_workbook(filepath, data_only=True)
        
        # Check if 'Internships' sheet exists, otherwise use active
        if 'Internships' in wb.sheetnames:
            ws = wb['Internships']
        else:
            ws = wb.active
        
        # Get headers
        headers = [str(cell.value).strip() if cell.value else f"Col{i}" for i, cell in enumerate(ws[1])]
        
        for row in ws.iter_rows(min_row=2, values_only=True):
            if not any(row):  # skip empty rows
                continue
                
            row_dict = dict(zip(headers, row))
            
            # Helper to get value ignoring case
            def get_val(keys_to_try, default=""):
                for key in keys_to_try:
                    for k, v in row_dict.items():
                        if k.lower() == key.lower():
                            return str(v).strip() if v else default
                return default
                
            job = {
                "title": get_val(["title", "internship"]),
                "company": get_val(["company"]),
                "location": get_val(["location"]),
                "skills_required": [
                    s.strip() for s in
                    get_val(["skills_required", "skills", "category"]).split(";")
                    if s.strip()
                ],
                "experience_level": get_val(["experience_level", "experience level"], "internship"),
                "job_type": get_val(["job_type", "job type"], "internship"),
                "description": get_val(["description", "category"]),
                "source_url": get_val(["source_url", "source url", "url", "apply"]),
            }
            if job["title"] and job["company"]:
                jobs.append(job)
        return jobs

    else:
        raise ValueError(f"Unsupported file format: {ext}. Use .csv, .json, or .xlsx")


async def seed(file_path: str = None):
    """Main seed function."""
    await create_tables()

    async with async_session() as session:
        try:
            user = await get_or_create_user(session)

            # Check existing jobs
            existing = await session.execute(
                select(func.count(Job.id)).where(Job.owner_id == user.id)
            )
            count = existing.scalar() or 0
            if count > 0:
                print(f"  User already has {count} jobs. Skipping seed.")
                await session.commit()
                return

            # Load data
            if file_path:
                print(f"  Loading jobs from: {file_path}")
                jobs_data = await load_jobs_from_file(file_path)
            else:
                print(f"  Using built-in dataset ({len(SEED_JOBS_DATA)} jobs)")
                jobs_data = SEED_JOBS_DATA

            # Get profile for scoring
            prof_result = await session.execute(
                select(UserProfile).where(UserProfile.user_id == user.id)
            )
            profile = prof_result.scalar_one_or_none()

            created = 0
            for jd in jobs_data:
                job = Job(
                    owner_id=user.id,
                    title=jd["title"],
                    company=jd["company"],
                    location=jd.get("location"),
                    skills_required=jd.get("skills_required", []),
                    experience_level=jd.get("experience_level"),
                    job_type=jd.get("job_type"),
                    description=jd.get("description"),
                    source_url=jd.get("source_url"),
                )

                if profile and profile.user_skills:
                    score, reasons = compute_match_score(
                        user_skills=profile.user_skills or [],
                        job_skills=job.skills_required or [],
                        user_exp=profile.experience_level,
                        job_exp=job.experience_level,
                        user_location=profile.preferred_location,
                        job_location=job.location,
                        user_job_type=profile.preferred_job_type,
                        job_type=job.job_type,
                    )
                    job.match_score = score
                    job.match_reasons = reasons

                session.add(job)
                created += 1

            await session.commit()
            print(f"\n  [SUCCESS] Seeded {created} jobs for user {user.email}")

        except Exception as e:
            await session.rollback()
            print(f"\n  [ERROR] Seed failed: {e}")
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed the AI Job Finder database")
    parser.add_argument("--file", type=str, help="Path to CSV or JSON file to import")
    args = parser.parse_args()

    print("\n--- AI Job Finder — Database Seeder ---\n")
    asyncio.run(seed(file_path=args.file))
    print("\n  Done.\n")
