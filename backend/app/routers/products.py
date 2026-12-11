from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.db.models import Product
from shared.db.session import AsyncSessionLocal

router = APIRouter(prefix="/api/products", tags=["products"])


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session


@router.get("")
async def list_products(
    category: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Product).where(Product.is_active.is_(True))
    if category:
        stmt = stmt.where(Product.category.ilike(f"%{category}%"))
    stmt = stmt.order_by(Product.category, Product.name)
    products = (await db.scalars(stmt)).all()
    return [
        {
            "id": str(p.id),
            "sku": p.sku,
            "name": p.name,
            "description": p.description,
            "category": p.category,
            "price": float(p.price),
            "stock_quantity": p.stock_quantity,
            "image_url": p.image_url,
        }
        for p in products
    ]
