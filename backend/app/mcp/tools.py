import asyncio
import json
import os
import uuid
from decimal import Decimal
from typing import Any, Optional

from mcp.server.fastmcp import FastMCP
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from ..db.models import Cart, CartItem, Order, OrderItem, Product, User
from ..db.seed import seed_database
from ..db.session import AsyncSessionLocal, engine

mcp = FastMCP(
    "ShoppingBotMCP",
    host="0.0.0.0",
    port=int(os.getenv("MCP_PORT", "8001")),
)


def _json_dumps(data: Any) -> str:
    return json.dumps(data, default=str)


def _parse_uuid(value: str) -> Optional[uuid.UUID]:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError):
        return None


async def _resolve_product(session: Any, product_id_or_sku: str) -> Optional[Product]:
    cleaned = str(product_id_or_sku or "").strip()
    if not cleaned:
        return None
    parsed_id = _parse_uuid(cleaned)
    if parsed_id:
        prod = await session.scalar(
            select(Product).where(Product.id == parsed_id, Product.is_active.is_(True))
        )
        if prod:
            return prod
    by_sku = await session.scalar(
        select(Product).where(
            Product.sku == cleaned.upper(),
            Product.is_active.is_(True),
        )
    )
    if by_sku:
        return by_sku

    by_exact_name = await session.scalar(
        select(Product).where(
            func.lower(Product.name) == cleaned.lower(),
            Product.is_active.is_(True),
        )
    )
    if by_exact_name:
        return by_exact_name

    partial_matches = (
        await session.scalars(
            select(Product).where(
                Product.name.ilike(f"%{cleaned}%"),
                Product.is_active.is_(True),
            )
        )
    ).all()
    if len(partial_matches) == 1:
        return partial_matches[0]
    return None


async def _get_or_create_active_cart(session: Any, user_uuid: uuid.UUID) -> Cart:
    cart = await session.scalar(
        select(Cart)
        .options(selectinload(Cart.items).selectinload(CartItem.product))
        .where(Cart.user_id == user_uuid, Cart.status == "active")
    )
    if not cart:
        cart = Cart(user_id=user_uuid, status="active", items=[])
        session.add(cart)
        await session.flush()
    return cart


@mcp.tool()
async def search_products(
    query: str = "",
    category: Optional[str] = None,
    max_price: Optional[float] = None,
    sort_by: Optional[str] = "name",
    limit: int = 5,
) -> str:
    """Search active products in the catalog by keyword, category, max price, and sort_by ('name', 'price_asc', 'price_desc')."""
    safe_limit = max(1, min(limit, 20))
    async with AsyncSessionLocal() as session:
        stmt = select(Product).where(Product.is_active.is_(True))
        if query.strip():
            pattern = f"%{query.strip()}%"
            stmt = stmt.where(
                or_(
                    Product.name.ilike(pattern),
                    Product.description.ilike(pattern),
                    Product.category.ilike(pattern),
                    Product.sku.ilike(pattern),
                )
            )
        if category and category.strip():
            stmt = stmt.where(Product.category.ilike(f"%{category.strip()}%"))
        if max_price is not None:
            stmt = stmt.where(Product.price <= Decimal(str(max_price)))

        if sort_by == "price_asc":
            stmt = stmt.order_by(Product.price.asc())
        elif sort_by == "price_desc":
            stmt = stmt.order_by(Product.price.desc())
        else:
            stmt = stmt.order_by(Product.name.asc())

        stmt = stmt.limit(safe_limit)
        products = (await session.scalars(stmt)).all()

        return _json_dumps(
            {
                "count": len(products),
                "products": [
                    {
                        "id": str(p.id),
                        "sku": p.sku,
                        "name": p.name,
                        "category": p.category,
                        "price": float(p.price),
                        "stock_quantity": p.stock_quantity,
                        "in_stock": p.stock_quantity > 0,
                        "description": p.description,
                        "image_url": p.image_url,
                    }
                    for p in products
                ],
            }
        )


@mcp.tool()
async def get_product_details(product_id_or_sku: str) -> str:
    """Get detailed product information by product UUID or SKU."""
    async with AsyncSessionLocal() as session:
        product = await _resolve_product(session, product_id_or_sku)
        if not product:
            return _json_dumps({"error": f"Product '{product_id_or_sku}' not found."})

        return _json_dumps(
            {
                "id": str(product.id),
                "sku": product.sku,
                "name": product.name,
                "category": product.category,
                "price": float(product.price),
                "stock_quantity": product.stock_quantity,
                "in_stock": product.stock_quantity > 0,
                "description": product.description,
                "image_url": product.image_url,
            }
        )


