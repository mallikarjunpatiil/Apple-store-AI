import asyncio
import hashlib
import secrets
import uuid
from decimal import Decimal

from sqlalchemy import select

from shared.db.models import Cart, CartItem, Order, OrderItem, Product, User
from shared.db.session import AsyncSessionLocal, init_db


_seed_lock = asyncio.Lock()
_seeded = False


def _hash_demo_password(password: str = "password123") -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


SEED_USERS = [
    {
        "id": uuid.UUID("11111111-1111-1111-1111-111111111111"),
        "email": "alice@example.com",
        "full_name": "Alice Johnson",
        "role": "customer",
        "preferences": {
            "favorite_categories": ["iPhone", "Mac"],
            "default_shipping_address": {
                "street": "742 Evergreen Terrace",
                "city": "Springfield",
                "state": "IL",
                "zip": "62704",
                "country": "USA",
            },
        },
    },
    {
        "id": uuid.UUID("22222222-2222-2222-2222-222222222222"),
        "email": "bob@example.com",
        "full_name": "Bob Smith",
        "role": "customer",
        "preferences": {
            "favorite_categories": ["Apple Watch", "AirPods & Audio"],
            "default_shipping_address": {
                "street": "221B Baker Street",
                "city": "New York",
                "state": "NY",
                "zip": "10001",
                "country": "USA",
            },
        },
    },
    {
        "id": uuid.UUID("33333333-3333-3333-3333-333333333333"),
        "email": "carol@example.com",
        "full_name": "Carol Davis",
        "role": "vip_customer",
        "preferences": {
            "favorite_categories": ["iPad", "Accessories"],
            "default_shipping_address": {
                "street": "1600 Amphitheatre Pkwy",
                "city": "Mountain View",
                "state": "CA",
                "zip": "94043",
                "country": "USA",
            },
        },
    },
]

