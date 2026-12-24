from app.business.normalize import DAYS

COMMON = (
    "name",
    "address",
    "phone",
    "email",
    "website",
    *DAYS,
    "delivery",
    "parking",
    "wheelchair access",
)
FOOD = ("menu", "prices", "vegan", "gluten-free", "takeout")
SERVICES = (
    "delivery",
    "parking",
    "wheelchair access",
    "reservations",
    "takeout",
    "pickup",
    "catering",
    "wi-fi",
)
DIETARY = ("vegan", "vegetarian", "gluten-free", "halal", "nut-free")


def expected(business_type: str) -> tuple[str, ...]:
    kind = business_type.lower()
    extra = FOOD if kind in ("restaurant", "bakery", "cafe", "café") else ()
    return COMMON + extra + (("reservations",) if kind == "restaurant" else ())
