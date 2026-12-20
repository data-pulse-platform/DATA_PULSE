import csv
import random
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path


TOTAL_ORDER_COUNT = 10_000
BATCH_ORDER_COUNT = 3_000
RANDOM_SEED = 20_261_220
CSV_COLUMNS = (
    "order_id",
    "customer_id",
    "product_id",
    "order_date",
    "quantity",
    "unit_price",
    "total_amount",
    "region",
    "order_status",
)

OUTPUT_DIRECTORY = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "synthetic"
    / "retail"
)


def _generate_snapshot() -> list[dict[str, str]]:
    rng = random.Random(RANDOM_SEED)
    start_date = date(2025, 1, 1)
    regions = ("Northeast", "Midwest", "South", "West")
    statuses = ("pending", "processing", "shipped", "delivered", "cancelled")
    orders = []

    for order_number in range(1, TOTAL_ORDER_COUNT + 1):
        quantity = rng.randint(1, 10)
        unit_price = Decimal(rng.randint(100, 50_000)) / Decimal("100")
        total_amount = (unit_price * quantity).quantize(Decimal("0.01"))
        order_date = start_date + timedelta(days=rng.randrange(365))

        orders.append(
            {
                "order_id": f"ORD-{order_number:06d}",
                "customer_id": f"CUST-{rng.randint(1, 2_000):05d}",
                "product_id": f"PROD-{rng.randint(1, 500):04d}",
                "order_date": order_date.isoformat(),
                "quantity": str(quantity),
                "unit_price": f"{unit_price:.2f}",
                "total_amount": f"{total_amount:.2f}",
                "region": rng.choice(regions),
                "order_status": rng.choice(statuses),
            }
        )

    return orders


def _write_orders(path: Path, orders: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(
            csv_file,
            fieldnames=CSV_COLUMNS,
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(orders)


def generate_datasets(output_directory: Path = OUTPUT_DIRECTORY) -> dict[str, Path]:
    snapshot = _generate_snapshot()
    healthy_batch = snapshot[:BATCH_ORDER_COUNT]
    interrupted_batch = snapshot[:BATCH_ORDER_COUNT]

    paths = {
        "snapshot": output_directory / "orders_snapshot_10000.csv",
        "healthy": output_directory / "orders_healthy_3000.csv",
        "interrupted": output_directory / "orders_interrupted_received_3000.csv",
    }

    _write_orders(paths["snapshot"], snapshot)
    _write_orders(paths["healthy"], healthy_batch)
    _write_orders(paths["interrupted"], interrupted_batch)
    return paths


def main() -> None:
    paths = generate_datasets()
    for dataset_name, path in paths.items():
        row_count = TOTAL_ORDER_COUNT if dataset_name == "snapshot" else BATCH_ORDER_COUNT
        print(f"{dataset_name}: {row_count} rows -> {path}")


if __name__ == "__main__":
    main()
