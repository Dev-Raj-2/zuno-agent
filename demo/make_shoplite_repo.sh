#!/usr/bin/env bash
# Creates a small fictional git repo, <dir>/shoplite-api, with a planted pricing bug.
# Usage: demo/make_shoplite_repo.sh <dir>
set -euo pipefail
DIR="${1:?usage: $0 <dir>}"
REPO="$DIR/shoplite-api"
rm -rf "$REPO" && mkdir -p "$REPO/app/services" "$REPO/app/models"
cd "$REPO"
git init -q -b main
git config user.name "ShopLite Dev"
git config user.email "dev@shoplite.example"
git config commit.gpgsign false

commit() { # commit <date> <author> <message>
  git add -A
  GIT_AUTHOR_DATE="$1" GIT_COMMITTER_DATE="$1" git -c user.name="$2" commit -q -m "$3"
}

cat > app/models/order.py <<'PY'
from dataclasses import dataclass, field


@dataclass
class Adjustment:
    kind: str
    code: str
    amount: float


@dataclass
class Item:
    sku: str
    price: float
    qty: int = 1


@dataclass
class Order:
    items: list[Item] = field(default_factory=list)
    discount_code: str | None = None
    adjustments: list[Adjustment] = field(default_factory=list)
    subtotal: float = 0.0
    total: float = 0.0
PY

cat > app/services/pricing.py <<'PY'
"""Order pricing: subtotal, promo codes and totals."""

from app.models.order import Adjustment, Order

PROMOS = {
    "WINTER10": 0.10,
    "VIP20": 0.20,
}


def recalculate(order: Order) -> Order:
    """Recompute subtotal, discounts and total for an order."""
    order.subtotal = round(sum(i.price * i.qty for i in order.items), 2)
    if order.discount_code:
        apply_discount(order, order.discount_code)
    adjustments = sum(a.amount for a in order.adjustments)
    order.total = round(order.subtotal - adjustments, 2)
    return order


def apply_discount(order: Order, code: str) -> None:
    """Add a discount adjustment for a promo code."""
    rate = PROMOS.get(code.upper())
    if rate is None:
        return
    amount = round(order.subtotal * rate, 2)
    # Replace any earlier adjustment for this code so recalculating is idempotent
    order.adjustments = [a for a in order.adjustments if a.code != code]
    order.adjustments.append(Adjustment(kind="discount", code=code, amount=amount))
PY

cat > app/services/cart.py <<'PY'
"""Cart operations."""

from app.models.order import Item, Order
from app.services.pricing import recalculate


def add_item(order: Order, sku: str, price: float, qty: int = 1) -> Order:
    order.items.append(Item(sku=sku, price=price, qty=qty))
    return recalculate(order)


def apply_code(order: Order, code: str) -> Order:
    order.discount_code = code
    return recalculate(order)
PY
commit "2026-11-12T10:00:00" "Jordan Park" "Add cart, pricing and promo codes"

cat >> app/services/cart.py <<'PY'


def update_quantity(order: Order, sku: str, qty: int) -> Order:
    for item in order.items:
        if item.sku == sku:
            item.qty = qty
    return recalculate(order)
PY
commit "2026-12-02T15:30:00" "Jordan Park" "Allow changing item quantity in the cart"

sed -i.bak 's/^PROMOS = {/PROMOS = {\n    "FREESHIP": 0.0,/' app/services/pricing.py && rm app/services/pricing.py.bak
commit "2026-12-15T09:10:00" "Riley Chen" "Add FREESHIP promo code"

python3 - <<'PY'
from pathlib import Path
p = Path("app/services/pricing.py")
p.write_text(p.read_text().replace(
    "    # Replace any earlier adjustment for this code so recalculating is idempotent\n"
    "    order.adjustments = [a for a in order.adjustments if a.code != code]\n",
    "",
).replace('"""Add a discount adjustment for a promo code."""',
          '"""Add a discount adjustment for a promo code. Codes can be stacked."""'))
PY
commit "2026-12-26T17:45:00" "Riley Chen" "Support stacking promo codes"
echo "Created $REPO"