@mcp.tool()
async def view_cart(user_id: str) -> str:
    """View the active shopping cart for the authenticated user."""
    user_uuid = _parse_uuid(user_id)
    if not user_uuid:
        return _json_dumps({"error": "Invalid user_id."})

    async with AsyncSessionLocal() as session:
        cart = await _get_or_create_active_cart(session, user_uuid)
        items_data = []
        subtotal = Decimal("0.00")
        for item in cart.items:
            line_total = item.unit_price * item.quantity
            subtotal += line_total
            items_data.append(
                {
                    "product_id": str(item.product_id),
                    "sku": item.product.sku,
                    "name": item.product.name,
                    "quantity": item.quantity,
                    "unit_price": float(item.unit_price),
                    "line_total": float(line_total),
                    "available_stock": item.product.stock_quantity,
                }
            )

        return _json_dumps(
            {
                "cart_id": str(cart.id),
                "item_count": sum(i["quantity"] for i in items_data),
                "subtotal": float(subtotal),
                "items": items_data,
            }
        )


@mcp.tool()
async def add_to_cart(user_id: str, product_id_or_sku: str, quantity: int = 1) -> str:
    """Add a product to the user's active cart with real-time stock validation."""
    user_uuid = _parse_uuid(user_id)
    if not user_uuid:
        return _json_dumps({"error": "Invalid user_id."})
    quantity = int(quantity)
    if quantity <= 0:
        return _json_dumps({"error": "Quantity must be at least 1."})

    async with AsyncSessionLocal() as session:
        product = await _resolve_product(session, product_id_or_sku)
        if not product:
            return _json_dumps({"error": f"Product '{product_id_or_sku}' not found."})
        if product.stock_quantity <= 0:
            return _json_dumps({"error": f"'{product.name}' is currently out of stock."})

        cart = await _get_or_create_active_cart(session, user_uuid)
        existing_item = next((i for i in cart.items if i.product_id == product.id), None)

        new_qty = quantity + (existing_item.quantity if existing_item else 0)
        if new_qty > product.stock_quantity:
            return _json_dumps(
                {
                    "error": f"Requested total quantity ({new_qty}) exceeds available stock ({product.stock_quantity}) for '{product.name}'."
                }
            )

        if existing_item:
            existing_item.quantity = new_qty
            existing_item.unit_price = product.price
        else:
            session.add(
                CartItem(
                    cart_id=cart.id,
                    product_id=product.id,
                    quantity=quantity,
                    unit_price=product.price,
                )
            )

        await session.commit()
        return _json_dumps(
            {
                "status": "added",
                "product": product.name,
                "sku": product.sku,
                "quantity_in_cart": new_qty,
                "unit_price": float(product.price),
            }
        )


@mcp.tool()
async def update_cart_item(user_id: str, product_id_or_sku: str, quantity: int) -> str:
    """Update the quantity of a product in the cart (set quantity=0 to remove)."""
    user_uuid = _parse_uuid(user_id)
    if not user_uuid:
        return _json_dumps({"error": "Invalid user_id."})
    quantity = int(quantity)
    if quantity < 0:
        return _json_dumps({"error": "Quantity cannot be negative."})

    async with AsyncSessionLocal() as session:
        product = await _resolve_product(session, product_id_or_sku)
        if not product:
            return _json_dumps({"error": f"Product '{product_id_or_sku}' not found."})

        cart = await _get_or_create_active_cart(session, user_uuid)
        existing_item = next((i for i in cart.items if i.product_id == product.id), None)
        if not existing_item:
            return _json_dumps({"error": f"'{product.name}' is not in your cart."})

        if quantity == 0:
            await session.delete(existing_item)
            await session.commit()
            return _json_dumps({"status": "removed", "product": product.name})

        if quantity > product.stock_quantity:
            return _json_dumps(
                {
                    "error": f"Requested quantity ({quantity}) exceeds available stock ({product.stock_quantity})."
                }
            )

        existing_item.quantity = quantity
        existing_item.unit_price = product.price
        await session.commit()
        return _json_dumps(
            {
                "status": "updated",
                "product": product.name,
                "quantity": quantity,
            }
        )


