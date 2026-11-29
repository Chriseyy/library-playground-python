from datetime import datetime
from typing import Annotated
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    computed_field,
    field_validator,
)


# 1. ITEM MODEL (ConfigDict, Field constraints, Annotated, Alias, Exclude, Frozen)
class Item(BaseModel):
    # Model-wide rules:
    # - extra="forbid": reject unknown keys (default is "ignore")
    # - str_strip_whitespace=True: auto-trim spaces on all string fields
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # Dynamic default via default_factory (runs fresh per instance)
    # frozen=True: immutable after creation
    id: str = Field(default_factory=lambda: uuid4().hex[:8], frozen=True)

    # Standard constraints via Field()
    name: str = Field(min_length=2, max_length=50)

    # Modern Annotated pattern (great for reusable types + schema metadata)
    price: Annotated[float, Field(gt=0, description="Unit price in EUR")]

    # Default value + numeric bounds (1 <= quantity <= 100)
    quantity: int = Field(default=1, ge=1, le=100)

    # Alias: accepts camelCase "skuCode" from external JSON, uses snake_case in Python
    sku_code: str = Field(default="N/A", alias="skuCode")

    # exclude=True: omitted from model_dump()/JSON; repr=False: hidden in print()
    internal_cost: float = Field(default=0.0, exclude=True, repr=False)


# --- Item Tests ---
try:
    item_bad = Item(name="L", price=-10)  # Raises ValidationError
except ValidationError as e:
    print(f"Item validation failed ({e.error_count()} errors):")
    print(e)

print("\n---\n")

item_ok = Item(name="  Laptop  ", price="999.99", quantity=2)  # Coerces str->float & strips spaces
print("Item repr (internal_cost hidden):", item_ok)
print("As dict:", item_ok.model_dump())
print("Explicitly set fields:", item_ok.model_fields_set)  # Passed vs. defaulted fields
print("Defined model fields:", list(Item.model_fields.keys()))  # Always access on class, not instance

# Create a modified copy without mutating the original (note: update values are NOT re-validated!)
discounted_item = item_ok.model_copy(update={"price": 799.99})
print("Original vs Copy:", item_ok.price, "->", discounted_item.price)

# Test frozen field (immutability)
try:
    item_ok.id = "hacked-id"
except ValidationError as e:
    print("Frozen field error:", e.errors()[0]["msg"])

print("\n---\n")


# 2. ORDER MODEL (Nesting, Custom Validator, Computed Field, Container Constraints)
class Order(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    order_id: int
    customer_email: str
    items: list[Item] = Field(min_length=1)  # Must contain at least 1 item
    discount_code: str | None = None  # Optional field (defaults to None)

    # Constraint applied to every element inside a list using Annotated
    tags: list[Annotated[str, Field(min_length=2)]] = Field(default_factory=list)

    # strict=True: disables coercion (only real bool allowed, "true" or 1 will fail)
    is_priority: bool = Field(default=False, strict=True)

    created_at: datetime = Field(default_factory=datetime.now)

    @field_validator("customer_email")
    @classmethod
    def check_email(cls, value: str) -> str:
        if "@" not in value:
            raise ValueError("Invalid email address!")
        return value.lower()  # Normalize email

    # Computed field: automatically included in model_dump() and model_dump_json()
    @computed_field
    @property
    def total_price(self) -> float:
        return round(sum(item.price * item.quantity for item in self.items), 2)


# 3. VALIDATION MODES, SERIALIZATION & ERROR HANDLING
# Test 1: Validate from Python dict using model_validate() (v2 standard)
raw_data = {
    "order_id": "1001",  # Coerced to int
    "customer_email": "  MAX@Example.com  ",  # Stripped + lowercased
    "tags": ["vip", "express"],
    "items": [
        {"name": "  Keyboard ", "price": "49.99", "quantity": 1, "skuCode": "KB-01", "internal_cost": 20.0},
        {"name": "Mousepad", "price": 12.50},  # quantity defaults to 1
    ],
}

order = Order.model_validate(raw_data)
print("Order dict (computed total_price included, internal_cost excluded):\n", order.model_dump())
print("\nOrder JSON (using aliases):\n", order.model_dump_json(indent=2, by_alias=True))

# Deep copy for nested models (default model_copy() is shallow!)
order_copy = order.model_copy(deep=True)
print("Deep copy has separate items list:", order_copy.items is not order.items)

# Inspect JSON Schema (auto-generated for FastAPI / OpenAPI docs)
print("Order JSON Schema keys:", list(Order.model_json_schema()["properties"].keys()))

print("\n---\n")

# Test 2: Validate directly from a JSON string (faster than json.loads() + dict)
json_payload = """
{
    "order_id": 2002,
    "customer_email": "anna@shop.com",
    "items": [{"name": "USB-C Cable", "price": 9.99, "skuCode": "CBL-9"}]
}
"""
order_from_json = Order.model_validate_json(json_payload)
print("From JSON -> Total price:", order_from_json.total_price)

print("\n---\n")

# Test 3: Triggering multiple errors (including extra="forbid" and strict=True)
try:
    Order.model_validate(
        {
            "order_id": "abc",  # Error: not an int
            "customer_email": "max-without-at.com",  # Error: custom validator
            "is_priority": "true",  # Error: strict=True rejects string for bool
            "items": [{"name": "X", "price": -5}],  # Error: min_length & gt=0
            "unexpected_key": 123,  # Error: extra="forbid"
        }
    )
except ValidationError as e:
    print(f"Caught {e.error_count()} validation errors:")
    for err in e.errors():
        print(f"  - Field {err['loc']}: {err['msg']}")