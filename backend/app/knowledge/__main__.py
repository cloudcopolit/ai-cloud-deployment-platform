"""`python -m app.knowledge`: bring the stored passages in step with the guide of this version. Runs
after every migration; the worker adds the vectors."""

from app.db.session import SessionLocal
from app.knowledge.store import sync

if __name__ == "__main__":
    with SessionLocal() as db:
        written, gone = sync(db)
    print(f"knowledge: {written} passage(s) written, {gone} removed")
