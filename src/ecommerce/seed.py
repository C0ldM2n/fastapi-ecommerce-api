from typing import NamedTuple

from sqlalchemy.exc import IntegrityError

from ecommerce.core.counts import VersionedCounts
from ecommerce.core.crud import CRUDService
from ecommerce.core.exceptions.db import map_integrity_error
from ecommerce.modules.brands.models import Brand
from ecommerce.modules.brands.schemas import BrandCreate, BrandUpdate
from ecommerce.modules.categories.schemas import CategoryCreate
from ecommerce.modules.categories.service import CategoryService
from ecommerce.modules.products.schemas import ProductCreate, VariantCreate
from ecommerce.modules.products.service import ProductService, VariantService
from ecommerce.uow import AppUnitOfWork

BRANDS = ["Nordlicht", "Brightpath", "Kestrel", "Oakline"]


class Group(NamedTuple):
    option: str
    values: list[str]
    products: list[tuple[str, int]]  # name, base price in cents


TREE: dict[str, dict[str, Group]] = {
    "Electronics": {
        "Phones": Group(
            "storage",
            ["128GB", "256GB", "512GB"],
            [
                ("Aurora One", 49900),
                ("Aurora Mini", 39900),
                ("Aurora Max", 99900),
                ("Pulse S", 29900),
                ("Pulse Pro", 69900),
                ("Pulse Lite", 19900),
            ],
        ),
        "Laptops": Group(
            "memory",
            ["16GB", "32GB"],
            [
                ("Slate 13", 89900),
                ("Slate 15", 99900),
                ("Slate Pro", 189900),
                ("Ridge Air", 79900),
                ("Ridge Studio", 159900),
                ("Ridge Go", 59900),
            ],
        ),
    },
    "Home": {
        "Kitchen": Group(
            "color",
            ["black", "white", "steel"],
            [
                ("Ember Kettle", 4900),
                ("Ember Toaster", 6900),
                ("Cast Skillet", 3900),
                ("Cast Dutch Oven", 14900),
                ("Keen Knife Set", 9900),
                ("Keen Cutting Board", 1900),
            ],
        ),
        "Lighting": Group(
            "finish",
            ["warm", "cool"],
            [
                ("Halo Desk Lamp", 3900),
                ("Halo Floor Lamp", 8900),
                ("Beam Pendant", 12900),
                ("Beam Spot", 2900),
                ("Glow Strip", 2400),
                ("Glow Bulb Pack", 1500),
            ],
        ),
    },
}


async def seed_catalog(
    uow: AppUnitOfWork, counts: VersionedCounts, max_depth: int
) -> int:
    """Creates the demo catalog through the services and returns the product count.

    Creates no users. The first write fails on its unique slug when the catalog is
    already there; a rerun after a partial failure fails the same way, so reset the
    database and seed again.
    """
    try:
        return await _seed(uow, counts, max_depth)
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc


async def _seed(uow: AppUnitOfWork, counts: VersionedCounts, max_depth: int) -> int:
    brands: CRUDService[Brand, BrandCreate, BrandUpdate] = CRUDService(
        uow, lambda: uow.brands
    )
    categories = CategoryService(uow, max_depth, counts)
    products = ProductService(uow, counts)
    variants = VariantService(uow, counts)
    brand_ids = [(await brands.create(BrandCreate(name=n))).id for n in BRANDS]
    created = 0
    for top_name, groups in TREE.items():
        top = await categories.create(CategoryCreate(name=top_name))
        for name, group in groups.items():
            category = await categories.create(
                CategoryCreate(name=name, parent_id=top.id)
            )
            for i, (product_name, base_price) in enumerate(group.products):
                product = await products.create(
                    ProductCreate(
                        name=product_name,
                        description=f"{product_name}, demo {name.lower()} data.",
                        brand_id=brand_ids[i % len(brand_ids)],
                        category_id=category.id,
                    )
                )
                await variants.add_many(
                    product.id,
                    [
                        VariantCreate(
                            sku=f"{product.slug}-{value.lower()}",
                            price=base_price + j * 1000,
                            stock=20 + ((i + j) % 4) * 10,
                            options={group.option: value},
                        )
                        for j, value in enumerate(group.values)
                    ],
                )
                created += 1
    return created
