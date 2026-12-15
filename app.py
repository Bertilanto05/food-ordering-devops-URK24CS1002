import math
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from functools import wraps
from pathlib import Path

from database.db import connect_database, transaction
from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash


app = Flask(__name__)
app.secret_key = os.environ.get(
    "FLASK_SECRET_KEY", "local-demo-key-change-before-deployment"
)
app.config["DATABASE"] = Path(app.root_path) / "database" / "food_ordering.db"
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME") or "admin"
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD") or "admin123"
DELIVERY_STATUSES = ("Assigned", "Picked Up", "Out for Delivery", "Delivered")
PAYMENT_METHODS = ("UPI", "Card (Demo)", "Cash on Delivery")


def get_db():
    """Open the shared SQLite database and enforce declared foreign keys."""
    return connect_database(app.config["DATABASE"])


@contextmanager
def database():
    """Provide one transaction-scoped connection and always close it."""
    with transaction(app.config["DATABASE"]) as connection:
        yield connection


def _create_schema(connection):
    schema_path = Path(__file__).parent / "database" / "init.sql"
    connection.executescript(schema_path.read_text(encoding="utf-8"))


def _migrate_foreign_keys(connection):
    """Rebuild legacy tables without foreign keys while retaining their rows."""
    tables_exist = {
        row["name"]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }
    if "deliveries" in tables_exist and "delivery" not in tables_exist:
        connection.execute("ALTER TABLE deliveries RENAME TO delivery")

    required_foreign_keys = {
        "menu_items": {"restaurants"},
        "cart_items": {"users", "menu_items"},
        "orders": {"users"},
        "order_items": {"orders", "menu_items"},
        "payments": {"orders"},
        "delivery": {"orders"},
    }
    has_required_keys = all(
        expected.issubset(
            {
                row["table"]
                for row in connection.execute(
                    "PRAGMA foreign_key_list({})".format(table)
                ).fetchall()
            }
        )
        for table, expected in required_foreign_keys.items()
    )
    if has_required_keys:
        return

    tables = {
        "users": """
            CREATE TABLE users_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
                phone TEXT, address TEXT,
                role TEXT NOT NULL DEFAULT 'customer'
            )""",
        "restaurants": """
            CREATE TABLE restaurants_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
                description TEXT, address TEXT
            )""",
        "menu_items": """
            CREATE TABLE menu_items_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                restaurant_id INTEGER NOT NULL, name TEXT NOT NULL,
                description TEXT, price REAL NOT NULL CHECK (price >= 0),
                available INTEGER NOT NULL DEFAULT 1 CHECK (available IN (0, 1)),
                FOREIGN KEY (restaurant_id) REFERENCES restaurants_new(id)
            )""",
        "cart_items": """
            CREATE TABLE cart_items_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER, session_id TEXT, menu_item_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL CHECK (quantity BETWEEN 1 AND 50),
                CHECK (
                    (user_id IS NOT NULL AND session_id IS NULL) OR
                    (user_id IS NULL AND session_id IS NOT NULL)
                ),
                FOREIGN KEY (user_id) REFERENCES users_new(id),
                FOREIGN KEY (menu_item_id) REFERENCES menu_items_new(id)
            )""",
        "orders": """
            CREATE TABLE orders_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL, total REAL NOT NULL CHECK (total >= 0),
                status TEXT NOT NULL DEFAULT 'Order Placed', created_at TEXT NOT NULL,
                customer_address TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (user_id) REFERENCES users_new(id)
            )""",
        "order_items": """
            CREATE TABLE order_items_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL, menu_item_id INTEGER NOT NULL,
                item_name TEXT NOT NULL, quantity INTEGER NOT NULL CHECK (quantity > 0),
                price REAL NOT NULL CHECK (price >= 0),
                FOREIGN KEY (order_id) REFERENCES orders_new(id),
                FOREIGN KEY (menu_item_id) REFERENCES menu_items_new(id)
            )""",
        "payments": """
            CREATE TABLE payments_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL UNIQUE,
                method TEXT NOT NULL, amount REAL NOT NULL CHECK (amount >= 0),
                status TEXT NOT NULL, transaction_id TEXT,
                FOREIGN KEY (order_id) REFERENCES orders_new(id)
            )""",
        "delivery": """
            CREATE TABLE delivery_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL UNIQUE,
                delivery_person TEXT NOT NULL, phone TEXT,
                status TEXT NOT NULL DEFAULT 'Assigned',
                FOREIGN KEY (order_id) REFERENCES orders_new(id)
            )""",
    }
    columns = {
        "users": ("id", "name", "email", "password", "phone", "address", "role"),
        "restaurants": ("id", "name", "description", "address"),
        "menu_items": (
            "id", "restaurant_id", "name", "description", "price", "available"
        ),
        "cart_items": ("id", "user_id", "session_id", "menu_item_id", "quantity"),
        "orders": (
            "id", "user_id", "total", "status", "created_at", "customer_address"
        ),
        "order_items": (
            "id", "order_id", "menu_item_id", "item_name", "quantity", "price"
        ),
        "payments": (
            "id", "order_id", "method", "amount", "status", "transaction_id"
        ),
        "delivery": (
            "id", "order_id", "delivery_person", "phone", "status"
        ),
    }
    defaults = {
        "users": {"role": "'customer'"},
        "menu_items": {"available": "1"},
        "cart_items": {"user_id": "NULL", "session_id": "'legacy'"},
        "orders": {"customer_address": "''"},
        "payments": {"transaction_id": "NULL"},
    }
    connection.commit()
    connection.execute("PRAGMA foreign_keys = OFF")
    try:
        connection.execute("BEGIN")
        for statement in tables.values():
            connection.execute(statement)
        for table, table_columns in columns.items():
            old_columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info({})".format(table)
                ).fetchall()
            }
            selected = []
            for column in table_columns:
                if column in old_columns:
                    selected.append(column)
                elif column in defaults.get(table, {}):
                    selected.append(defaults[table][column])
                else:
                    raise sqlite3.DatabaseError(
                        "Cannot migrate {}: missing required column {}.".format(
                            table, column
                        )
                    )
            names = ", ".join(table_columns)
            connection.execute(
                "INSERT INTO {}_new ({}) SELECT {} FROM {}".format(
                    table, names, ", ".join(selected), table
                )
            )
        for table in (
            "delivery",
            "payments",
            "order_items",
            "cart_items",
            "orders",
            "menu_items",
            "restaurants",
            "users",
        ):
            connection.execute("DROP TABLE {}".format(table))
        for table in tables:
            new_name = "delivery_new" if table == "delivery" else table + "_new"
            connection.execute("ALTER TABLE {} RENAME TO {}".format(new_name, table))
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS cart_items_user_item_unique
            ON cart_items(user_id, menu_item_id) WHERE user_id IS NOT NULL;
        CREATE UNIQUE INDEX IF NOT EXISTS cart_items_session_item_unique
            ON cart_items(session_id, menu_item_id) WHERE session_id IS NOT NULL;
        CREATE UNIQUE INDEX IF NOT EXISTS payments_transaction_id_unique
            ON payments(transaction_id) WHERE transaction_id IS NOT NULL;
        """
    )


def init_db():
    """Create or safely upgrade the application database."""
    connection = get_db()
    try:
        tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        if "deliveries" in tables and "delivery" not in tables:
            connection.execute("ALTER TABLE deliveries RENAME TO delivery")
            connection.commit()
        _create_schema(connection)
        user_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(users)")
        }
        if "role" not in user_columns:
            connection.execute(
                "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'customer'"
            )
            connection.commit()
        column_migrations = {
            "menu_items": (
                "available INTEGER NOT NULL DEFAULT 1 CHECK (available IN (0, 1))",
            ),
            "orders": ("customer_address TEXT NOT NULL DEFAULT ''",),
            "payments": ("transaction_id TEXT",),
        }
        for table, definitions in column_migrations.items():
            existing_columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info({})".format(table)
                ).fetchall()
            }
            for definition in definitions:
                column_name = definition.split()[0]
                if column_name not in existing_columns:
                    connection.execute(
                        "ALTER TABLE {} ADD COLUMN {}".format(table, definition)
                    )
        connection.commit()
        _migrate_foreign_keys(connection)
        connection.execute(
            """CREATE UNIQUE INDEX IF NOT EXISTS payments_transaction_id_unique
               ON payments(transaction_id) WHERE transaction_id IS NOT NULL"""
        )
        connection.commit()

        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise sqlite3.IntegrityError(
                "Foreign-key integrity check failed: {}".format(violations)
            )
    finally:
        connection.close()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if (
            "admin_username" not in session
            or session.get("role") != "admin"
        ):
            flash("Administrator login is required.", "warning")
            return redirect(url_for("admin_login"))
        return view(*args, **kwargs)

    return wrapped


@app.before_request
def protect_post_requests():
    token = session.get("_csrf_token")
    if request.method == "POST":
        submitted_token = request.form.get("csrf_token", "")
        if not token or not secrets.compare_digest(token, submitted_token):
            abort(400, description="The form security token is invalid. Reload and retry.")


@app.context_processor
def provide_csrf_token():
    def csrf_token():
        if "_csrf_token" not in session:
            session["_csrf_token"] = secrets.token_urlsafe(32)
        return session["_csrf_token"]

    return {"csrf_token": csrf_token}


def _clean_required(form, field, label):
    value = form.get(field, "").strip()
    if not value:
        raise ValueError("{} is required.".format(label))
    return value


def _cart_owner():
    if session.get("user_id") is not None:
        return "user_id", session["user_id"]
    session_id = session.get("_cart_session_id")
    if not session_id:
        session_id = secrets.token_urlsafe(24)
        session["_cart_session_id"] = session_id
    return "session_id", session_id


def _merge_guest_cart(connection, user_id):
    session_id = session.get("_cart_session_id")
    if not session_id:
        return
    guest_items = connection.execute(
        "SELECT menu_item_id, quantity FROM cart_items WHERE session_id = ?",
        (session_id,),
    ).fetchall()
    for row in guest_items:
        current = connection.execute(
            """SELECT quantity FROM cart_items
               WHERE user_id = ? AND menu_item_id = ?""",
            (user_id, row["menu_item_id"]),
        ).fetchone()
        quantity = min(50, row["quantity"] + (current["quantity"] if current else 0))
        if current:
            connection.execute(
                """UPDATE cart_items SET quantity = ?
                   WHERE user_id = ? AND menu_item_id = ?""",
                (quantity, user_id, row["menu_item_id"]),
            )
        else:
            connection.execute(
                """INSERT INTO cart_items(user_id, menu_item_id, quantity)
                   VALUES (?, ?, ?)""",
                (user_id, row["menu_item_id"], quantity),
            )
    connection.execute("DELETE FROM cart_items WHERE session_id = ?", (session_id,))
    session.pop("_cart_session_id", None)


def _cart_details(connection):
    owner_column, owner_id = _cart_owner()
    _import_legacy_cart(connection, owner_column, owner_id)
    rows = connection.execute(
        """SELECT m.*, c.quantity FROM cart_items c
           JOIN menu_items m ON m.id = c.menu_item_id
           WHERE c.{} = ? ORDER BY m.name""".format(owner_column),
        (owner_id,),
    ).fetchall()
    items = []
    total = 0.0
    for item in rows:
        subtotal = item["price"] * item["quantity"]
        items.append(
            {
                "item": item,
                "quantity": item["quantity"],
                "subtotal": subtotal,
            }
        )
        total += subtotal
    return items, total


def _import_legacy_cart(connection, owner_column, owner_id):
    legacy_cart = session.pop("cart", {})
    if not isinstance(legacy_cart, dict):
        return
    for item_id, raw_quantity in legacy_cart.items():
        try:
            item_id = int(item_id)
            quantity = int(raw_quantity)
        except (TypeError, ValueError):
            continue
        if quantity < 1 or quantity > 50:
            continue
        item = connection.execute(
            "SELECT id, available FROM menu_items WHERE id = ?", (item_id,)
        ).fetchone()
        if not item or not item["available"]:
            continue
        existing = connection.execute(
            "SELECT quantity FROM cart_items WHERE {} = ? AND menu_item_id = ?".format(
                owner_column
            ),
            (owner_id, item_id),
        ).fetchone()
        if existing:
            connection.execute(
                "UPDATE cart_items SET quantity = ? WHERE {} = ? AND menu_item_id = ?".format(
                    owner_column
                ),
                (min(50, existing["quantity"] + quantity), owner_id, item_id),
            )
        else:
            connection.execute(
                "INSERT INTO cart_items({}, menu_item_id, quantity) VALUES (?, ?, ?)".format(
                    owner_column
                ),
                (owner_id, item_id, quantity),
            )


@app.route("/")
def home():
    with database() as connection:
        restaurants = connection.execute(
            "SELECT * FROM restaurants ORDER BY name"
        ).fetchall()
    return render_template("index.html", restaurants=restaurants)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        try:
            name = _clean_required(request.form, "name", "Name")
            email = _clean_required(request.form, "email", "Email").lower()
            password = request.form.get("password", "")
            if "@" not in email:
                raise ValueError("Enter a valid email address.")
            if len(password) < 8:
                raise ValueError("Password must contain at least 8 characters.")
            with database() as connection:
                connection.execute(
                    """INSERT INTO users(name, email, password, phone, address)
                       VALUES (?, ?, ?, ?, ?)""",
                    (
                        name,
                        email,
                        generate_password_hash(password),
                        request.form.get("phone", "").strip(),
                        request.form.get("address", "").strip(),
                    ),
                )
            flash("Registration successful. Please log in.", "success")
            return redirect(url_for("login"))
        except ValueError as error:
            flash(str(error), "danger")
        except sqlite3.IntegrityError:
            flash("This email is already registered.", "danger")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        with database() as connection:
            user = connection.execute(
                "SELECT * FROM users WHERE email = ?", (email,)
            ).fetchone()
        if user and check_password_hash(user["password"], password):
            with database() as connection:
                guest_column, guest_owner_id = _cart_owner()
                _import_legacy_cart(connection, guest_column, guest_owner_id)
                _merge_guest_cart(connection, user["id"])
            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            session["role"] = user["role"]
            flash("Welcome back!", "success")
            return redirect(url_for("home"))
        flash("Invalid email or password.", "danger")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("home"))


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    with database() as connection:
        if request.method == "POST":
            try:
                name = _clean_required(request.form, "name", "Name")
            except ValueError as error:
                flash(str(error), "danger")
            else:
                connection.execute(
                    "UPDATE users SET name = ?, phone = ?, address = ? WHERE id = ?",
                    (
                        name,
                        request.form.get("phone", "").strip(),
                        request.form.get("address", "").strip(),
                        session["user_id"],
                    ),
                )
                session["user_name"] = name
                flash("Profile updated.", "success")
        user = connection.execute(
            "SELECT * FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()
    return render_template("profile.html", user=user)


@app.route("/restaurants")
def restaurants():
    search = request.args.get("q", "").strip()
    with database() as connection:
        if search:
            pattern = "%" + search + "%"
            rows = connection.execute(
                """SELECT * FROM restaurants
                   WHERE name LIKE ? OR description LIKE ? OR address LIKE ?
                   ORDER BY name""",
                (pattern, pattern, pattern),
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM restaurants ORDER BY name"
            ).fetchall()
    return render_template("restaurants.html", restaurants=rows, search=search)


@app.route("/menu/<int:restaurant_id>")
def menu(restaurant_id):
    with database() as connection:
        restaurant = connection.execute(
            "SELECT * FROM restaurants WHERE id = ?", (restaurant_id,)
        ).fetchone()
        items = connection.execute(
            """SELECT * FROM menu_items
               WHERE restaurant_id = ? AND available = 1 ORDER BY name""",
            (restaurant_id,),
        ).fetchall()
    if not restaurant:
        flash("Restaurant not found.", "danger")
        return redirect(url_for("restaurants"))
    return render_template("menu.html", restaurant=restaurant, items=items)


@app.route("/cart")
def cart():
    with database() as connection:
        items, total = _cart_details(connection)
    return render_template("cart.html", items=items, total=total)


@app.route("/cart/add/<int:item_id>", methods=["POST"])
def add_to_cart(item_id):
    owner_column, owner_id = _cart_owner()
    with database() as connection:
        _import_legacy_cart(connection, owner_column, owner_id)
        item = connection.execute(
            "SELECT id, available FROM menu_items WHERE id = ?", (item_id,)
        ).fetchone()
        if not item:
            flash("Food item not found.", "danger")
            return redirect(url_for("restaurants"))
        if not item["available"]:
            flash("This food item is currently unavailable.", "warning")
            return redirect(url_for("cart"))
        existing = connection.execute(
            "SELECT quantity FROM cart_items WHERE {} = ? AND menu_item_id = ?".format(
                owner_column
            ),
            (owner_id, item_id),
        ).fetchone()
        quantity = (existing["quantity"] if existing else 0) + 1
        if quantity > 50:
            flash("A maximum of 50 units per item can be ordered.", "warning")
        elif existing:
            connection.execute(
                "UPDATE cart_items SET quantity = ? WHERE {} = ? AND menu_item_id = ?".format(
                    owner_column
                ),
                (quantity, owner_id, item_id),
            )
            flash("Item added to your cart.", "success")
        else:
            connection.execute(
                "INSERT INTO cart_items({}, menu_item_id, quantity) VALUES (?, ?, 1)".format(
                    owner_column
                ),
                (owner_id, item_id),
            )
            flash("Item added to your cart.", "success")
    return redirect(url_for("cart"))


@app.route("/cart/update", methods=["POST"])
def update_cart():
    owner_column, owner_id = _cart_owner()
    with database() as connection:
        _import_legacy_cart(connection, owner_column, owner_id)
        cart_item_ids = connection.execute(
            "SELECT menu_item_id FROM cart_items WHERE {} = ?".format(owner_column),
            (owner_id,),
        ).fetchall()
        for row in cart_item_ids:
            item_id = str(row["menu_item_id"])
            raw_quantity = request.form.get(item_id, "0")
            try:
                quantity = int(raw_quantity)
            except ValueError:
                flash("Enter a whole-number quantity for each item.", "danger")
                return redirect(url_for("cart"))
            if quantity < 0 or quantity > 50:
                flash("Quantities must be between 0 and 50.", "danger")
                return redirect(url_for("cart"))
            if quantity == 0:
                connection.execute(
                    "DELETE FROM cart_items WHERE {} = ? AND menu_item_id = ?".format(
                        owner_column
                    ),
                    (owner_id, row["menu_item_id"]),
                )
            else:
                connection.execute(
                    """UPDATE cart_items SET quantity = ?
                       WHERE {} = ? AND menu_item_id = ?""".format(owner_column),
                    (quantity, owner_id, row["menu_item_id"]),
                )
    flash("Cart updated.", "success")
    return redirect(url_for("cart"))


@app.route("/checkout", methods=["GET", "POST"])
@login_required
def checkout():
    with database() as connection:
        items, total = _cart_details(connection)
        user = connection.execute(
            "SELECT address FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()
        if request.method == "GET":
            return render_template(
                "checkout.html",
                items=items,
                total=total,
                customer_address=user["address"] or "",
            )
        if not items:
            flash("Your cart is empty or no longer contains valid items.", "warning")
            return redirect(url_for("cart"))
        if any(not row["item"]["available"] for row in items):
            flash("Remove unavailable food items before placing your order.", "warning")
            return redirect(url_for("cart"))
        try:
            address = _clean_required(request.form, "customer_address", "Delivery address")
        except ValueError as error:
            flash(str(error), "danger")
            return redirect(url_for("checkout"))
        owner_column, owner_id = _cart_owner()
        with connection:
            cursor = connection.execute(
                """INSERT INTO orders
                   (user_id, total, status, created_at, customer_address)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    session["user_id"],
                    total,
                    "Awaiting Payment",
                    datetime.now().strftime("%Y-%m-%d %H:%M"),
                    address,
                ),
            )
            order_id = cursor.lastrowid
            connection.executemany(
                """INSERT INTO order_items
                   (order_id, menu_item_id, item_name, quantity, price)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    (
                        order_id,
                        row["item"]["id"],
                        row["item"]["name"],
                        row["quantity"],
                        row["item"]["price"],
                    )
                    for row in items
                ),
            )
            connection.execute(
                "DELETE FROM cart_items WHERE {} = ?".format(owner_column),
                (owner_id,),
            )
    session.pop("_cart_session_id", None)
    return redirect(url_for("payment", order_id=order_id))


@app.route("/payment/<int:order_id>", methods=["GET", "POST"])
@login_required
def payment(order_id):
    with database() as connection:
        order = connection.execute(
            "SELECT * FROM orders WHERE id = ? AND user_id = ?",
            (order_id, session["user_id"]),
        ).fetchone()
        if not order:
            flash("Order not found.", "danger")
            return redirect(url_for("my_orders"))
        existing = connection.execute(
            "SELECT * FROM payments WHERE order_id = ?", (order_id,)
        ).fetchone()
        if request.method == "POST" and not existing:
            method = request.form.get("method", "")
            if method not in PAYMENT_METHODS:
                flash("Select a valid payment method.", "danger")
                return render_template(
                    "payment.html", order=order, payment=existing
                )
            status = "Pending" if method == "Cash on Delivery" else "Successful (Demo)"
            transaction_id = (
                "DEMO-" + secrets.token_hex(8).upper()
                if status.startswith("Successful")
                else None
            )
            with connection:
                connection.execute(
                    """INSERT INTO payments
                       (order_id, method, amount, status, transaction_id)
                       VALUES (?, ?, ?, ?, ?)""",
                    (order_id, method, order["total"], status, transaction_id),
                )
                connection.execute(
                    "UPDATE orders SET status = ? WHERE id = ?",
                    ("Confirmed" if status.startswith("Successful") else "Order Placed", order_id),
                )
            flash(
                "Demo payment recorded. No real money is charged."
                if method != "Cash on Delivery"
                else "Cash on delivery selected. Payment will remain pending until collected.",
                "success",
            )
            return redirect(url_for("track_order", order_id=order_id))
    return render_template("payment.html", order=order, payment=existing)


@app.route("/orders")
@login_required
def my_orders():
    with database() as connection:
        orders = connection.execute(
            """SELECT o.*, p.status AS payment_status
               FROM orders o LEFT JOIN payments p ON p.order_id = o.id
               WHERE o.user_id = ? ORDER BY o.id DESC""",
            (session["user_id"],),
        ).fetchall()
    return render_template("orders.html", orders=orders)


@app.route("/track/<int:order_id>")
@login_required
def track_order(order_id):
    with database() as connection:
        order = connection.execute(
            "SELECT * FROM orders WHERE id = ? AND user_id = ?",
            (order_id, session["user_id"]),
        ).fetchone()
        items = (
            connection.execute(
                "SELECT * FROM order_items WHERE order_id = ?", (order_id,)
            ).fetchall()
            if order
            else []
        )
        payment_row = (
            connection.execute(
                "SELECT * FROM payments WHERE order_id = ?", (order_id,)
            ).fetchone()
            if order
            else None
        )
        delivery = (
            connection.execute(
                "SELECT * FROM delivery WHERE order_id = ?", (order_id,)
            ).fetchone()
            if order
            else None
        )
    if not order:
        flash("Order not found.", "danger")
        return redirect(url_for("my_orders"))
    return render_template(
        "tracking.html",
        order=order,
        items=items,
        payment=payment_row,
        delivery=delivery,
        delivery_statuses=DELIVERY_STATUSES,
    )


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if secrets.compare_digest(
            username.encode(), ADMIN_USERNAME.encode()
        ) and secrets.compare_digest(
            password.encode(), ADMIN_PASSWORD.encode()
        ):
            session.clear()
            session["admin_username"] = username
            session["role"] = "admin"
            flash("Administrator signed in.", "success")
            return redirect(url_for("delivery_management"))
        flash("Invalid administrator username or password.", "danger")
    return render_template("admin_login.html")


@app.route("/admin/logout", methods=["POST"])
@admin_required
def admin_logout():
    session.clear()
    flash("Administrator signed out.", "info")
    return redirect(url_for("home"))


@app.route("/admin/delivery", methods=["GET", "POST"])
@admin_required
def delivery_management():
    if request.method == "POST":
        try:
            order_id = int(request.form.get("order_id", ""))
            person = _clean_required(request.form, "delivery_person", "Delivery person")
            status = request.form.get("status", "")
            if status not in DELIVERY_STATUSES:
                raise ValueError("Select a valid delivery status.")
        except ValueError as error:
            flash(str(error) if str(error) else "Enter a valid order ID.", "danger")
        else:
            phone = request.form.get("phone", "").strip()
            with database() as connection:
                order = connection.execute(
                    "SELECT id FROM orders WHERE id = ?", (order_id,)
                ).fetchone()
                if not order:
                    flash("Order not found.", "danger")
                else:
                    with connection:
                        connection.execute(
                            """INSERT INTO delivery
                               (order_id, delivery_person, phone, status)
                               VALUES (?, ?, ?, ?)
                               ON CONFLICT(order_id) DO UPDATE SET
                               delivery_person = excluded.delivery_person,
                               phone = excluded.phone, status = excluded.status""",
                            (order_id, person, phone, status),
                        )
                        connection.execute(
                            "UPDATE orders SET status = ? WHERE id = ?",
                            (status, order_id),
                        )
                    flash("Delivery details updated.", "success")
    with database() as connection:
        rows = connection.execute(
            """SELECT o.id, o.total, o.status, o.created_at,
                      p.status AS payment_status,
                      d.delivery_person, d.phone, d.status AS delivery_status
               FROM orders o
               LEFT JOIN payments p ON p.order_id = o.id
               LEFT JOIN delivery d ON d.order_id = o.id
               ORDER BY o.id DESC"""
        ).fetchall()
    return render_template(
        "delivery.html", orders=rows, delivery_statuses=DELIVERY_STATUSES
    )


@app.route("/admin/restaurants", methods=["GET", "POST"])
@admin_required
def restaurant_management():
    if request.method == "POST" and request.form.get("action") != "delete":
        action = request.form.get("action", "")
        try:
            name = _clean_required(request.form, "name", "Restaurant name")
            description = request.form.get("description", "").strip()
            address = request.form.get("address", "").strip()
            with database() as connection:
                if action == "create":
                    connection.execute(
                        """INSERT INTO restaurants(name, description, address)
                           VALUES (?, ?, ?)""",
                        (name, description, address),
                    )
                    flash("Restaurant added.", "success")
                elif action == "update":
                    restaurant_id = int(request.form.get("restaurant_id", ""))
                    cursor = connection.execute(
                        """UPDATE restaurants SET name = ?, description = ?, address = ?
                           WHERE id = ?""",
                        (name, description, address, restaurant_id),
                    )
                    if cursor.rowcount:
                        flash("Restaurant updated.", "success")
                    else:
                        flash("Restaurant not found.", "danger")
                else:
                    raise ValueError("Invalid restaurant action.")
        except ValueError as error:
            flash(str(error) or "Enter a valid restaurant ID.", "danger")
    if request.method == "POST" and request.form.get("action") == "delete":
        try:
            restaurant_id = int(request.form.get("restaurant_id", ""))
            with database() as connection:
                connection.execute(
                    "DELETE FROM restaurants WHERE id = ?", (restaurant_id,)
                )
            flash("Restaurant deleted.", "success")
        except (ValueError, sqlite3.IntegrityError):
            flash("Restaurant cannot be deleted while it has menu items.", "danger")
    with database() as connection:
        rows = connection.execute(
            """SELECT r.*, COUNT(m.id) AS menu_count FROM restaurants r
               LEFT JOIN menu_items m ON m.restaurant_id = r.id
               GROUP BY r.id ORDER BY r.name"""
        ).fetchall()
    return render_template("admin_restaurants.html", restaurants=rows)


@app.route("/admin/menu", methods=["GET", "POST"])
@admin_required
def menu_management():
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "delete":
            try:
                item_id = int(request.form.get("item_id", ""))
                with database() as connection:
                    connection.execute(
                        "DELETE FROM menu_items WHERE id = ?", (item_id,)
                    )
                flash("Menu item deleted.", "success")
            except (ValueError, sqlite3.IntegrityError):
                flash("This menu item is used by an existing order and cannot be deleted.", "danger")
        else:
            try:
                name = _clean_required(request.form, "name", "Food name")
                restaurant_id = int(request.form.get("restaurant_id", ""))
                price = float(request.form.get("price", ""))
                if not math.isfinite(price) or price < 0:
                    raise ValueError("Enter a valid non-negative price.")
                description = request.form.get("description", "").strip()
                available = 1 if request.form.get("available") == "1" else 0
                with database() as connection:
                    if action == "create":
                        connection.execute(
                            """INSERT INTO menu_items
                               (restaurant_id, name, description, price, available)
                               VALUES (?, ?, ?, ?, ?)""",
                            (restaurant_id, name, description, price, available),
                        )
                        flash("Menu item added.", "success")
                    elif action == "update":
                        item_id = int(request.form.get("item_id", ""))
                        cursor = connection.execute(
                            """UPDATE menu_items SET restaurant_id = ?, name = ?,
                               description = ?, price = ?, available = ? WHERE id = ?""",
                            (
                                restaurant_id,
                                name,
                                description,
                                price,
                                available,
                                item_id,
                            ),
                        )
                        flash(
                            "Menu item updated." if cursor.rowcount else "Menu item not found.",
                            "success" if cursor.rowcount else "danger",
                        )
                    else:
                        raise ValueError("Invalid menu item action.")
            except ValueError as error:
                flash(str(error) or "Enter a valid menu item.", "danger")
            except sqlite3.IntegrityError:
                flash("Select an existing restaurant.", "danger")
    with database() as connection:
        items = connection.execute(
            """SELECT m.*, r.name AS restaurant_name FROM menu_items m
               JOIN restaurants r ON r.id = m.restaurant_id ORDER BY r.name, m.name"""
        ).fetchall()
        restaurants = connection.execute(
            "SELECT id, name FROM restaurants ORDER BY name"
        ).fetchall()
    return render_template(
        "admin_menu.html", items=items, restaurants=restaurants
    )


init_db()


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
