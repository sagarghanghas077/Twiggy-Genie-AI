"""All tables, as in specs/001-commerce-core/data-model.md. Money columns are integer rupees."""

import uuid
from datetime import datetime, time

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Time,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from twiggy import config, rules


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return rules.now()  # looked up at call time, so tests can replace the clock


def _in(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(_in("diet", rules.DIETS), name="users_diet"),
        CheckConstraint(_in("city", rules.CITIES), name="users_city"),
        CheckConstraint("budget IS NULL OR budget >= 1", name="users_budget"),
        CheckConstraint("(lat IS NULL) = (lng IS NULL)", name="users_position_both_or_neither"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String, unique=True)  # stored lower-case
    password_hash: Mapped[str | None] = mapped_column(String)  # null for test-token users
    name: Mapped[str] = mapped_column(String, default="")
    is_eval: Mapped[bool] = mapped_column(Boolean, default=False)
    diet: Mapped[str] = mapped_column(String)
    allergens: Mapped[list[str]] = mapped_column(JSONB, default=list)
    city: Mapped[str] = mapped_column(String)
    address_line: Mapped[str | None] = mapped_column(String)
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    budget: Mapped[int | None] = mapped_column(Integer)
    # Spec 005: set only by /api/eval/token; read only by rules.meal_slot, never by a rule
    fixed_clock: Mapped[time | None] = mapped_column(Time)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ApiToken(Base):
    __tablename__ = "api_tokens"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String, unique=True)  # SHA-256 hex, never the token
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Restaurant(Base):
    __tablename__ = "restaurants"
    __table_args__ = (Index("restaurants_city_cuisine", "city", "cuisine"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)  # R001 .. R120, never renumbered
    name: Mapped[str] = mapped_column(String)
    city: Mapped[str] = mapped_column(String)
    cuisine: Mapped[str] = mapped_column(String)
    description: Mapped[str] = mapped_column(String)  # untrusted text: display only
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    rating: Mapped[float] = mapped_column(Float)
    open_hours: Mapped[str] = mapped_column(String)  # shown, never used to block an order
    is_open: Mapped[bool] = mapped_column(Boolean)
    price_band: Mapped[int] = mapped_column(Integer)


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint(_in("veg_type", ("veg", "egg", "nonveg")), name="dishes_veg_type"),
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="dishes_spice_level"),
        CheckConstraint("price >= 0", name="dishes_price"),
        Index("dishes_restaurant", "restaurant_id"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)  # D0001 .. D3000, never renumbered
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    name: Mapped[str] = mapped_column(String)  # not unique inside a restaurant: use the id
    veg_type: Mapped[str] = mapped_column(String)
    jain_friendly: Mapped[bool] = mapped_column(Boolean)
    spice_level: Mapped[int] = mapped_column(Integer)
    allergens: Mapped[list[str]] = mapped_column(JSONB)
    price: Mapped[int] = mapped_column(Integer)
    prep_minutes: Mapped[int] = mapped_column(Integer)
    rating: Mapped[float] = mapped_column(Float)


class CartItem(Base):
    """A user's cart is their rows here; there is no carts table."""

    __tablename__ = "cart_items"
    __table_args__ = (
        CheckConstraint(f"quantity BETWEEN 1 AND {config.MAX_QUANTITY}", name="cart_quantity"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int] = mapped_column(Integer)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Confirmation(Base):
    __tablename__ = "confirmations"
    __table_args__ = (CheckConstraint(_in("kind", ("first", "second")), name="confirmations_kind"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)  # "cnf_" + random
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String)
    # one second confirmation per first one
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("confirmations.id"), unique=True)
    cart_hash: Mapped[str] = mapped_column(String)
    total: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    total: Mapped[int] = mapped_column(Integer)
    eta_minutes: Mapped[int] = mapped_column(Integer)
    placed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # unique: a confirmation can make at most one order, even when two calls race
    confirmation_id: Mapped[str] = mapped_column(ForeignKey("confirmations.id"), unique=True)


class OrderItem(Base):
    """A copy of the cart line at placing time, so later price changes do not rewrite history."""

    __tablename__ = "order_items"

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True
    )
    dish_id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    unit_price: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer)


# Genie (specs/003-genie-agent/data-model.md)
OUTCOMES = (
    "answered",
    "placed",
    "second_confirmation",
    "place_refused",
    "vague",
    "confirm_refused",
    "limited",
    "tool_limit",
    "failed",
)


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint(
            "open_preview_stage IS NULL OR open_preview_stage IN ('first', 'second')",
            name="conversations_stage",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    open_preview_id: Mapped[str | None] = mapped_column(String)
    open_preview_stage: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Turn(Base):
    __tablename__ = "turns"
    __table_args__ = (
        CheckConstraint(_in("kind", ("message", "confirm")), name="turns_kind"),
        CheckConstraint(_in("outcome", OUTCOMES), name="turns_outcome"),
        CheckConstraint(
            "provider IS NULL OR provider IN ('primary', 'fallback')", name="turns_provider"
        ),
        CheckConstraint("char_length(user_text) <= 1000", name="turns_user_text"),
        CheckConstraint(
            "meal_slot IS NULL OR " + _in("meal_slot", [s for _, s in rules.SLOTS]),
            name="turns_meal_slot",
        ),
        Index("turns_user_created", "user_id", "created_at"),
        Index("turns_created", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)  # replay order
    # SET NULL, not CASCADE: today's spend must survive deleting a user or a conversation, or
    # the daily cost cap could be reset by evicting test users (FR-016a).
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    is_eval: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    kind: Mapped[str] = mapped_column(String)
    user_text: Mapped[str] = mapped_column(String)
    reply: Mapped[str] = mapped_column(String)
    outcome: Mapped[str] = mapped_column(String)
    messages: Mapped[list] = mapped_column(JSONB, default=list)  # replayed as context
    tool_calls: Mapped[list] = mapped_column(JSONB, default=list)
    provider: Mapped[str | None] = mapped_column(String)
    model: Mapped[str | None] = mapped_column(String)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_micro_usd: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    meal_slot: Mapped[str | None] = mapped_column(String)  # given to the model; null if none
