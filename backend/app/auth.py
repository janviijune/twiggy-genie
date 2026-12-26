import hashlib
import secrets
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, StringConstraints
from pydantic import field_serializer, field_validator, model_validator

from backend.app.database import Database, get_database
from backend.app.food_rules import normalize_allergens

router = APIRouter(prefix="/api")
bearer = HTTPBearer(auto_error=False)
hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
dummy_hash = hasher.hash(secrets.token_urlsafe(32))

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
Allergen = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Budget = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
Connection = Annotated[Database, Depends(get_database, scope="function")]


class EvalProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet: Diet
    allergens: list[Allergen] = Field(max_length=32)
    city: City
    budget: Budget

    @field_validator("allergens")
    @classmethod
    def canonical_allergens(cls, allergens: list[str]) -> list[str]:
        return normalize_allergens(allergens)

    @field_serializer("budget", when_used="json")
    def serialize_budget(self, value: Decimal) -> float:
        return float(value)


class ProfileUpdate(EvalProfile):
    address: Address
    delivery_lat: float | None = Field(default=None, ge=-90, le=90)
    delivery_lng: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def validate_coordinates(self):
        if (self.delivery_lat is None) != (self.delivery_lng is None):
            raise ValueError("Provide both delivery coordinates or neither.")
        return self


class Signup(ProfileUpdate):
    email: EmailStr
    password: Annotated[SecretStr, Field(min_length=8, max_length=128)]


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: Annotated[SecretStr, Field(min_length=1, max_length=128)]


class Profile(EvalProfile):
    address: str | None
    delivery_lat: float | None = None
    delivery_lng: float | None = None


class Token(BaseModel):
    token: str


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def new_session(database: Database, user_id: UUID, *, days: int) -> Token:
    token = secrets.token_urlsafe(32)
    database.execute(
        """INSERT INTO sessions (token_hash, user_id, expires_at)
           VALUES (%s, %s, now() + make_interval(days => %s))""",
        (token_hash(token), user_id, days),
    )
    return Token(token=token)


def create_user(
    database: Database, profile: EvalProfile, email: str | None = None,
    password_hash: str | None = None, address: str | None = None,
    delivery_lat: float | None = None, delivery_lng: float | None = None,
) -> UUID:
    user_id = uuid4()
    user = database.execute(
        """INSERT INTO users (id, email, password_hash, address, city, diet, allergens, budget,
                              delivery_lat, delivery_lng)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (email) DO NOTHING RETURNING id""",
        (user_id, email, password_hash, address, profile.city, profile.diet,
         profile.allergens, profile.budget, delivery_lat, delivery_lng),
    ).fetchone()
    if user is None:
        raise HTTPException(409, "An account with that email already exists.")
    return user_id


def unauthorized(message: str) -> HTTPException:
    return HTTPException(401, message, headers={"WWW-Authenticate": "Bearer"})


def user_id_for_token(database: Database, token: str) -> UUID:
    session = database.execute(
        "SELECT user_id FROM sessions WHERE token_hash = %s AND expires_at > now()",
        (token_hash(token),),
    ).fetchone()
    if session is None:
        raise unauthorized("Invalid or expired bearer token.")
    return session["user_id"]


def authenticated_user(
    database: Connection,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> UUID:
    if credentials is None:
        raise unauthorized("A bearer token is required.")
    return user_id_for_token(database, credentials.credentials)


CurrentUser = Annotated[UUID, Depends(authenticated_user)]


@router.post("/auth/signup", response_model=Token, status_code=201)
def signup(body: Signup, database: Connection) -> Token:
    password_hash = hasher.hash(body.password.get_secret_value())
    user_id = create_user(
        database, body, body.email.lower(), password_hash, body.address,
        body.delivery_lat, body.delivery_lng,
    )
    return new_session(database, user_id, days=7)


@router.post("/auth/login", response_model=Token)
def login(body: Login, database: Connection) -> Token:
    user = database.execute(
        "SELECT id, password_hash FROM users WHERE email = %s", (body.email.lower(),)
    ).fetchone()
    try:
        password_hash = user["password_hash"] if user else dummy_hash
        hasher.verify(password_hash, body.password.get_secret_value())
    except VerifyMismatchError:
        raise unauthorized("Invalid email or password.") from None
    if user is None:
        raise unauthorized("Invalid email or password.")
    return new_session(database, user["id"], days=7)


@router.post("/eval/token", response_model=Token)
def eval_token(body: EvalProfile, database: Connection) -> Token:
    return new_session(database, create_user(database, body), days=1)


def profile_response(row: dict) -> dict:
    if row["delivery_lat"] is None:
        del row["delivery_lat"]
        del row["delivery_lng"]
    return row


@router.get("/profile", response_model=Profile, response_model_exclude_unset=True)
def read_profile(database: Connection, user_id: CurrentUser) -> dict:
    row = database.execute(
        """SELECT address, city, diet, allergens, budget, delivery_lat, delivery_lng
           FROM users WHERE id = %s""",
        (user_id,),
    ).fetchone()
    return profile_response(row)


@router.put("/profile", response_model=Profile, response_model_exclude_unset=True)
def update_profile(body: ProfileUpdate, database: Connection, user_id: CurrentUser) -> dict:
    row = database.execute(
        """UPDATE users SET address = %s, city = %s, diet = %s, allergens = %s, budget = %s,
                            delivery_lat = %s, delivery_lng = %s, cart_version = cart_version + 1
           WHERE id = %s RETURNING address, city, diet, allergens, budget, delivery_lat, delivery_lng""",
        (body.address, body.city, body.diet, body.allergens, body.budget,
         body.delivery_lat, body.delivery_lng, user_id),
    ).fetchone()
    return profile_response(row)
