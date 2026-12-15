# Monolithic Food Ordering Management System

**Assignment ID:** URK24CS1002
**Stack:** Python, Flask, SQLite (`sqlite3`), HTML, CSS and JavaScript
**Architecture:** One Flask application and one shared SQLite database

## Features

1. **User management:** customer registration, secure password hashing, login/logout and profile updates.
2. **Restaurant management:** browse/search restaurants and administrator create/update/delete tools.
3. **Menu management:** browse available dishes; administrators create/update/delete items and set availability.
4. **Shopping cart:** persist guest and customer carts, change quantities, remove items and calculate totals from current menu prices.
5. **Order management:** create persistent orders with delivery-address snapshots and line items; view order history.
6. **Payment management:** simulated UPI and demo-card payments with transaction IDs, plus cash on delivery and stored payment status. No real money is charged.
7. **Order tracking:** see the order, payment and delivery progress.
8. **Delivery management:** administrator-only assignment of delivery personnel and status updates.

All application features run in the same Flask process and use
`database/food_ordering.db`. On startup the application creates the database and
tables if needed. A new database starts empty; restaurant/menu records must be
added through the administrator pages. Existing records are preserved while
older schemas are upgraded. Carts, order address snapshots, simulated payment
transaction IDs and delivery status are stored in SQLite.

## Requirements

- Python 3.10 or newer
- pip
- Windows, macOS or Linux

## Install and run on Windows

Open PowerShell or Command Prompt in the project directory:

```powershell
py -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

In Command Prompt, activate the environment with `venv\Scripts\activate.bat`.
Open <http://127.0.0.1:5000> in a browser. The SQLite database is created at
`database/food_ordering.db` on startup.

### First-time customer workflow

1. Create a customer account and log in.
2. Browse restaurants and add menu items to the basket.
3. Update quantities; set a quantity to `0` to remove that item.
4. Continue to checkout and place the order.
5. Select UPI, Card (Demo), or Cash on Delivery. The online payment options are simulated.
6. View the order in **My Orders** and open its tracking page.

### Administrator workflow

Open **Admin** or <http://127.0.0.1:5000/admin/login>. The local classroom-demo
defaults are username `admin` and password `admin123`. After signing in, use the
admin navigation to manage restaurants, menu items, and delivery assignments.
These defaults are for local coursework only. Set environment variables before
use outside a local assignment:

```powershell
$env:ADMIN_USERNAME = "your-admin-name"
$env:ADMIN_PASSWORD = "use-a-unique-strong-password"
$env:FLASK_SECRET_KEY = "use-a-long-random-secret"
python app.py
```

`FLASK_DEBUG=1` enables Flask debug mode for local development. Debug mode is off
by default. Never publish demo credentials or deploy the development setup
directly to the public internet.

## Database inspection with DB Browser for SQLite

1. Open DB Browser for SQLite.
2. Select **Open Database** and choose `database/food_ordering.db`.
3. Select **Browse Data** and choose `users`, `restaurants`, `menu_items`,
   `cart_items`, `orders`, `order_items`, `payments`, or `delivery`.
4. Select **Execute SQL** for read-only checks, for example:

   ```sql
   SELECT name FROM sqlite_master
   WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name;
   SELECT id, name, email, phone, address FROM users;
   SELECT id, user_id, menu_item_id, quantity FROM cart_items;
   SELECT id, user_id, total, status, customer_address, created_at FROM orders;
   SELECT order_id, method, amount, status, transaction_id FROM payments;
   SELECT order_id, delivery_person, phone, status FROM delivery;
   PRAGMA foreign_key_check;
   ```

5. Click **Write Changes** only if you intentionally edit data in DB Browser.

## Tests

Run the end-to-end Flask/SQLite workflow test and Python syntax check:

```powershell
python -m unittest discover -s tests -v
python -m compileall -q app.py database tests
```

The workflow tests cover registration, profile update, persistent guest/user
carts, restaurant search and administration, menu availability, order
placement with a saved address, all three payment options, order history and
tracking, delivery assignment/status, foreign keys, legacy-schema migration,
and data persistence across a fresh application initialization. Screenshots
are not generated automatically; capture them manually after running the
application.

## Screenshots to capture manually

Save screenshots in `screenshots/`, with personal information obscured:

- `home.png` — home page and featured restaurants
- `register.png` and `login.png` — customer account forms
- `restaurants-menu.png` — restaurant listing and a sample menu
- `cart-checkout.png` — cart quantities and checkout total
- `demo-payment.png` — payment page showing the simulation notice
- `orders-tracking.png` — order history and delivery progress
- `profile.png` — customer profile
- `admin-login.png` and `delivery-management.png` — administrator sign-in and delivery tools
- `restaurant-menu-management.png` — administrator editing restaurants/menu

## Project structure

```text
food-ordering-monolithic-URK24CS1002/
├── README.md
├── app.py
├── requirements.txt
├── .gitignore
├── database/
│   ├── __init__.py
│   ├── db.py
│   ├── init.sql
│   └── food_ordering.db
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── register.html
│   ├── login.html
│   ├── profile.html
│   ├── restaurants.html
│   ├── menu.html
│   ├── cart.html
│   ├── checkout.html
│   ├── payment.html
│   ├── orders.html
│   ├── tracking.html
│   ├── delivery.html
│   ├── admin_login.html
│   ├── admin_restaurants.html
│   └── admin_menu.html
├── static/
│   ├── style.css
│   └── script.js
├── tests/
│   └── test_workflow.py
├── documentation/
│   ├── architecture-explanation.md
│   └── DATABASE_SETUP.md
├── diagrams/
│   └── monolithic-architecture.png
└── screenshots/
    └── README.txt
```

## GitHub preparation

Create an empty GitHub repository named `food-ordering-monolithic-URK24CS1002`,
then run these commands from the project directory (replace the URL with your
own repository URL):

```powershell
git init
git add .
git status
git commit -m "Complete monolithic food ordering system"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/food-ordering-monolithic-URK24CS1002.git
git push -u origin main
```

The `.gitignore` excludes virtual environments, Python caches, local secrets and
development environment files. Review `git status` before committing.
