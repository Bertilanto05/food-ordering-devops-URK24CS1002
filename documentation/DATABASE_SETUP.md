# Database Setup

The application initializes SQLite automatically when `app.py` is imported or
run. The database is located at `database/food_ordering.db`, relative to the
application file. Its parent folder is created if needed.

## Tables

- `users` — customer details and Werkzeug password hashes; role defaults to
  `customer`.
- `restaurants` — restaurant name, description and address.
- `menu_items` — dish details, price and availability, linked to a restaurant.
- `cart_items` — item quantity, linked to either a signed-in user or a guest
  browser session and to a menu item.
- `orders` — customer, total, delivery-address snapshot, order status and
  creation time.
- `order_items` — item name/price snapshot and quantity for each order.
- `payments` — one simulated payment method, transaction ID, amount and status
  per order. Cash on delivery has a pending status and no transaction ID.
- `delivery` — delivery person/contact/status, one record per order.

Foreign-key enforcement is enabled on every application database connection.
When an older project database is found without declared foreign keys, startup
renames the legacy `deliveries` table if needed, rebuilds tables in a
transaction and copies existing rows before old tables are removed. It also
adds the new cart, availability, address and transaction-ID fields without
discarding existing records. A foreign-key integrity check runs at startup.

The schema is maintained in `database/init.sql`; connection and transaction
helpers are in `database/db.py`. A new database is intentionally empty rather
than being populated with permanent sample data. Add restaurants and menu items
after signing in as the administrator. All SQL values received from forms are
passed as bound parameters, and order placement/payment/delivery updates use
transactions where multiple related records change.

## Read-only inspection queries

```sql
SELECT name FROM sqlite_master
WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name;
SELECT * FROM cart_items;
SELECT id, user_id, total, customer_address, status FROM orders;
SELECT order_id, method, status, transaction_id FROM payments;
SELECT order_id, delivery_person, phone, status FROM delivery;
PRAGMA foreign_key_check;
```

For table browsing and SQL inspection, see the DB Browser for SQLite steps in
the project [README](../README.md#database-inspection-with-db-browser-for-sqlite).
