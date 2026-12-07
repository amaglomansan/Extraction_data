from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/Sante"
    data_dir: Path = Path("./data")

    ollama_url: str = "http://localhost:11434"
    gemma_model: str = "gemma4:e4b"
    gemma_timeout: float = 900
    gemma_think: bool = False

    lignes_par_segment: int = 0
    double_lecture: bool = False
    image_max_cote: int = 1800

    seuil_export: int = 50

    worker_integre: bool = True

    @property
    def dossier_images(self) -> Path:
        return self.data_dir / "images"

    @property
    def dossier_dataset(self) -> Path:
        return self.data_dir / "dataset"

    @property
    def dossier_exports(self) -> Path:
        return self.data_dir / "exports"


settings = Settings()
