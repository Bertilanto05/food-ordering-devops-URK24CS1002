# Monolithic Architecture Explanation

## Architecture overview

This project is a **monolithic web application**. One Flask application contains
all request routing, validation and business logic for the eight application
functions. The application's features use the same Python process and directly
read/write the same SQLite database through Python's `sqlite3` module. The
functions are not independently deployed services.

See [`../diagrams/monolithic-architecture.png`](../diagrams/monolithic-architecture.png)
for the component view.

## Request and data flow

1. **Customer / Browser** requests pages or submits forms.
2. **Frontend** renders HTML templates and uses shared CSS/JavaScript.
3. **Single Flask Application** in `app.py` validates requests, maintains
   customer/admin sessions and routes work to the relevant function.
4. **Eight application functions** share application code and database access.
5. **Shared SQLite Database** at `database/food_ordering.db` stores all users,
   catalogue, order, payment and delivery records.

The browser communicates with Flask over HTTP. Inside the application, the
function logic communicates by normal Python calls and SQL queries; it does not
send network requests to separate services.

## The eight application functions

1. **User Management** — registration, password hashing, customer login/logout
   and profile maintenance in `users`.
2. **Restaurant Management** — public restaurant browsing/search and admin
   create/update/delete operations in `restaurants`.
3. **Menu Management** — menu browsing and admin editing in `menu_items`;
   unavailable dishes are hidden from customers and blocked at checkout.
4. **Shopping Cart** — guest and signed-in cart items, quantities and totals
   are stored in `cart_items` and checked against current menu prices.
5. **Order Management** — checkout persists a row in `orders` and the selected
   dishes in `order_items`, including a delivery-address snapshot; customers
   see their own order history.
6. **Payment Management** — UPI/card demonstration outcomes and cash-on-delivery
   pending status and simulated transaction IDs are persisted in `payments`.
   No real money is charged.
7. **Order Tracking** — joins an order with its line items, payment and delivery
   details to present status to the ordering customer.
8. **Delivery Management** — authenticated administrators assign a delivery
   person and update delivery/order progress in `delivery` and `orders`.

## Internal communication example

During checkout, the cart function reads each selected menu item and computes
the total. The order function writes the order and line items in one SQLite
transaction. The payment function records a demo payment and updates the order
status. An administrator can then assign a delivery person; the tracking
function reads the resulting order, payment and delivery records for the
customer.

## Why this is monolithic

- A single `app.py` Flask application handles the web routes and business
  functions.
- All features run and are deployed together in the same process.
- The application accesses one shared SQLite database file.
- Features call local Python logic and share database tables rather than
  communicating through service APIs.

The structure is intentionally straightforward for a local academic
demonstration. The demo payment options do not charge money. Administrator
credentials and the Flask session secret must be replaced with strong
environment-provided values before any deployment beyond local coursework.
