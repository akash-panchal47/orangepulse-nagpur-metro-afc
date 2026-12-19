# OrangePulse AFC — Nagpur Smart Metro Ticketing & Live AFC System

A full-stack **Python Django + DRF + MySQL + Bootstrap 5** web application simulating **Nagpur Metro (Orange & Aqua Lines)** digital QR ticketing, live animated train PIS screens, Sitabuldi 4-platform interchange routing, and Automatic Fare Collection (AFC) gate operations.

---

## Key Features

- **Registration-Free Commuter Ticketing & Live PIS**:
  - **Guest & Account Booking**: Commuters can book SHA-256 QR tickets directly without creating an account (online guest checkout via mobile/session lookup) or sign in for **Smart Wallet** (10% discount) and trip history.
  - **Searchable Aqua & Orange Line Station Picker**: Line-colored dropdown with instant search, corridor tabs (`Aqua` / `Orange`), and automatic *Direct* vs *Via Sitabuldi* tagging.
  - **Boarding Platform & Live 3-Coach Train Screen**: Every ticket displays the exact **Boarding Platform (`Platform 1`–`Platform 4`)**, **Next Train ETA**, **Sitabuldi Transfer Guide**, and an animated 3-coach metro train progress screen.
  - **Dedicated Live Metro Radar (`/live-screen/`)**: Interactive Nagpur Metro SVG schematic map with live gliding trains, station platform arrival boards, and selectable in-coach LED route strips.
- **Sitabuldi 4-Platform Interchange & Station Counter Desk**:
  - **Sitabuldi Interchange Hub (`/afc/`)**: 4-platform live departure board (`P1 Automotive Sq`, `P2 Khapri`, `P3 Prajapati Nagar`, `P4 Lokmanya Nagar`) and active paid-area transfer tracking.
  - **Walk-In Counter Ticket Desk (`/afc/counter/`)**: Operators and Admins can issue instant Cash/UPI QR tickets for walk-in commuters without registration.
- **1-Click Admin AFC Gate Control & Analytics Command Center**:
  - **1-Click AFC Gate Entry & Exit (`/afc/quick-gate/`)**: Staff can open Entry & Exit gates directly from the ticket view or Admin Tickets dashboard (alongside webcam/PNG/manual QR scanners and the hardware-ready Gate Simulator).
  - **Admin Dashboard (`/admin-panel/`)**: Collapsible laptop-first command rail, `Ctrl+K` quick jump, 8 live KPI cards, 4 Chart.js analytics graphs, Station/Route/Fare CRUD, CSV export, and Audit Logs.

---

## Tech Stack

- **Backend**: Python 3.12+ (tested on 3.13.7), Django 5.1, Django REST Framework 3.15, MySQL 8.0 (`mysqlclient` / `PyMySQL`)
- **QR & Media**: `qrcode`, `Pillow`
- **Frontend**: HTML5, CSS3, Bootstrap 5.3, Bootstrap Icons, Chart.js 4.4, `html5-qrcode` 2.3 (vendored locally under `static/vendor/`)

---

## Screenshots Showcase

| Screen | Preview |
|---|---|
| **1. Home — Instant Fare & Next-Train Finder** | ![Home Hero](docs/screenshots/01_home_hero_fare_finder.png) |
| **2. Interactive Nagpur Metro Schematic Map** | ![Nagpur Map](docs/screenshots/02_home_interactive_nagpur_map.png) |
| **3. Live Metro PIS Screen & Coach Route Strip** | ![Live PIS Screen](docs/screenshots/03_live_metro_pis_screen.png) |
| **4. Guest Booking & Aqua/Orange Line Picker** | ![Book Ticket](docs/screenshots/04_book_ticket_line_picker.png) |
| **5. Clean UPI / Card / Wallet Checkout** | ![Payment Checkout](docs/screenshots/05_payment_checkout.png) |
| **6. Compact QR Pass, Platform No. & 3-Coach Live Screen** | ![QR Ticket Live Screen](docs/screenshots/06_qr_ticket_live_screen.png) |
| **7. Role-Verified Sign In & Quick Portal** | ![Login Portal](docs/screenshots/07_login_portal.png) |
| **8. Laptop Admin Command Center & Chart.js** | ![Admin Command Center](docs/screenshots/08_admin_command_center.png) |
| **9. Admin Tickets & 1-Click AFC Gate Control** | ![Admin Tickets](docs/screenshots/09_admin_tickets_1click_afc.png) |
| **10. Sitabuldi 4-Platform Interchange Hub** | ![Sitabuldi Hub](docs/screenshots/10_sitabuldi_interchange_hub.png) |
| **11. Walk-In Station Counter QR Desk** | ![Station Counter](docs/screenshots/11_station_counter_desk.png) |
| **12. Hardware-Ready AFC Gate Simulator** | ![Gate Simulator](docs/screenshots/12_afc_gate_simulator.png) |

---

## Setup Instructions

### 1. Python Virtual Environment & Dependencies

```powershell
cd E:\E-Ticket\metroflow_afc
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. MySQL Database Creation

Open MySQL CLI or MySQL Workbench and create the database:

```sql
CREATE DATABASE metroflow_afc CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### 3. Environment Configuration

Copy `.env.example` to `.env` and fill in your local MySQL credentials and keys:

```powershell
copy .env.example .env
```

Edit `.env`:

```env
SECRET_KEY=your-strong-random-secret-key
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost

DB_ENGINE=mysql
DB_NAME=metroflow_afc
DB_USER=root
DB_PASSWORD=your_mysql_password
DB_HOST=127.0.0.1
DB_PORT=3306

QR_TOKEN_HMAC_KEY=your-strong-random-hmac-pepper
QR_RATE_LIMIT_PER_MINUTE=30
GATE_COMMAND_EXPIRY_SECONDS=30
```

### 4. Database Migrations & Static Files

```powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py collectstatic --noinput
```

### 5. Seed Nagpur Metro Data

Creates **37 authentic Nagpur Metro stations** across **Orange Line (18 stations)** and **Aqua Line (20 stations)** intersecting at **Sitabuldi Interchange (`SIT`)**, active `FareRule`, promo codes (`NAGPUR10`, `MAHA10`), Entry/Exit AFC gates, demo accounts, and sample journeys:

```powershell
.\.venv\Scripts\python.exe manage.py seed_demo_data --reset-nagpur
```

### 6. Start the Development Server

```powershell
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Visit [http://127.0.0.1:8000/](http://127.0.0.1:8000/).

---

## Demo Accounts

| Role | Username | Password | Assigned Station |
|---|---|---|---|
| **Admin** | `admin_demo` | `MetroAdmin@2026` | All Stations |
| **Passenger** | `passenger_demo` | `MetroPass@2026` | — |
| **AFC Operator (Sitabuldi Interchange)** | `operator_sit` | `MetroOp@2026` | Sitabuldi (`SIT`) |
| **AFC Operator (Subhash Nagar)** | `operator_sub` | `MetroOp@2026` | Subhash Nagar (`SUB`) |
| **AFC Operator (Airport)** | `operator_air` | `MetroOp@2026` | Airport (`AIR`) |

---

## Running Automated Tests

```powershell
$env:DB_ENGINE="sqlite"
.\.venv\Scripts\python.exe manage.py test tests -v 2
```
