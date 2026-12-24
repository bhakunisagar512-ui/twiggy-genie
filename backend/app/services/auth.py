import secrets
from datetime import datetime, timedelta, timezone
import bcrypt
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..core.config import get_settings
from ..core.errors import DomainError
from ..models import Address, User
from . import guardrails
from .eta import CITY_CENTERS


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode()[:72], bcrypt.gensalt(get_settings().bcrypt_rounds)).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode()[:72], hashed.encode())
    except ValueError:
        return False


def create_token(user_id: str, minutes: int | None = None) -> str:
    s = get_settings()
    exp = datetime.now(timezone.utc) + timedelta(minutes=minutes if minutes is not None else s.access_token_expire_minutes)
    return jwt.encode({"sub": user_id, "exp": exp, "iat": datetime.now(timezone.utc)}, s.jwt_secret_key, algorithm=s.jwt_algorithm)


def user_from_token(db: Session, token: str) -> User:
    s = get_settings()
    try:
        payload = jwt.decode(token, s.jwt_secret_key, algorithms=[s.jwt_algorithm])
    except jwt.ExpiredSignatureError:
        raise DomainError("TOKEN_EXPIRED", "Token expired", 401)
    except jwt.PyJWTError:
        raise DomainError("INVALID_TOKEN", "Invalid token", 401)
    user = db.get(User, payload.get("sub"))
    if not user:
        raise DomainError("INVALID_TOKEN", "Unknown user", 401)
    return user


def add_default_address(db: Session, user: User, city: str, line1: str = "", lat=None, lng=None) -> Address:
    c = CITY_CENTERS.get(city.lower(), CITY_CENTERS["bengaluru"])
    for a in user.addresses:
        a.is_default = False
    addr = Address(user_id=user.id, city=city, line1=line1 or f"Central {city}", lat=lat if lat is not None else c[0],
                   lng=lng if lng is not None else c[1], is_default=True)
    db.add(addr)
    return addr


def create_user(db: Session, email: str, password: str, name: str = "", diet: str = "veg",
                allergens=None, city: str = "Bengaluru", budget: int | None = None, is_eval=False) -> User:
    diet = guardrails.normalize_diet(diet)
    if diet not in guardrails.DIETS:
        raise DomainError("INVALID_DIET", f"diet must be one of {guardrails.DIETS}", 422)
    if db.scalar(select(User).where(User.email == email.lower())):
        raise DomainError("EMAIL_TAKEN", "Email already registered", 409)
    user = User(email=email.lower(), password_hash=hash_password(password), name=name, diet=diet,
                allergens=guardrails.normalize_allergens(allergens), city=city, default_budget=budget, is_eval=is_eval)
    db.add(user)
    db.flush()
    add_default_address(db, user, city)
    db.commit()
    return user


def create_eval_user(db: Session, diet, allergens, city, budget) -> User:
    return create_user(db, f"eval-{secrets.token_hex(8)}@eval.twiggy.local", secrets.token_urlsafe(24),
                       name="Eval User", diet=diet, allergens=allergens, city=city or "Bengaluru",
                       budget=budget, is_eval=True)
