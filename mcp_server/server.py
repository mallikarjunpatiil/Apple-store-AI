import asyncio

from backend.app.mcp.tools import (  # noqa: F401
    _bootstrap_db,
    add_to_cart,
    cancel_order,
    create_order,
    get_order_history,
    get_product_details,
    mcp,
    search_products,
    update_cart_item,
    view_cart,
)

if __name__ == "__main__":
    asyncio.run(_bootstrap_db())
    mcp.run(transport="sse")
