from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from .config import AppConfig
from .migrations import run_migrations
from .models import Base
from .services.backup_service import create_startup_backup
from .services.company_profile_service import ensure_company_profile_seeded
from .services.settings_service import ensure_default_product_units


def _create_engine(db_path):
    """Erzeugt eine SQLite-Engine, die auch aus Hintergrund-Threads sicher nutzbar ist.

    Die UI laedt Kundendaten, Import und Belege in ``BackgroundTask``-Threads. Ohne
    ``check_same_thread=False`` kann derselbe SQLite-Handle threaduebergreifend genutzt
    werden und den Prozess zum Absturz bringen. Jede Session zieht aus dem Pool eine
    eigene Verbindung, deshalb ist das gefahrlos.
    """
    return create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )


def bootstrap_database(config: AppConfig) -> None:
    db_path = config.database_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    create_startup_backup(db_path)
    engine = _create_engine(db_path)
    Base.metadata.create_all(engine)
    run_migrations(engine)
    _seed_defaults(engine)


def create_session_factory(config: AppConfig) -> sessionmaker:
    engine = _create_engine(config.database_path)
    return sessionmaker(bind=engine)


def _seed_defaults(engine) -> None:
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    try:
        ensure_default_product_units(session)
        ensure_company_profile_seeded(session)
    finally:
        session.close()
