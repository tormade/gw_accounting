from dataclasses import dataclass
from pathlib import Path

DATABASE_FILE_NAME = "getraenkeladen.db"


@dataclass(slots=True)
class AppConfig:
    """Pfade des Programms.

    ``base_dir`` liegt immer auf diesem PC (Sperre gegen Doppelstart, Protokoll,
    Updates, Arbeitsplatz-Einstellung). ``data_dir`` ist der gemeinsame
    Datenordner auf der NAS, wenn mehrere PCs mit derselben Datenbank arbeiten;
    ohne ihn liegt die Datenbank wie bisher unter ``base_dir/data``.
    """

    base_dir: Path
    data_dir: Path | None = None

    @property
    def shared(self) -> bool:
        return self.data_dir is not None

    @property
    def database_dir(self) -> Path:
        return self.data_dir if self.data_dir is not None else self.base_dir / "data"

    @property
    def database_path(self) -> Path:
        return self.database_dir / DATABASE_FILE_NAME

    @property
    def local_database_path(self) -> Path:
        """Die Datenbank dieses PCs (auch wenn gerade die gemeinsame benutzt wird)."""
        return self.base_dir / "data" / DATABASE_FILE_NAME

    @property
    def log_dir(self) -> Path:
        return self.base_dir / "data" / "logs"

    @property
    def datev_upload_dir(self) -> Path:
        """Standardordner fuer DATEV-Kopien, solange unter Einstellungen keiner gewaehlt ist.

        Im Mehrplatzbetrieb liegt er neben der gemeinsamen Datenbank, damit alle
        Rechnungen aller PCs in einem Ordner landen.
        """
        if self.data_dir is not None:
            return self.data_dir / "DATEV"
        return self.base_dir / "datev_upload"