@mcp.tool()
async def create_order(
    user_id: str,
    shipping_address: Optional[dict[str, Any]] = None,
    payment_method: str = "card_ending_4242",
    confirm: bool = False,
) -> str:
    """Place an order from the active cart. Requires confirm=True after user approval."""
    user_uuid = _parse_uuid(user_id)
    if not user_uuid:
        return _json_dumps({"error": "Invalid user_id."})

    async with AsyncSessionLocal() as session:
        user = await session.scalar(select(User).where(User.id == user_uuid))
        if not user:
            return _json_dumps({"error": "User not found."})

        cart = await _get_or_create_active_cart(session, user_uuid)
        if not cart.items:
            return _json_dumps({"error": "Your cart is empty. Add items before checking out."})

        resolved_address = shipping_address or user.preferences.get("default_shipping_address")
        if not resolved_address:
            return _json_dumps(
                {"error": "No shipping address provided and no default address on file."}
            )

        subtotal = sum((item.unit_price * item.quantity for item in cart.items), Decimal("0.00"))
        order_preview = {
            "items": [
                {
                    "sku": item.product.sku,
                    "name": item.product.name,
                    "quantity": item.quantity,
                    "unit_price": float(item.unit_price),
                    "line_total": float(item.unit_price * item.quantity),
                }
                for item in cart.items
            ],
            "total_amount": float(subtotal),
            "shipping_address": resolved_address,
            "payment_method": payment_method,
        }

        if not confirm:
            return _json_dumps(
                {
                    "status": "confirmation_required",
                    "message": "Please ask the user to confirm these order details before calling create_order with confirm=True.",
                    "order_preview": order_preview,
                }
            )

        # Lock product rows in deterministic order to prevent deadlocks & race conditions
        product_ids = sorted([item.product_id for item in cart.items])
        locked_products = (
            await session.scalars(
                select(Product).where(Product.id.in_(product_ids)).with_for_update()
            )
        ).all()
        prod_map = {p.id: p for p in locked_products}

        total_amount = Decimal("0.00")
        for item in cart.items:
            prod = prod_map.get(item.product_id)
            if not prod or not prod.is_active:
                await session.rollback()
                return _json_dumps({"error": f"Product '{item.product.name}' is no longer available."})
            if prod.stock_quantity < item.quantity:
                await session.rollback()
                return _json_dumps(
                    {
                        "error": f"Insufficient stock for '{prod.name}'. Available: {prod.stock_quantity}."
                    }
                )
            prod.stock_quantity -= item.quantity
            total_amount += prod.price * item.quantity

        order_num = f"ORD-{uuid.uuid4().hex[:8].upper()}"
        order = Order(
            order_number=order_num,
            user_id=user_uuid,
            total_amount=total_amount,
            status="confirmed",
            shipping_address=resolved_address,
            payment_method=payment_method,
            payment_status="paid",
        )
        session.add(order)
        await session.flush()

        for item in cart.items:
            prod = prod_map[item.product_id]
            session.add(
                OrderItem(
                    order_id=order.id,
                    product_id=prod.id,
                    quantity=item.quantity,
                    unit_price=prod.price,
                )
            )
            await session.delete(item)

        cart.status = "checked_out"
        await session.commit()

        return _json_dumps(
            {
                "status": "order_placed",
                "order_number": order.order_number,
                "total_amount": float(order.total_amount),
                "shipping_address": order.shipping_address,
                "payment_status": order.payment_status,
            }
        )


@mcp.tool()
async def get_order_history(user_id: str, limit: int = 5) -> str:
    """Get recent orders for the authenticated user."""
    user_uuid = _parse_uuid(user_id)
    if not user_uuid:
        return _json_dumps({"error": "Invalid user_id."})

    safe_limit = max(1, min(limit, 20))
    async with AsyncSessionLocal() as session:
        orders = (
            await session.scalars(
                select(Order)
                .options(selectinload(Order.items).selectinload(OrderItem.product))
                .where(Order.user_id == user_uuid)
                .order_by(Order.created_at.desc())
                .limit(safe_limit)
            )
        ).all()

        return _json_dumps(
            {
                "count": len(orders),
                "orders": [
                    {
                        "order_number": o.order_number,
                        "status": o.status,
                        "payment_status": o.payment_status,
                        "total_amount": float(o.total_amount),
                        "created_at": o.created_at.isoformat(),
                        "shipping_address": o.shipping_address,
                        "items": [
                            {
                                "sku": i.product.sku,
                                "name": i.product.name,
                                "quantity": i.quantity,
                                "unit_price": float(i.unit_price),
                            }
                            for i in o.items
                        ],
                    }
                    for o in orders
                ],
            }
        )


@mcp.tool()
async def cancel_order(
    user_id: str,
    order_number: str,
    reason: str = "Customer requested",
    confirm: bool = False,
) -> str:
    """Cancel a confirmed/pending order and restore product stock. Requires confirm=True."""
    user_uuid = _parse_uuid(user_id)
    if not user_uuid:
        return _json_dumps({"error": "Invalid user_id."})

    async with AsyncSessionLocal() as session:
        order = await session.scalar(
            select(Order)
            .options(selectinload(Order.items))
            .where(
                Order.user_id == user_uuid,
                Order.order_number == order_number.strip().upper(),
            )
        )
        if not order:
            return _json_dumps({"error": f"Order '{order_number}' not found for this user."})
        if order.status not in ("confirmed", "pending"):
            return _json_dumps(
                {
                    "error": f"Order '{order.order_number}' cannot be cancelled because its status is '{order.status}'."
                }
            )

        if not confirm:
            return _json_dumps(
                {
                    "status": "confirmation_required",
                    "message": f"Ask the user to confirm cancelling order {order.order_number} (total ${float(order.total_amount):.2f}) before calling cancel_order with confirm=True.",
                }
            )

        product_ids = sorted([item.product_id for item in order.items])
        locked_products = (
            await session.scalars(
                select(Product).where(Product.id.in_(product_ids)).with_for_update()
            )
        ).all()
        prod_map = {p.id: p for p in locked_products}

        for item in order.items:
            if item.product_id in prod_map:
                prod_map[item.product_id].stock_quantity += item.quantity

        order.status = "cancelled"
        order.payment_status = "refunded"
        await session.commit()

        return _json_dumps(
            {
                "status": "cancelled",
                "order_number": order.order_number,
                "reason": reason,
                "payment_status": order.payment_status,
            }
        )


async def _bootstrap_db() -> None:
    await seed_database()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_bootstrap_db())
    mcp.run(transport="sse")
