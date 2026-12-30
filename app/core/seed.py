from sqlalchemy import select

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import get_db
from app.models.school import School
from app.models.user import User, UserRole


def seed_superadmin() -> None:
    db = next(get_db())
    try:
        user = db.scalar(select(User).where(User.username == settings.superadmin_username))
        if user is None:
            school = db.scalar(select(School).where(School.slug == "al-khwarizmi"))
            if school is None:
                school = School(name="Al-Khwarizmi Specialized School", slug="al-khwarizmi")
                db.add(school)
                db.flush()

            db.add(
                User(
                    school_id=school.id,
                    username=settings.superadmin_username,
                    full_name="Platform SuperAdmin",
                    password_hash=hash_password(settings.superadmin_password),
                    role=UserRole.SUPERADMIN,
                    is_active=True,
                    must_change_password=True,
                )
            )
            db.commit()
            print(f"Seeded SuperAdmin account: {settings.superadmin_username}")
        else:
            print(f"SuperAdmin account already exists: {settings.superadmin_username}")
    finally:
        db.close()


if __name__ == "__main__":
    seed_superadmin()
