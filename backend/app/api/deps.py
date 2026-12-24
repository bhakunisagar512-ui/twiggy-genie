from fastapi import Depends, Header
from sqlalchemy.orm import Session
from ..core.db import get_db
from ..core.errors import DomainError
from ..models import User
from ..services import auth


def current_user(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> User:
    if not authorization.lower().startswith("bearer "):
        raise DomainError("UNAUTHORIZED", "Missing bearer token", 401)
    return auth.user_from_token(db, authorization[7:].strip())
