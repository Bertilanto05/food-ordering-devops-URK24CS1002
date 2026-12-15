import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import app as project


class FoodOrderingWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.previous_database = project.app.config["DATABASE"]
        self.temp_directory = tempfile.TemporaryDirectory(prefix="food-ordering-")
        project.app.config["DATABASE"] = (
            Path(self.temp_directory.name) / "food_ordering.db"
        )
        project.app.testing = True
        project.init_db()
        self.assertTrue(Path(project.app.config["DATABASE"]).is_file())
        schema_connection = project.get_db()
        try:
            table_names = {
                row["name"]
                for row in schema_connection.execute(
                    """SELECT name FROM sqlite_master
                       WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"""
                )
            }
            self.assertEqual(
                table_names,
                {
                    "users",
                    "restaurants",
                    "menu_items",
                    "cart_items",
                    "orders",
                    "order_items",
                    "payments",
                    "delivery",
                },
            )
            self.assertEqual(
                schema_connection.execute("PRAGMA foreign_keys").fetchone()[0],
                1,
            )
        finally:
            schema_connection.close()
        with project.database() as connection:
            cursor = connection.execute(
                """INSERT INTO restaurants(name, description, address)
                   VALUES (?, ?, ?)""",
                ("Workflow Kitchen", "Test restaurant", "Test City"),
            )
            self.restaurant_id = cursor.lastrowid
            cursor = connection.execute(
                """INSERT INTO menu_items
                   (restaurant_id, name, description, price, available)
                   VALUES (?, ?, ?, ?, 1)""",
                (self.restaurant_id, "Workflow Dish", "Test menu item", 12.5),
            )
            self.item_one = cursor.lastrowid
            cursor = connection.execute(
                """INSERT INTO menu_items
                   (restaurant_id, name, description, price, available)
                   VALUES (?, ?, ?, ?, 1)""",
                (self.restaurant_id, "Second Dish", "Another test item", 8.0),
            )
            self.item_two = cursor.lastrowid
        self.customer = project.app.test_client()
        self.admin = project.app.test_client()

    def tearDown(self):
        project.app.config["DATABASE"] = self.previous_database
        self.temp_directory.cleanup()

    def csrf(self, client, path):
        response = client.get(path)
        self.assertEqual(response.status_code, 200, path)
        match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        self.assertIsNotNone(match, "Missing CSRF input on " + path)
        return match.group(1).decode()

    def place_order(self, item_id, method):
        menu_path = "/menu/{}".format(self.restaurant_id)
        token = self.csrf(self.customer, menu_path)
        response = self.customer.post(
            "/cart/add/{}".format(item_id), data={"csrf_token": token}
        )
        self.assertEqual(response.status_code, 302)

        token = self.csrf(self.customer, "/checkout")
        response = self.customer.post(
            "/checkout",
            data={
                "csrf_token": token,
                "customer_address": "42 Sample Road",
            },
        )
        self.assertEqual(response.status_code, 302)
        payment_path = response.location
        order_id = int(payment_path.rsplit("/", 1)[1])

        token = self.csrf(self.customer, payment_path)
        response = self.customer.post(
            payment_path, data={"csrf_token": token, "method": method}
        )
        self.assertEqual(response.status_code, 302)
        return order_id

    def test_customer_admin_payment_and_delivery_workflow(self):
        self.assertEqual(self.customer.get("/").status_code, 200)
        self.assertEqual(self.customer.post("/register", data={}).status_code, 400)
        token = self.csrf(
            self.customer, "/menu/{}".format(self.restaurant_id)
        )
        self.assertEqual(
            self.customer.post(
                "/cart/add/{}".format(self.item_one),
                data={"csrf_token": token},
            ).status_code,
            302,
        )
        with self.customer.session_transaction() as session_data:
            session_data["cart"] = {str(self.item_two): 2}
        token = self.csrf(self.customer, "/register")
        response = self.customer.post(
            "/register",
            data={
                "csrf_token": token,
                "name": "Test Customer",
                "email": "test.customer@example.com",
                "password": "correct-horse-42",
                "phone": "5550100",
                "address": "42 Sample Road",
            },
        )
        self.assertEqual(response.status_code, 302)
        with project.database() as connection:
            cart_rows = connection.execute(
                "SELECT COUNT(*) FROM cart_items WHERE session_id IS NOT NULL"
            ).fetchone()[0]
            self.assertEqual(cart_rows, 1)

        token = self.csrf(self.customer, "/login")
        response = self.customer.post(
            "/login",
            data={
                "csrf_token": token,
                "email": "test.customer@example.com",
                "password": "correct-horse-42",
            },
        )
        self.assertEqual(response.status_code, 302)
        with project.database() as connection:
            cart_row = connection.execute(
                """SELECT user_id, quantity FROM cart_items
                   WHERE menu_item_id = ?""",
                (self.item_one,),
            ).fetchone()
            self.assertEqual(cart_row["user_id"], 1)
            self.assertEqual(cart_row["quantity"], 1)
            self.assertEqual(
                connection.execute(
                    """SELECT quantity FROM cart_items
                       WHERE user_id = ? AND menu_item_id = ?""",
                    (1, self.item_two),
                ).fetchone()["quantity"],
                2,
            )
        token = self.csrf(self.customer, "/profile")
        self.assertEqual(
            self.customer.post(
                "/profile",
                data={
                    "csrf_token": token,
                    "name": "Updated Customer",
                    "phone": "5550199",
                    "address": "Updated Street",
                },
            ).status_code,
            200,
        )
        self.assertEqual(self.customer.get("/restaurants").status_code, 200)
        self.assertEqual(self.customer.get("/admin/menu").status_code, 302)

        connection = sqlite3.connect(project.app.config["DATABASE"])
        items = connection.execute(
            """SELECT id FROM menu_items WHERE restaurant_id = ?
               ORDER BY id LIMIT 2""",
            (self.restaurant_id,),
        ).fetchall()
        password_hash = connection.execute(
            "SELECT password FROM users WHERE email = ?",
            ("test.customer@example.com",),
        ).fetchone()[0]
        connection.close()
        self.assertEqual(len(items), 2)
        self.assertTrue(password_hash.startswith("scrypt:"))

        item_one, item_two = items[0][0], items[1][0]
        menu_path = "/menu/{}".format(self.restaurant_id)
        self.assertEqual(self.customer.get(menu_path).status_code, 200)
        self.assertIn(
            b"Workflow Kitchen",
            self.customer.get("/restaurants?q=Workflow%20Kitchen").data,
        )
        for item_id in (item_one, item_two):
            token = self.csrf(self.customer, menu_path)
            self.customer.post(
                "/cart/add/{}".format(item_id), data={"csrf_token": token}
            )
        token = self.csrf(self.customer, "/cart")
        self.customer.post(
            "/cart/update",
            data={
                "csrf_token": token,
                str(item_one): "2",
                str(item_two): "1",
            },
        )
        token = self.csrf(self.customer, "/cart")
        self.customer.post(
            "/cart/update",
            data={
                "csrf_token": token,
                str(item_one): "2",
                str(item_two): "0",
            },
        )
        first_order = self.place_order(item_one, "UPI")
        self.assertEqual(self.customer.get("/orders").status_code, 200)
        with project.database() as connection:
            order_row = connection.execute(
                "SELECT total FROM orders WHERE id = ?", (first_order,)
            ).fetchone()
            self.assertEqual(order_row["total"], 37.5)
        self.assertEqual(
            self.customer.get("/track/{}".format(first_order)).status_code, 200
        )

        self.assertEqual(self.admin.get("/admin/delivery").status_code, 302)
        token = self.csrf(self.admin, "/admin/login")
        response = self.admin.post(
            "/admin/login",
            data={
                "csrf_token": token,
                "username": project.ADMIN_USERNAME,
                "password": project.ADMIN_PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 302)

        token = self.csrf(self.admin, "/admin/restaurants")
        self.admin.post(
            "/admin/restaurants",
            data={
                "csrf_token": token,
                "action": "create",
                "name": "Test Kitchen",
                "description": "Test restaurant",
                "address": "Test City",
            },
        )
        connection = sqlite3.connect(project.app.config["DATABASE"])
        restaurant_id = connection.execute(
            "SELECT id FROM restaurants WHERE name = ?", ("Test Kitchen",)
        ).fetchone()[0]
        connection.close()
        token = self.csrf(self.admin, "/admin/restaurants")
        self.admin.post(
            "/admin/restaurants",
            data={
                "csrf_token": token,
                "action": "update",
                "restaurant_id": str(restaurant_id),
                "name": "Updated Kitchen",
                "description": "Updated restaurant",
                "address": "New Test City",
            },
        )
        token = self.csrf(self.admin, "/admin/menu")
        self.admin.post(
            "/admin/menu",
            data={
                "csrf_token": token,
                "action": "create",
                "restaurant_id": str(restaurant_id),
                "name": "Test Dish",
                "description": "Test menu item",
                "price": "12.50",
                "available": "0",
            },
        )
        connection = sqlite3.connect(project.app.config["DATABASE"])
        menu_item_id = connection.execute(
            "SELECT id FROM menu_items WHERE name = ?", ("Test Dish",)
        ).fetchone()[0]
        connection.close()
        token = self.csrf(self.admin, "/admin/menu")
        self.admin.post(
            "/admin/menu",
            data={
                "csrf_token": token,
                "action": "update",
                "item_id": str(menu_item_id),
                "restaurant_id": str(restaurant_id),
                "name": "Test Dish Updated",
                "description": "Updated menu item",
                "price": "15.00",
                "available": "0",
            },
        )
        token = self.csrf(
            self.customer, "/menu/{}".format(restaurant_id)
        )
        self.assertEqual(
            self.customer.post(
                "/cart/add/{}".format(menu_item_id),
                data={"csrf_token": token},
            ).status_code,
            302,
        )
        connection = sqlite3.connect(project.app.config["DATABASE"])
        unavailable_cart_rows = connection.execute(
            "SELECT COUNT(*) FROM cart_items WHERE menu_item_id = ?",
            (menu_item_id,),
        ).fetchone()[0]
        connection.close()
        self.assertEqual(unavailable_cart_rows, 0)
        connection = sqlite3.connect(project.app.config["DATABASE"])
        updated_menu_item = connection.execute(
            "SELECT name, price, available FROM menu_items WHERE id = ?",
            (menu_item_id,),
        ).fetchone()
        connection.close()
        self.assertEqual(updated_menu_item, ("Test Dish Updated", 15.0, 0))
        menu_response = self.customer.get("/menu/{}".format(restaurant_id))
        self.assertNotIn(b"Test Dish Updated", menu_response.data)
        token = self.csrf(self.admin, "/admin/menu")
        self.admin.post(
            "/admin/menu",
            data={
                "csrf_token": token,
                "action": "delete",
                "item_id": str(menu_item_id),
            },
        )
        token = self.csrf(self.admin, "/admin/restaurants")
        self.admin.post(
            "/admin/restaurants",
            data={
                "csrf_token": token,
                "action": "delete",
                "restaurant_id": str(restaurant_id),
            },
        )
        token = self.csrf(self.admin, "/admin/delivery")
        self.assertEqual(
            self.admin.post(
                "/admin/delivery",
                data={
                    "csrf_token": token,
                    "order_id": str(first_order),
                    "delivery_person": "Demo Rider",
                    "phone": "5550123",
                    "status": "Out for Delivery",
                },
            ).status_code,
            200,
        )
        tracking = self.customer.get("/track/{}".format(first_order))
        self.assertIn(b"Out for Delivery", tracking.data)
        self.assertIn(b"Demo Rider", tracking.data)

        card_order = self.place_order(item_two, "Card (Demo)")
        cod_order = self.place_order(item_one, "Cash on Delivery")
        self.assertEqual(self.customer.get("/orders").status_code, 200)

        database_path = str(project.app.config["DATABASE"])
        startup_check = (
            "import app, sqlite3, sys; "
            "from pathlib import Path; "
            "app.app.config['DATABASE'] = Path(sys.argv[1]); "
            "app.init_db(); "
            "c = sqlite3.connect(sys.argv[1]); "
            "print(c.execute('SELECT COUNT(*) FROM orders').fetchone()[0]); "
            "c.close()"
        )
        order_count_after_restart = subprocess.check_output(
            [sys.executable, "-c", startup_check, database_path],
            cwd=project.app.root_path,
            text=True,
        ).strip()
        self.assertEqual(order_count_after_restart, "3")

        connection = sqlite3.connect(database_path)
        payment_rows = connection.execute(
            """SELECT method, status, transaction_id FROM payments
               ORDER BY order_id"""
        ).fetchall()
        self.assertEqual(
            [(row[0], row[1]) for row in payment_rows],
            [
                ("UPI", "Successful (Demo)"),
                ("Card (Demo)", "Successful (Demo)"),
                ("Cash on Delivery", "Pending"),
            ],
        )
        self.assertTrue(payment_rows[0][2].startswith("DEMO-"))
        self.assertTrue(payment_rows[1][2].startswith("DEMO-"))
        self.assertIsNone(payment_rows[2][2])
        self.assertEqual(
            connection.execute("PRAGMA foreign_key_check").fetchall(), []
        )
        self.assertEqual(
            connection.execute(
                "SELECT name, phone, address FROM users WHERE email = ?",
                ("test.customer@example.com",),
            ).fetchone(),
            ("Updated Customer", "5550199", "Updated Street"),
        )
        self.assertEqual(
            connection.execute(
                "SELECT status FROM orders WHERE id = ?", (first_order,)
            ).fetchone()[0],
            "Out for Delivery",
        )
        self.assertEqual(
            connection.execute(
                "SELECT customer_address FROM orders WHERE id = ?",
                (first_order,),
            ).fetchone()[0],
            "42 Sample Road",
        )
        self.assertIsNotNone(
            connection.execute(
                "SELECT 1 FROM delivery WHERE order_id = ?", (first_order,)
            ).fetchone()
        )
        self.assertEqual(
            {
                row[0]
                for row in connection.execute(
                    """SELECT name FROM sqlite_master
                       WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"""
                )
            },
            {
                "users",
                "restaurants",
                "menu_items",
                "cart_items",
                "orders",
                "order_items",
                "payments",
                "delivery",
            },
        )
        self.assertNotEqual(first_order, card_order)
        self.assertNotEqual(card_order, cod_order)
        connection.close()

    def test_legacy_schema_upgrade_preserves_records(self):
        test_database = project.app.config["DATABASE"]
        with tempfile.TemporaryDirectory(prefix="food-ordering-legacy-") as folder:
            legacy_path = Path(folder) / "legacy.db"
            connection = sqlite3.connect(legacy_path)
            connection.executescript(
                """
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
                    password TEXT NOT NULL, phone TEXT, address TEXT
                );
                CREATE TABLE restaurants (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL,
                    description TEXT, address TEXT
                );
                CREATE TABLE menu_items (
                    id INTEGER PRIMARY KEY, restaurant_id INTEGER NOT NULL,
                    name TEXT NOT NULL, description TEXT, price REAL NOT NULL
                );
                CREATE TABLE orders (
                    id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL,
                    total REAL NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE TABLE order_items (
                    id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL,
                    menu_item_id INTEGER NOT NULL, item_name TEXT NOT NULL,
                    quantity INTEGER NOT NULL, price REAL NOT NULL
                );
                CREATE TABLE payments (
                    id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL UNIQUE,
                    method TEXT NOT NULL, amount REAL NOT NULL, status TEXT NOT NULL
                );
                CREATE TABLE deliveries (
                    id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL UNIQUE,
                    delivery_person TEXT NOT NULL, phone TEXT, status TEXT NOT NULL
                );
                INSERT INTO users VALUES (1, 'Legacy User', 'legacy@example.com',
                    'hashed-password', '5550100', 'Old Address');
                INSERT INTO restaurants VALUES (1, 'Legacy Kitchen', 'Kept data', 'Town');
                INSERT INTO menu_items VALUES (1, 1, 'Legacy Dish', 'Kept dish', 10.0);
                INSERT INTO orders VALUES (1, 1, 10.0, 'Delivered', '2025-01-01 10:00');
                INSERT INTO order_items VALUES (1, 1, 1, 'Legacy Dish', 1, 10.0);
                INSERT INTO payments VALUES (1, 1, 'UPI', 10.0, 'Successful (Demo)');
                INSERT INTO deliveries VALUES (1, 1, 'Legacy Rider', '5550199', 'Delivered');
                """
            )
            connection.close()

            try:
                project.app.config["DATABASE"] = legacy_path
                project.init_db()
                migrated = project.get_db()
                try:
                    self.assertEqual(
                        migrated.execute(
                            "SELECT name FROM restaurants WHERE id = 1"
                        ).fetchone()["name"],
                        "Legacy Kitchen",
                    )
                    self.assertEqual(
                        migrated.execute(
                            "SELECT customer_address FROM orders WHERE id = 1"
                        ).fetchone()["customer_address"],
                        "",
                    )
                    self.assertEqual(
                        migrated.execute(
                            "SELECT available FROM menu_items WHERE id = 1"
                        ).fetchone()["available"],
                        1,
                    )
                    self.assertEqual(
                        migrated.execute(
                            "SELECT delivery_person FROM delivery WHERE order_id = 1"
                        ).fetchone()["delivery_person"],
                        "Legacy Rider",
                    )
                    self.assertEqual(
                        migrated.execute("PRAGMA foreign_key_check").fetchall(),
                        [],
                    )
                finally:
                    migrated.close()
            finally:
                project.app.config["DATABASE"] = test_database


if __name__ == "__main__":
    unittest.main()