# Static Apple Store catalog (latest & last ~3 years of Apple hardware & accessories)
SEED_PRODUCTS = [
    # --- iPhone ---
    {
        "sku": "IPH-16PM-256",
        "name": "iPhone 16 Pro Max (256GB)",
        "description": "6.9-inch Super Retina XDR display, A18 Pro chip, Camera Control, 4K 120fps Dolby Vision, and Grade 5 titanium design.",
        "category": "iPhone",
        "price": Decimal("1199.00"),
        "stock_quantity": 25,
        "image_url": "https://www.apple.com/v/iphone/home/cl/images/overview/select/iphone_18_pro__feg8kpsix2ie_large.jpg",
    },
    {
        "sku": "IPH-16P-128",
        "name": "iPhone 16 Pro (128GB)",
        "description": "6.3-inch ProMotion OLED display, A18 Pro chip, 48MP Fusion camera with 5x Telephoto, and USB-C.",
        "category": "iPhone",
        "price": Decimal("999.00"),
        "stock_quantity": 30,
        "image_url": "https://www.apple.com/v/iphone/home/cl/images/overview/select/iphone_air__behibcx1cfde_large.jpg",
    },
    {
        "sku": "IPH-16-128",
        "name": "iPhone 16 (128GB)",
        "description": "6.1-inch Super Retina XDR display, A18 chip, Action button, Camera Control, and Apple Intelligence support.",
        "category": "iPhone",
        "price": Decimal("799.00"),
        "stock_quantity": 40,
        "image_url": "https://www.apple.com/v/iphone/home/cl/images/overview/select/iphone_16__feoq604c6fe6_large.jpg",
    },
    {
        "sku": "IPH-15P-128",
        "name": "iPhone 15 Pro (128GB)",
        "description": "6.1-inch Super Retina XDR display, A17 Pro chip, titanium frame, Action button, and USB-C 3 transfer speeds.",
        "category": "iPhone",
        "price": Decimal("899.00"),
        "stock_quantity": 18,
        "image_url": "https://www.apple.com/v/iphone/home/cl/images/overview/select/iphone_17__cuyljf3ic8k2_large.jpg",
    },
    {
        "sku": "IPH-15-128",
        "name": "iPhone 15 (128GB)",
        "description": "6.1-inch display with Dynamic Island, A16 Bionic chip, 48MP Main camera, and USB-C connector.",
        "category": "iPhone",
        "price": Decimal("699.00"),
        "stock_quantity": 35,
        "image_url": "https://www.apple.com/v/iphone/home/cl/images/overview/select/iphone_17e__fes2iqci8aaa_large.jpg",
    },
    # --- Mac ---
    {
        "sku": "MAC-MBP16-M4MAX",
        "name": 'MacBook Pro 16" (M4 Max, 36GB/1TB)',
        "description": "16.2-inch Liquid Retina XDR display, Apple M4 Max 14-core CPU / 32-core GPU, Thunderbolt 5, and up to 24-hour battery.",
        "category": "Mac",
        "price": Decimal("3499.00"),
        "stock_quantity": 10,
        "image_url": "https://www.apple.com/assets-www/en_WW/mac/09_product_tile/large/mbp_proled_ed86bc456.jpg",
    },
    {
        "sku": "MAC-MBP14-M4",
        "name": 'MacBook Pro 14" (M4, 16GB/512GB)',
        "description": "14.2-inch Liquid Retina XDR display, Apple M4 chip, Space Black aluminum enclosure, and three Thunderbolt 4 ports.",
        "category": "Mac",
        "price": Decimal("1599.00"),
        "stock_quantity": 20,
        "image_url": "https://www.apple.com/assets-www/en_WW/mac/09_product_tile/large/mbp_14_16_fd25cd37a.jpg",
    },
    {
        "sku": "MAC-MBA15-M3",
        "name": 'MacBook Air 15" (M3, 16GB/512GB)',
        "description": "15.3-inch Liquid Retina display, Apple M3 chip, fanless silent design, MagSafe 3, and 18-hour battery life.",
        "category": "Mac",
        "price": Decimal("1499.00"),
        "stock_quantity": 24,
        "image_url": "https://www.apple.com/assets-www/en_WW/mac/04_product_tile/large/mba_13_15_e733a3435.jpg",
    },
    {
        "sku": "MAC-MBA13-M3",
        "name": 'MacBook Air 13" (M3, 16GB/256GB)',
        "description": "13.6-inch Liquid Retina display, Apple M3 chip, Wi-Fi 6E, 1080p FaceTime HD camera, and ultralight portability.",
        "category": "Mac",
        "price": Decimal("1099.00"),
        "stock_quantity": 32,
        "image_url": "https://www.apple.com/assets-www/en_WW/mac/04_product_tile/large/mbn_37b3fdaaf.jpg",
    },
    {
        "sku": "MAC-IMAC24-M4",
        "name": 'iMac 24" (M4, 16GB/256GB)',
        "description": "24-inch 4.5K Retina display, Apple M4 chip, 12MP Center Stage camera, and color-matched Magic Keyboard & Mouse.",
        "category": "Mac",
        "price": Decimal("1299.00"),
        "stock_quantity": 15,
        "image_url": "https://www.apple.com/assets-www/en_WW/mac/04_product_tile/large/imac_24_7732743f3.jpg",
    },
    {
        "sku": "MAC-MINI-M4",
        "name": "Mac mini (M4, 16GB/256GB)",
        "description": "Ultra-compact 5x5-inch desktop powered by Apple M4 chip with front USB-C ports, Thunderbolt 4, and Gigabit Ethernet.",
        "category": "Mac",
        "price": Decimal("599.00"),
        "stock_quantity": 28,
        "image_url": "https://www.apple.com/assets-www/en_WW/mac/04_product_tile/large/mac_mini_d300dfe42.jpg",
    },
    # --- iPad ---
    {
        "sku": "IPD-PRO13-M4",
        "name": 'iPad Pro 13" (M4, 256GB)',
        "description": "Ultra Retina XDR Tandem OLED display, Apple M4 chip, 5.1mm ultra-thin design, and Apple Pencil Pro support.",
        "category": "iPad",
        "price": Decimal("1299.00"),
        "stock_quantity": 16,
        "image_url": "https://www.apple.com/assets-www/en_WW/ipad/03_product_tile/large/ipad_pro_b15908d8a.png",
    },
    {
        "sku": "IPD-AIR11-M2",
        "name": 'iPad Air 11" (M2, 128GB)',
        "description": "11-inch Liquid Retina display, Apple M2 chip, landscape 12MP Ultra Wide front camera, and Wi-Fi 6E.",
        "category": "iPad",
        "price": Decimal("599.00"),
        "stock_quantity": 26,
        "image_url": "https://www.apple.com/assets-www/en_WW/ipad/03_product_tile/large/ipad_air_000dd2f9c.png",
    },
    {
        "sku": "IPD-MINI-A17",
        "name": "iPad mini (A17 Pro, 128GB)",
        "description": "8.3-inch Liquid Retina display, A17 Pro chip, Apple Intelligence ready, and Apple Pencil Pro compatibility.",
        "category": "iPad",
        "price": Decimal("499.00"),
        "stock_quantity": 22,
        "image_url": "https://www.apple.com/assets-www/en_WW/ipad/04_product_tile/large/ipad_mini_0fe2368bf.png",
    },
    # --- Apple Watch ---
    {
        "sku": "WAT-ULTRA2-49",
        "name": "Apple Watch Ultra 2 (49mm Titanium)",
        "description": "Rugged 49mm aerospace-grade titanium case, 3000-nit Retina display, dual-frequency GPS, and 36-hour battery.",
        "category": "Apple Watch",
        "price": Decimal("799.00"),
        "stock_quantity": 18,
        "image_url": "https://www.apple.com/assets-www/en_WW/watch/01_product_tile/large/u4_207c7860e.png",
    },
    {
        "sku": "WAT-S10-46",
        "name": "Apple Watch Series 10 (46mm)",
        "description": "Thinnest Apple Watch ever with wide-angle OLED display, S10 SiP, sleep apnea notifications, and fast charging.",
        "category": "Apple Watch",
        "price": Decimal("429.00"),
        "stock_quantity": 30,
        "image_url": "https://www.apple.com/assets-www/en_WW/watch/01_product_tile/large/s12_7e02829c1.png",
    },
    {
        "sku": "WAT-SE2-40",
        "name": "Apple Watch SE (2nd Gen, 40mm)",
        "description": "Essential fitness, heart rate, Crash Detection, and Family Setup features in a lightweight aluminum case.",
        "category": "Apple Watch",
        "price": Decimal("249.00"),
        "stock_quantity": 40,
        "image_url": "https://www.apple.com/assets-www/en_WW/watch/01_product_tile/large/se3_ca8411f54.png",
    },
    # --- AirPods & Audio ---
    {
        "sku": "AUD-APP2-USBC",
        "name": "AirPods Pro (2nd Gen, USB-C)",
        "description": "H2 chip, 2x Active Noise Cancellation, Adaptive Audio, Conversation Awareness, and MagSafe USB-C charging case.",
        "category": "AirPods & Audio",
        "price": Decimal("249.00"),
        "stock_quantity": 50,
        "image_url": "https://www.apple.com/v/iphone/home/cl/images/overview/augment/airpods__ctp50i4y3d26_large.jpg",
    },
    {
        "sku": "AUD-APMAX-USBC",
        "name": "AirPods Max (USB-C)",
        "description": "Over-ear high-fidelity audio with pro-level Active Noise Cancellation, Personalized Spatial Audio, and USB-C.",
        "category": "AirPods & Audio",
        "price": Decimal("549.00"),
        "stock_quantity": 15,
        "image_url": "https://www.apple.com/v/airpods/ag/images/overview/airpods_max_black__x3byrd2venmu_large.png",
    },
    {
        "sku": "AUD-AP4-ANC",
        "name": "AirPods 4 with Active Noise Cancellation",
        "description": "Open-ear design with H2 chip, Active Noise Cancellation, Adaptive Audio, and wireless charging case.",
        "category": "AirPods & Audio",
        "price": Decimal("179.00"),
        "stock_quantity": 45,
        "image_url": "https://www.apple.com/v/airpods/ag/images/overview/hero__gb4d3fd8jnu6_large.jpg",
    },
    {
        "sku": "AUD-HPOD-2G",
        "name": "HomePod (2nd Gen)",
        "description": "Room-filling Spatial Audio smart speaker with high-excursion woofer, temperature/humidity sensor, and Siri.",
        "category": "AirPods & Audio",
        "price": Decimal("299.00"),
        "stock_quantity": 20,
        "image_url": "https://www.apple.com/v/homepod-2nd-generation/e/images/overview/hero_homepod__f002zouobzyy_large.jpg",
    },
    # --- Accessories ---
    {
        "sku": "ACC-PENCIL-PRO",
        "name": "Apple Pencil Pro",
        "description": "Squeeze, barrel roll, haptic feedback, hover, and Find My support for iPad Pro (M4) and iPad Air (M2).",
        "category": "Accessories",
        "price": Decimal("129.00"),
        "stock_quantity": 35,
        "image_url": "https://www.apple.com/assets-www/en_WW/ipad/03_banner_card_2up/large/pencil_c98eff27a.png",
    },
    {
        "sku": "ACC-MKEY-IPD13",
        "name": 'Magic Keyboard for iPad Pro 13" (M4)',
        "description": "Floating cantilever design with aluminum palm rest, 14-key function row, and larger glass trackpad with haptics.",
        "category": "Accessories",
        "price": Decimal("349.00"),
        "stock_quantity": 18,
        "image_url": "https://www.apple.com/assets-www/en_WW/ipad/03_banner_card_2up/large/keyboard_92dba62f4.png",
    },
    {
        "sku": "ACC-MSAF-25W",
        "name": "MagSafe Charger (25W, 1m)",
        "description": "Fast wireless charging up to 25W for iPhone 16 and iPhone 16 Pro with Qi2 compatibility and braided USB-C cable.",
        "category": "Accessories",
        "price": Decimal("39.00"),
        "stock_quantity": 65,
        "image_url": "https://www.apple.com/v/iphone/home/cl/images/overview/essentials/iphone_accessories__ds7uejsudeoi_large.jpg",
    },
]


