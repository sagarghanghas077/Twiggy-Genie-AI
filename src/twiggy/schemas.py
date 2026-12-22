"""Request and response models. Value rules live in rules.py; these call them."""

import uuid
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from twiggy import config, rules

Diet = Annotated[str, AfterValidator(rules.normalise_diet)]
City = Annotated[str, AfterValidator(rules.normalise_city)]
Allergens = Annotated[list[str], AfterValidator(rules.normalise_allergens)]
Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, to_lower=True, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
]
Budget = Annotated[int, Field(ge=1)]  # whole rupees


class _Position(BaseModel):
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def _both_or_neither(self):
        # for a PUT, "sent" counts: sending only one of them is the mistake
        sent = {"lat", "lng"} & self.model_fields_set
        if len(sent) == 1 or (self.lat is None) != (self.lng is None):
            raise ValueError("lat and lng must be given together")
        return self


class SignupIn(_Position):
    email: Email
    password: Annotated[str, Field(min_length=config.MIN_PASSWORD_LENGTH, max_length=200)]
    name: str = Field(default="", max_length=100)
    diet: Diet
    allergens: Allergens = []
    city: City
    address_line: str | None = Field(default=None, max_length=200)
    budget: Budget | None = None


class LoginIn(BaseModel):
    email: Email
    password: str = Field(max_length=200)


class ProfileUpdate(_Position):
    """Every field optional. Sending null clears address, position and budget."""

    name: str | None = Field(default=None, max_length=100)
    diet: Diet | None = None
    allergens: Allergens | None = None
    city: City | None = None
    address_line: str | None = Field(default=None, max_length=200)
    budget: Budget | None = None

    @model_validator(mode="after")
    def _required_fields_not_null(self):
        for name in ("name", "diet", "allergens", "city"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    name: str
    diet: str
    allergens: list[str]
    city: str
    address_line: str | None
    lat: float | None
    lng: float | None
    budget: int | None


class AuthOut(BaseModel):
    token: str
    user: UserOut
