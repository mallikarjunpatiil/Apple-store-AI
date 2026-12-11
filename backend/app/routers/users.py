import uuid
from decimal import Decimal
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.app.auth import get_current_user
from shared.db.models import Cart, CartItem, Order, OrderItem, Product, User
from shared.db.session import AsyncSessionLocal

router = APIRouter(prefix="/api/users", tags=["users"])


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session


@router.get("")
async def list_users(db: AsyncSession = Depends(get_db)):
    users = (await db.scalars(select(User).order_by(User.full_name))).all()
    return [
        {
            "id": str(u.id),
            "email": u.email,
            "full_name": u.full_name,
            "role": u.role,
            "preferences": u.preferences,
        }
        for u in users
    ]


def _verify_user_scope(current_user: User, user_id: uuid.UUID) -> None:
    if current_user.id != user_id:
        raise HTTPException(status_code=403, detail="Forbidden")


@router.get("/{user_id}/cart")
async def get_user_cart(
    user_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _verify_user_scope(current_user, user_id)

    cart = await db.scalar(
        select(Cart)
        .options(selectinload(Cart.items).selectinload(CartItem.product))
        .where(Cart.user_id == user_id, Cart.status == "active")
    )
    if not cart:
        return {"items": [], "subtotal": 0.0, "item_count": 0}

    items = []
    subtotal = Decimal("0.00")
    for item in cart.items:
        line_total = item.unit_price * item.quantity
        subtotal += line_total
        items.append(
            {
                "id": str(item.id),
                "product_id": str(item.product_id),
                "sku": item.product.sku,
                "name": item.product.name,
                "image_url": item.product.image_url,
                "quantity": item.quantity,
                "unit_price": float(item.unit_price),
                "line_total": float(line_total),
            }
        )

    return {
        "cart_id": str(cart.id),
        "items": items,
        "subtotal": float(subtotal),
        "item_count": sum(i["quantity"] for i in items),
    }


@router.get("/{user_id}/orders")
async def get_user_orders(
    user_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _verify_user_scope(current_user, user_id)

    orders = (
        await db.scalars(
            select(Order)
            .options(selectinload(Order.items).selectinload(OrderItem.product))
            .where(Order.user_id == user_id)
            .order_by(Order.created_at.desc())
        )
    ).all()

    return [
        {
            "id": str(o.id),
            "order_number": o.order_number,
            "status": o.status,
            "payment_status": o.payment_status,
            "total_amount": float(o.total_amount),
            "created_at": o.created_at.isoformat(),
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
    ]


class AddCartItemRequest(BaseModel):
    product_id: uuid.UUID
    quantity: int = Field(default=1, ge=1, le=50)


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=0, le=50)


class CreateOrderRequest(BaseModel):
    shipping_address: Optional[dict[str, Any]] = None
    payment_method: str = "card_ending_4242"


async def _get_or_create_active_cart(db: AsyncSession, user_id: uuid.UUID) -> Cart:
    cart = await db.scalar(
        select(Cart)
        .options(selectinload(Cart.items).selectinload(CartItem.product))
        .where(Cart.user_id == user_id, Cart.status == "active")
    )
    if not cart:
        cart = Cart(user_id=user_id, status="active", items=[])
        db.add(cart)
        await db.flush()
    return cart


@router.post("/{user_id}/cart/items")
async def add_cart_item_direct(
    user_id: uuid.UUID,
    req: AddCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _verify_user_scope(current_user, user_id)

    product = await db.scalar(
        select(Product).where(Product.id == req.product_id, Product.is_active.is_(True))
    )
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    if product.stock_quantity <= 0:
        raise HTTPException(status_code=400, detail=f"'{product.name}' is out of stock")

    cart = await _get_or_create_active_cart(db, user_id)
    existing = next((i for i in cart.items if i.product_id == product.id), None)
    new_qty = req.quantity + (existing.quantity if existing else 0)
    if new_qty > product.stock_quantity:
        raise HTTPException(
            status_code=400,
            detail=f"Requested quantity ({new_qty}) exceeds available stock ({product.stock_quantity})",
        )

    if existing:
        existing.quantity = new_qty
        existing.unit_price = product.price
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                product_id=product.id,
                quantity=req.quantity,
                unit_price=product.price,
            )
        )
    await db.commit()
    return {"status": "added", "product_id": str(product.id), "quantity": new_qty}


@router.patch("/{user_id}/cart/items/{product_id}")
async def update_cart_item_direct(
    user_id: uuid.UUID,
    product_id: uuid.UUID,
    req: UpdateCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _verify_user_scope(current_user, user_id)
    cart = await _get_or_create_active_cart(db, user_id)
    existing = next((i for i in cart.items if i.product_id == product_id), None)
    if not existing:
        raise HTTPException(status_code=404, detail="Item not in cart")

    if req.quantity == 0:
        await db.delete(existing)
        await db.commit()
        return {"status": "removed"}

    product = await db.scalar(select(Product).where(Product.id == product_id))
    if not product or req.quantity > product.stock_quantity:
        raise HTTPException(status_code=400, detail="Requested quantity exceeds available stock")

    existing.quantity = req.quantity
    existing.unit_price = product.price
    await db.commit()
    return {"status": "updated", "quantity": req.quantity}


@router.post("/{user_id}/orders")
async def create_order_direct(
    user_id: uuid.UUID,
    req: CreateOrderRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _verify_user_scope(current_user, user_id)
    user = await db.scalar(select(User).where(User.id == user_id))
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    cart = await _get_or_create_active_cart(db, user_id)
    if not cart.items:
        raise HTTPException(status_code=400, detail="Cart is empty")

    shipping_address = req.shipping_address or user.preferences.get("default_shipping_address")
    if not shipping_address:
        raise HTTPException(status_code=400, detail="No shipping address available")

    product_ids = sorted([item.product_id for item in cart.items])
    locked_products = (
        await db.scalars(
            select(Product).where(Product.id.in_(product_ids)).with_for_update()
        )
    ).all()
    prod_map = {p.id: p for p in locked_products}

    total_amount = Decimal("0.00")
    for item in cart.items:
        prod = prod_map.get(item.product_id)
        if not prod or not prod.is_active:
            await db.rollback()
            raise HTTPException(status_code=400, detail=f"Product '{item.product.name}' unavailable")
        if prod.stock_quantity < item.quantity:
            await db.rollback()
            raise HTTPException(status_code=400, detail=f"Insufficient stock for '{prod.name}'")
        prod.stock_quantity -= item.quantity
        total_amount += prod.price * item.quantity

    order_num = f"ORD-{uuid.uuid4().hex[:8].upper()}"
    order = Order(
        order_number=order_num,
        user_id=user_id,
        total_amount=total_amount,
        status="confirmed",
        shipping_address=shipping_address,
        payment_method=req.payment_method,
        payment_status="paid",
    )
    db.add(order)
    await db.flush()

    for item in cart.items:
        prod = prod_map[item.product_id]
        db.add(
            OrderItem(
                order_id=order.id,
                product_id=prod.id,
                quantity=item.quantity,
                unit_price=prod.price,
            )
        )
        await db.delete(item)

    cart.status = "checked_out"
    await db.commit()
    return {
        "status": "order_placed",
        "order_number": order.order_number,
        "total_amount": float(order.total_amount),
    }
