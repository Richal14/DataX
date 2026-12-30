"""Trained model files. Only files written by this server are ever unpickled."""
from pathlib import Path

import joblib

from app.core.config import get_settings
from app.core.errors import NotFound
from app.models.entities import RiskModel


def path(model: RiskModel) -> Path:
    return get_settings().storage_dir / "models" / model.filename


def save(model: RiskModel, artifact: dict) -> None:
    path(model).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, path(model), compress=3)


def load(model: RiskModel) -> dict:
    if not path(model).is_file():
        raise NotFound("The stored model file is missing. Train the model again.")
    return joblib.load(path(model))


def delete(model: RiskModel) -> None:
    path(model).unlink(missing_ok=True)