async def seed_database() -> None:
    """Seed static Apple Store catalog, demo users, sample cart, and order idempotently."""
    await init_db()
    async with AsyncSessionLocal() as session:
        # 1. Seed Users
        for u_data in SEED_USERS:
            existing = await session.scalar(select(User).where(User.email == u_data["email"]))
            if not existing:
                session.add(User(**u_data, password_hash=_hash_demo_password("password123")))
            elif not existing.password_hash:
                existing.password_hash = _hash_demo_password("password123")
        await session.flush()

        # 2. Seed/Sync Static Apple Store Products
        apple_skus = {p["sku"] for p in SEED_PRODUCTS}
        existing_all = (await session.scalars(select(Product))).all()
        for existing_prod in existing_all:
            if existing_prod.sku not in apple_skus:
                existing_prod.is_active = False

        products_by_sku: dict[str, Product] = {}
        for p_data in SEED_PRODUCTS:
            existing = await session.scalar(select(Product).where(Product.sku == p_data["sku"]))
            if not existing:
                prod = Product(**p_data)
                session.add(prod)
                await session.flush()
                products_by_sku[p_data["sku"]] = prod
            else:
                existing.name = p_data["name"]
                existing.description = p_data["description"]
                existing.category = p_data["category"]
                existing.price = p_data["price"]
                existing.image_url = p_data["image_url"]
                existing.is_active = True
                products_by_sku[p_data["sku"]] = existing

        # 3. Seed an initial cart for Alice if she has no active cart
        alice_id = SEED_USERS[0]["id"]
        alice_cart = await session.scalar(
            select(Cart).where(Cart.user_id == alice_id, Cart.status == "active")
        )
        if not alice_cart:
            cart = Cart(user_id=alice_id, status="active", items=[])
            session.add(cart)
            await session.flush()
            magsafe = products_by_sku["ACC-MSAF-25W"]
            session.add(
                CartItem(
                    cart_id=cart.id,
                    product_id=magsafe.id,
                    quantity=1,
                    unit_price=magsafe.price,
                )
            )

        # 4. Seed a past order for Alice if she has no orders
        alice_order = await session.scalar(select(Order).where(Order.user_id == alice_id))
        if not alice_order:
            airpods = products_by_sku["AUD-APP2-USBC"]
            order = Order(
                order_number="APL-2026-1001",
                user_id=alice_id,
                total_amount=airpods.price,
                status="shipped",
                shipping_address=SEED_USERS[0]["preferences"]["default_shipping_address"],
                payment_method="card_ending_4242",
                payment_status="paid",
            )
            session.add(order)
            await session.flush()
            session.add(
                OrderItem(
                    order_id=order.id,
                    product_id=airpods.id,
                    quantity=1,
                    unit_price=airpods.price,
                )
            )

        await session.commit()


async def ensure_seeded() -> None:
    """Run seed_database() once per process in a concurrency-safe manner."""
    global _seeded
    if _seeded:
        return
    async with _seed_lock:
        if _seeded:
            return
        await seed_database()
        _seeded = True
