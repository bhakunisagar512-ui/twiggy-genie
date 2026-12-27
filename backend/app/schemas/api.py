from pydantic import BaseModel, Field


class RegisterIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)
    name: str = ""
    diet: str = "veg"
    allergens: list[str] = []
    city: str = "Bengaluru"
    default_budget: int | None = Field(None, ge=1)


class LoginIn(BaseModel):
    email: str
    password: str


class ProfileIn(BaseModel):
    name: str | None = None
    diet: str | None = None
    allergens: list[str] | None = None
    city: str | None = None
    default_budget: int | None = Field(None, ge=1)
    language: str | None = None   # en | hi | auto


class AddressIn(BaseModel):
    label: str = "Home"
    line1: str = ""
    city: str


class EvalTokenIn(BaseModel):
    diet: str = "veg"
    allergens: list[str] = []
    city: str = "Bengaluru"
    budget: int | None = None


class CartAddIn(BaseModel):
    dish_id: str
    quantity: int = 1
    set_quantity: bool = False
    budget: int | None = None
    replace_cart: bool = False


class PlaceIn(BaseModel):
    confirmation_id: str
    acknowledge_high_value: bool = False


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=6000)
    language: str | None = None   # en | hi; default: the user's preference


class NotifReadIn(BaseModel):
    ids: list[int] | None = None
    order_id: str | None = None


class PreferencesIn(BaseModel):
    likes: list[str] | None = Field(default=None, max_length=20)
    dislikes: list[str] | None = Field(default=None, max_length=20)
