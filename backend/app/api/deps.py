"""Shared request dependencies."""
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import Conflict
from app.core.security import decode_token
from app.database.session import get_db
from app.models.entities import Dataset, User
from app.services import dataset_service, session_service

bearer = HTTPBearer(auto_error=False)
Db = Annotated[Session, Depends(get_db)]


def current_user(db: Db, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> User:
    key = decode_token(credentials.credentials) if credentials else None
    user = session_service.find(db, key) if key else None
    if user is None:
        raise HTTPException(401, "This session has ended. Upload a dataset to start a new one.", headers={"WWW-Authenticate": "Bearer"})
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def owned_dataset(dataset_id: int, db: Db, user: CurrentUser) -> Dataset:
    return dataset_service.get_owned(db, user, dataset_id)


OwnedDataset = Annotated[Dataset, Depends(owned_dataset)]


def analysed_dataset(dataset: OwnedDataset) -> Dataset:
    if dataset.status == "processing":
        raise Conflict("The dataset is still being analysed. Try again in a moment.")
    return dataset


AnalysedDataset = Annotated[Dataset, Depends(analysed_dataset)]
