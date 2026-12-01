from dataclasses import dataclass


@dataclass(frozen=True)
class TableSpec:
    name: str
    keywords: tuple[str, ...]
    ddl: str


TABLE_SPECS: dict[str, TableSpec] = {
    "customers": TableSpec(
        name="customers",
        keywords=(
            "customer", "customers", "client", "buyer", "segment", "enterprise",
            "mid-market", "smb", "consumer", "city", "country", "region", "email", "signup",
        ),
        ddl=(
            "CREATE TABLE customers (\n"
            "  customer_id INT PRIMARY KEY,\n"
            "  full_name VARCHAR(120),\n"
            "  email VARCHAR(160),\n"
            "  segment ENUM('Enterprise', 'Mid-Market', 'SMB', 'Consumer'),\n"
            "  city VARCHAR(80),\n"
            "  country VARCHAR(80),\n"
            "  created_at DATETIME\n"
            ");"
        ),
    ),
    "products": TableSpec(
        name="products",
        keywords=(
            "product", "products", "item", "sku", "category", "electronics",
            "software", "office", "accessories", "home", "price", "cost", "margin", "profit",
        ),
        ddl=(
            "CREATE TABLE products (\n"
            "  product_id INT PRIMARY KEY,\n"
            "  sku VARCHAR(40),\n"
            "  name VARCHAR(140),\n"
            "  category ENUM('Electronics', 'Software', 'Office', 'Accessories', 'Home'),\n"
            "  unit_price DECIMAL(10, 2),\n"
            "  cost_price DECIMAL(10, 2)\n"
            ");"
        ),
    ),
    "orders": TableSpec(
        name="orders",
        keywords=(
            "order", "orders", "sale", "sales", "revenue", "amount", "total",
            "shipping", "shipped", "completed", "processing", "cancelled", "month", "date",
        ),
        ddl=(
            "CREATE TABLE orders (\n"
            "  order_id INT PRIMARY KEY,\n"
            "  customer_id INT REFERENCES customers(customer_id),\n"
            "  order_date DATE,\n"
            "  status ENUM('completed', 'processing', 'cancelled', 'refunded'),\n"
            "  shipping_date DATE,\n"
            "  total_amount DECIMAL(12, 2)\n"
            ");"
        ),
    ),
    "order_items": TableSpec(
        name="order_items",
        keywords=(
            "quantity", "units", "sold", "basket", "line item", "order_items",
            "product", "products", "top selling", "best selling", "margin", "profit",
        ),
        ddl=(
            "CREATE TABLE order_items (\n"
            "  item_id INT PRIMARY KEY,\n"
            "  order_id INT REFERENCES orders(order_id),\n"
            "  product_id INT REFERENCES products(product_id),\n"
            "  quantity INT,\n"
            "  unit_price DECIMAL(10, 2)\n"
            ");"
        ),
    ),
    "payments": TableSpec(
        name="payments",
        keywords=(
            "payment", "payments", "paid", "credit_card", "credit card", "bank_transfer",
            "bank transfer", "paypal", "wire", "method", "transaction", "settled",
        ),
        ddl=(
            "CREATE TABLE payments (\n"
            "  payment_id INT PRIMARY KEY,\n"
            "  order_id INT REFERENCES orders(order_id),\n"
            "  payment_method ENUM('credit_card', 'bank_transfer', 'paypal', 'wire'),\n"
            "  payment_status ENUM('paid', 'pending', 'failed', 'refunded'),\n"
            "  paid_amount DECIMAL(12, 2),\n"
            "  paid_at DATETIME\n"
            ");"
        ),
    ),
    "refunds": TableSpec(
        name="refunds",
        keywords=(
            "refund", "refunds", "refunded", "return", "returned", "reason", "damaged",
        ),
        ddl=(
            "CREATE TABLE refunds (\n"
            "  refund_id INT PRIMARY KEY,\n"
            "  order_id INT REFERENCES orders(order_id),\n"
            "  refund_amount DECIMAL(12, 2),\n"
            "  reason VARCHAR(160),\n"
            "  refunded_at DATETIME\n"
            ");"
        ),
    ),
}

TABLE_ORDER = ("customers", "products", "orders", "order_items", "payments", "refunds")


class SchemaLinker:
    """Selects relevant analytics tables and FK bridge tables for a user question."""

    def select_tables(self, question: str, max_core: int = 3) -> list[str]:
        text = question.lower()
        scores: list[tuple[int, str]] = []
        for name in TABLE_ORDER:
            hits = sum(1 for kw in TABLE_SPECS[name].keywords if kw in text)
            scores.append((hits, name))

        scores.sort(key=lambda pair: (-pair[0], TABLE_ORDER.index(pair[1])))
        matched = [name for hits, name in scores if hits > 0][:max_core]
        if not matched:
            matched = ["customers", "orders", "order_items"]

        selected = set(matched)
        # Include FK bridge tables whenever a multi-hop join path is implied.
        if ("payments" in selected or "refunds" in selected) and (
            "customers" in selected or "products" in selected or "order_items" in selected
        ):
            selected.add("orders")
        if "customers" in selected and ("products" in selected or "order_items" in selected):
            selected.add("orders")
        if "products" in selected and ("customers" in selected or "orders" in selected or "payments" in selected or "refunds" in selected):
            selected.add("order_items")
            selected.add("orders")

        return [name for name in TABLE_ORDER if name in selected]

    def build_ddl(self, selected_tables: list[str]) -> str:
        return "\n\n".join(TABLE_SPECS[name].ddl for name in selected_tables if name in TABLE_SPECS)

    def link(self, question: str) -> tuple[list[str], str]:
        tables = self.select_tables(question)
        return tables, self.build_ddl(tables)
