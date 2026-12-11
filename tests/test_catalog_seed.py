from shared.db.seed import SEED_PRODUCTS, SEED_USERS


def test_static_apple_catalog_integrity():
    assert len(SEED_PRODUCTS) == 24
    skus = [p["sku"] for p in SEED_PRODUCTS]
    assert len(skus) == len(set(skus)), "Duplicate SKUs found in SEED_PRODUCTS"

    expected_categories = {
        "iPhone",
        "Mac",
        "iPad",
        "Apple Watch",
        "AirPods & Audio",
        "Accessories",
    }
    actual_categories = {p["category"] for p in SEED_PRODUCTS}
    assert actual_categories == expected_categories

    for prod in SEED_PRODUCTS:
        assert prod["price"] > 0
        assert prod["stock_quantity"] >= 0
        assert prod["image_url"].startswith("https://www.apple.com/")


def test_seed_users_have_default_addresses():
    assert len(SEED_USERS) >= 3
    for u in SEED_USERS:
        assert "default_shipping_address" in u["preferences"]
