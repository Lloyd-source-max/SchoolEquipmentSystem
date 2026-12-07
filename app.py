import math
import os
import sqlite3
import uuid
from functools import wraps
from pathlib import Path
from datetime import date

from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, session, g, jsonify
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename


# ==========================================
# FLASK CONFIGURATION
# ==========================================

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get(
    "FLASK_SECRET_KEY",
    "change-this-development-key-before-deployment"
)

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "school_equipment.db"
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_CONDITIONS = {"Good", "Fair", "Needs Repair"}


# ==========================================
# DATABASE
# ==========================================

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DATABASE)
    try:
        db.execute("PRAGMA foreign_keys = ON")

        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                first_name TEXT NOT NULL,
                last_name TEXT NOT NULL,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                user_type TEXT NOT NULL DEFAULT 'User'
                    CHECK (user_type IN ('Admin', 'User')),
                status TEXT NOT NULL DEFAULT 'Pending'
                    CHECK (status IN ('Pending', 'Approved', 'Rejected')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS equipment (
                equipment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT,
                image_filename TEXT,
                quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity >= 0),
                condition TEXT NOT NULL DEFAULT 'Good',
                status TEXT NOT NULL DEFAULT 'Active',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS borrowing_requests (
                request_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                equipment_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                purpose TEXT NOT NULL,
                requested_due_date TEXT NOT NULL,
                approved_due_date TEXT,
                status TEXT NOT NULL DEFAULT 'Pending'
                    CHECK (status IN ('Pending', 'Approved', 'Rejected', 'Cancelled')),
                admin_note TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id),
                FOREIGN KEY (equipment_id) REFERENCES equipment(equipment_id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS borrowings (
                borrowing_id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id INTEGER NOT NULL UNIQUE,
                user_id TEXT NOT NULL,
                equipment_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                borrowed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                due_date TEXT NOT NULL,
                returned_at TEXT,
                return_condition TEXT,
                status TEXT NOT NULL DEFAULT 'Borrowed'
                    CHECK (status IN ('Borrowed', 'Returned', 'Overdue')),
                FOREIGN KEY (request_id) REFERENCES borrowing_requests(request_id),
                FOREIGN KEY (user_id) REFERENCES users(user_id),
                FOREIGN KEY (equipment_id) REFERENCES equipment(equipment_id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS notifications (
                notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                message TEXT NOT NULL,
                notification_type TEXT NOT NULL DEFAULT 'General',
                is_read INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS penalties (
                penalty_id INTEGER PRIMARY KEY AUTOINCREMENT,
                borrowing_id INTEGER NOT NULL,
                amount REAL NOT NULL CHECK (amount >= 0),
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Unpaid'
                    CHECK (status IN ('Unpaid', 'Paid', 'Waived')),
                imposed_by TEXT NOT NULL,
                imposed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (borrowing_id) REFERENCES borrowings(borrowing_id),
                FOREIGN KEY (imposed_by) REFERENCES users(user_id)
            )
        """)
        db.commit()
    finally:
        db.close()


def generate_user_id(db):
    rows = db.execute(
        "SELECT user_id FROM users WHERE user_id LIKE 'USR-%'"
    ).fetchall()
    highest = 0
    for row in rows:
        try:
            highest = max(highest, int(row["user_id"].split("-")[1]))
        except (ValueError, IndexError):
            pass
    return f"USR-{highest + 1:03d}"


# ==========================================
# ACCESS CONTROL
# ==========================================

def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            flash("Please sign in first.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped_view


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped_view(*args, **kwargs):
        if session.get("user_type") != "Admin":
            flash("Administrator access is required.", "error")
            return redirect(url_for("index"))
        return view(*args, **kwargs)
    return wrapped_view


def user_required(view):
    @wraps(view)
    @login_required
    def wrapped_view(*args, **kwargs):
        if session.get("user_type") != "User":
            flash("This page is for regular users.", "error")
            return redirect(url_for("index"))
        return view(*args, **kwargs)
    return wrapped_view


# ==========================================
# HELPERS
# ==========================================

def add_notification(db, user_id, message, kind="General"):
    db.execute("""
        INSERT INTO notifications (user_id, message, notification_type)
        VALUES (?, ?, ?)
    """, (user_id, message, kind))


def notify_admins(db, message, kind="General"):
    """Send the same notification to every approved administrator."""
    admins = db.execute("""
        SELECT user_id FROM users
        WHERE user_type = 'Admin' AND status = 'Approved'
    """).fetchall()

    for admin in admins:
        add_notification(db, admin["user_id"], message, kind)


def get_notification_data(db, user_id):
    """Unread count plus the 10 newest notifications for a user's bell."""
    unread = db.execute("""
        SELECT COUNT(*) FROM notifications
        WHERE user_id = ? AND is_read = 0
    """, (user_id,)).fetchone()[0]

    rows = db.execute("""
        SELECT notification_id, message, notification_type,
               is_read, created_at
        FROM notifications
        WHERE user_id = ?
        ORDER BY notification_id DESC
        LIMIT 10
    """, (user_id,)).fetchall()

    return {"unread": unread, "items": [dict(row) for row in rows]}


# ==========================================
# TEMPLATE CONTEXT (makes pending_count
# available to the admin sidebar on EVERY page)
# ==========================================

@app.context_processor
def inject_sidebar_data():
    user_id = session.get("user_id")
    if not user_id:
        return {}

    db = get_db()

    # Administrators: pending accounts + notification bell data
    if session.get("user_type") == "Admin":
        pending_count = db.execute(
            "SELECT COUNT(*) FROM users WHERE status = 'Pending'"
        ).fetchone()[0]

        return {
            "pending_count": pending_count,
            "admin_notifications": get_notification_data(db, user_id)
        }

    # Regular users: notification bell data
    return {"user_notifications": get_notification_data(db, user_id)}


# ==========================================
# HOME AND AUTHENTICATION
# ==========================================

@app.route("/")
def index():
    if "user_id" not in session:
        return redirect(url_for("login"))
    if session.get("user_type") == "Admin":
        return redirect(url_for("admin_dashboard"))
    return redirect(url_for("user_dashboard"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not username or not password:
            flash("Please enter your username and password.", "error")
            return render_template("login.html")

        db = get_db()
        user = db.execute("""
            SELECT user_id, first_name, last_name, username,
                   password_hash, user_type, status
            FROM users WHERE username = ?
        """, (username,)).fetchone()

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Invalid username or password.", "error")
            return render_template("login.html")

        if user["status"] != "Approved":
            if user["status"] == "Pending":
                flash("Your account is waiting for administrator approval.", "warning")
            else:
                flash("Your account has not been approved. Contact the administrator.", "error")
            return render_template("login.html")

        session.clear()
        session["user_id"] = user["user_id"]
        session["username"] = user["username"]
        session["first_name"] = user["first_name"]
        session["user_type"] = user["user_type"]

        # Let the administrators know that a user signed in
        if user["user_type"] != "Admin":
            try:
                notify_admins(
                    db,
                    f"{user['first_name']} {user['last_name']} "
                    f"({user['username']}) logged in.",
                    "Login"
                )
                db.commit()
            except sqlite3.Error:
                db.rollback()
                app.logger.exception("Could not create login notification")

        if user["user_type"] == "Admin":
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("user_dashboard"))

    return render_template("login.html")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        first_name = request.form.get("first_name", "").strip()
        last_name = request.form.get("last_name", "").strip()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not all([first_name, last_name, username, password, confirm_password]):
            flash("Please complete all required fields.", "error")
            return render_template("signup.html")
        if len(username) < 3:
            flash("Username must contain at least 3 characters.", "error")
            return render_template("signup.html")
        if len(password) < 8:
            flash("Password must contain at least 8 characters.", "error")
            return render_template("signup.html")
        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return render_template("signup.html")

        db = get_db()
        if db.execute(
            "SELECT user_id FROM users WHERE username = ?", (username,)
        ).fetchone():
            flash("That username is already taken.", "error")
            return render_template("signup.html")

        user_id = generate_user_id(db)
        password_hash = generate_password_hash(password)
        try:
            # Public sign-up can only create regular users.
            db.execute("""
                INSERT INTO users (
                    user_id, first_name, last_name, username,
                    password_hash, user_type, status
                ) VALUES (?, ?, ?, ?, ?, 'User', 'Pending')
            """, (user_id, first_name, last_name, username, password_hash))
            db.commit()
        except sqlite3.IntegrityError:
            db.rollback()
            flash("Could not create your account. Try another username.", "error")
            return render_template("signup.html")

        flash(
            f"Registration successful! Your User ID is {user_id}. "
            "Wait for administrator approval before signing in.",
            "success"
        )
        return redirect(url_for("login"))

    return render_template("signup.html")


# ==========================================
# ADMIN DASHBOARD AND ACCOUNT APPROVAL
# ==========================================

@app.route("/admin-dashboard")
@admin_required
def admin_dashboard():
    db = get_db()
    total_users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    pending_count = db.execute(
        "SELECT COUNT(*) FROM users WHERE status = 'Pending'"
    ).fetchone()[0]
    approved_count = db.execute(
        "SELECT COUNT(*) FROM users WHERE status = 'Approved'"
    ).fetchone()[0]
    rejected_count = db.execute(
        "SELECT COUNT(*) FROM users WHERE status = 'Rejected'"
    ).fetchone()[0]

    pending_users = db.execute("""
        SELECT user_id, first_name, last_name, username,
               user_type, status, created_at
        FROM users WHERE status = 'Pending'
        ORDER BY created_at DESC
    """).fetchall()

    recent_users = db.execute("""
        SELECT user_id, first_name, last_name, username,
               user_type, status, created_at
        FROM users ORDER BY created_at DESC LIMIT 10
    """).fetchall()

    equipment_count = db.execute(
        "SELECT COUNT(*) FROM equipment"
    ).fetchone()[0]
    total_stock = db.execute(
        "SELECT COALESCE(SUM(quantity), 0) FROM equipment WHERE status = 'Active'"
    ).fetchone()[0]
    pending_requests_count = db.execute(
        "SELECT COUNT(*) FROM borrowing_requests WHERE status = 'Pending'"
    ).fetchone()[0]

    # ---- Borrowing activity: last six months (including this one) ----
    today = date.today()
    month_keys = []
    month_labels = []
    year, month = today.year, today.month

    for _ in range(6):
        month_keys.append(f"{year}-{month:02d}")
        month_labels.append(date(year, month, 1).strftime("%b %Y"))
        month -= 1
        if month == 0:
            month = 12
            year -= 1

    month_keys.reverse()
    month_labels.reverse()
    start_date = month_keys[0] + "-01"

    borrowed_rows = db.execute("""
        SELECT strftime('%Y-%m', borrowed_at) AS month, COUNT(*) AS total
        FROM borrowings
        WHERE date(borrowed_at) >= ?
        GROUP BY month
    """, (start_date,)).fetchall()

    returned_rows = db.execute("""
        SELECT strftime('%Y-%m', returned_at) AS month, COUNT(*) AS total
        FROM borrowings
        WHERE returned_at IS NOT NULL AND date(returned_at) >= ?
        GROUP BY month
    """, (start_date,)).fetchall()

    borrowed_by_month = {row["month"]: row["total"] for row in borrowed_rows}
    returned_by_month = {row["month"]: row["total"] for row in returned_rows}

    # ---- Equipment status, counted in units (not equipment types) ----
    available_units = db.execute("""
        SELECT COALESCE(SUM(quantity), 0) FROM equipment
        WHERE status = 'Active' AND condition != 'Needs Repair'
    """).fetchone()[0]

    borrowed_units = db.execute("""
        SELECT COALESCE(SUM(quantity), 0) FROM borrowings
        WHERE status IN ('Borrowed', 'Overdue')
    """).fetchone()[0]

    unavailable_units = db.execute("""
        SELECT COALESCE(SUM(quantity), 0) FROM equipment
        WHERE status != 'Active' OR condition = 'Needs Repair'
    """).fetchone()[0]

    chart_data = {
        "months": month_labels,
        "borrowed": [borrowed_by_month.get(key, 0) for key in month_keys],
        "returned": [returned_by_month.get(key, 0) for key in month_keys],
        "equipment": {
            "available": available_units,
            "borrowed": borrowed_units,
            "unavailable": unavailable_units
        }
    }

    return render_template(
        "admin_dashboard.html",
        first_name=session.get("first_name", "Administrator"),
        total_users=total_users,
        pending_count=pending_count,
        approved_count=approved_count,
        rejected_count=rejected_count,
        pending_users=pending_users,
        recent_users=recent_users,
        chart_data=chart_data,
        equipment_count=equipment_count,
        total_stock=total_stock,
        pending_requests_count=pending_requests_count
    )


@app.route("/admin/review-account/<user_id>", methods=["POST"])
@admin_required
def review_account(user_id):
    decision = request.form.get("decision", "").strip()
    if decision not in ("Approved", "Rejected"):
        flash("Invalid account decision.", "error")
        return redirect(url_for("admin_dashboard"))

    db = get_db()
    account = db.execute(
        "SELECT user_id, username, status FROM users WHERE user_id = ?",
        (user_id,)
    ).fetchone()

    if account is None:
        flash("Account not found.", "error")
        return redirect(url_for("admin_dashboard"))
    if account["user_id"] == session.get("user_id"):
        flash("You cannot change your own account status here.", "error")
        return redirect(url_for("admin_dashboard"))
    if account["status"] != "Pending":
        flash("This account has already been reviewed.", "warning")
        return redirect(url_for("admin_dashboard"))

    db.execute("""
        UPDATE users SET status = ?
        WHERE user_id = ? AND status = 'Pending'
    """, (decision, user_id))
    db.commit()
    flash(
        f"Account {account['username']} has been {decision.lower()}.",
        "success" if decision == "Approved" else "warning"
    )
    return redirect(url_for("admin_dashboard"))


# ==========================================
# ADMIN NOTIFICATION BELL
# ==========================================

@app.route("/admin/notifications/feed")
@admin_required
def admin_notifications_feed():
    db = get_db()
    return jsonify(get_notification_data(db, session["user_id"]))


@app.route("/admin/notifications/read", methods=["POST"])
@admin_required
def admin_notifications_read():
    db = get_db()
    notification_id = request.form.get("notification_id", "").strip()

    if notification_id.isdigit():
        # Mark just one notification as read
        db.execute("""
            UPDATE notifications SET is_read = 1
            WHERE user_id = ? AND notification_id = ?
        """, (session["user_id"], int(notification_id)))
    else:
        # Mark everything as read
        db.execute("""
            UPDATE notifications SET is_read = 1
            WHERE user_id = ? AND is_read = 0
        """, (session["user_id"],))

    db.commit()
    return jsonify(get_notification_data(db, session["user_id"]))


# ==========================================
# ADMIN ACCOUNT MANAGEMENT
# ==========================================

@app.route("/admin-pending")
@admin_required
def admin_pending():
    db = get_db()

    accounts = db.execute("""
        SELECT user_id, first_name, last_name, username,
               user_type, status, created_at
        FROM users
        WHERE status = 'Pending'
        ORDER BY created_at DESC
    """).fetchall()

    return render_template(
        "admin_accounts.html",
        first_name=session.get("first_name", "Administrator"),
        accounts=accounts,
        page_title="Pending Approvals",
        page_description="Review new registrations before granting access.",
        account_status="Pending"
    )


@app.route("/admin-approved")
@admin_required
def admin_approved_accounts():
    db = get_db()

    accounts = db.execute("""
        SELECT user_id, first_name, last_name, username,
               user_type, status, created_at
        FROM users
        WHERE status = 'Approved'
        ORDER BY created_at DESC
    """).fetchall()

    return render_template(
        "admin_accounts.html",
        first_name=session.get("first_name", "Administrator"),
        accounts=accounts,
        page_title="Approved Accounts",
        page_description="View all accounts authorized to access the system.",
        account_status="Approved"
    )


@app.route("/admin-rejected")
@admin_required
def admin_rejected_accounts():
    db = get_db()

    accounts = db.execute("""
        SELECT user_id, first_name, last_name, username,
               user_type, status, created_at
        FROM users
        WHERE status = 'Rejected'
        ORDER BY created_at DESC
    """).fetchall()

    return render_template(
        "admin_accounts.html",
        first_name=session.get("first_name", "Administrator"),
        accounts=accounts,
        page_title="Rejected Accounts",
        page_description="View all registrations that were not approved.",
        account_status="Rejected"
    )


# ==========================================
# ADMIN EQUIPMENT MANAGEMENT
# ==========================================

@app.route("/admin/equipment", methods=["GET", "POST"])
@admin_required
def admin_equipment():
    db = get_db()

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        quantity_text = request.form.get("quantity", "").strip()
        condition = request.form.get("condition", "Good").strip()

        if not name or not quantity_text:
            flash("Equipment name and quantity are required.", "error")
            return redirect(url_for("admin_equipment"))

        try:
            quantity = int(quantity_text)
            if quantity < 0 or quantity > 10000:
                raise ValueError
        except ValueError:
            flash("Quantity must be a whole number from 0 to 10000.", "error")
            return redirect(url_for("admin_equipment"))

        if condition not in ALLOWED_CONDITIONS:
            flash("Please select a valid equipment condition.", "error")
            return redirect(url_for("admin_equipment"))

        image = request.files.get("image")
        image_filename = None
        if image and image.filename:
            safe_name = secure_filename(image.filename)
            extension = Path(safe_name).suffix.lower()
            if not safe_name or extension not in ALLOWED_IMAGE_EXTENSIONS:
                flash("Upload a JPG, JPEG, PNG, or WEBP image.", "error")
                return redirect(url_for("admin_equipment"))

            image_folder = Path(app.static_folder) / "images" / "equipment"
            image_folder.mkdir(parents=True, exist_ok=True)
            image_filename = f"{uuid.uuid4().hex}_{safe_name}"
            image.save(image_folder / image_filename)

        try:
            db.execute("""
                INSERT INTO equipment (
                    name, description, image_filename, quantity, condition, status
                ) VALUES (?, ?, ?, ?, ?, 'Active')
            """, (name, description, image_filename, quantity, condition))
            db.commit()
            flash(f"{name} was added successfully.", "success")
        except sqlite3.Error:
            db.rollback()
            app.logger.exception("Could not add equipment")
            flash("Could not save the equipment. Please try again.", "error")
        return redirect(url_for("admin_equipment"))

    equipment = db.execute("""
        SELECT equipment_id, name, description, image_filename,
               quantity, condition, status
        FROM equipment ORDER BY equipment_id DESC
    """).fetchall()

    return render_template(
        "admin_equipment.html",
        first_name=session.get("first_name", "Administrator"),
        equipment=equipment,
        total_equipment_types=len(equipment),
        total_stock=sum(item["quantity"] for item in equipment)
    )


@app.route("/admin/equipment/edit/<int:equipment_id>", methods=["POST"])
@admin_required
def edit_equipment(equipment_id):
    db = get_db()

    item = db.execute("""
        SELECT * FROM equipment
        WHERE equipment_id = ?
    """, (equipment_id,)).fetchone()

    if item is None:
        flash("Equipment not found.", "error")
        return redirect(url_for("admin_equipment"))

    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()
    quantity_text = request.form.get("quantity", "").strip()
    condition = request.form.get("condition", "").strip()

    if not name or not quantity_text:
        flash("Equipment name and quantity are required.", "error")
        return redirect(url_for("admin_equipment"))

    try:
        quantity = int(quantity_text)
        if quantity < 0 or quantity > 10000:
            raise ValueError
    except ValueError:
        flash("Quantity must be a whole number from 0 to 10000.", "error")
        return redirect(url_for("admin_equipment"))

    if condition not in ALLOWED_CONDITIONS:
        flash("Please select a valid equipment condition.", "error")
        return redirect(url_for("admin_equipment"))

    # Keep the current image unless a new one is uploaded
    image_filename = item["image_filename"]
    new_image_path = None

    image = request.files.get("image")

    if image and image.filename:
        safe_name = secure_filename(image.filename)
        extension = Path(safe_name).suffix.lower()

        if not safe_name or extension not in ALLOWED_IMAGE_EXTENSIONS:
            flash("Upload a JPG, JPEG, PNG, or WEBP image.", "error")
            return redirect(url_for("admin_equipment"))

        image_folder = Path(app.static_folder) / "images" / "equipment"
        image_folder.mkdir(parents=True, exist_ok=True)

        image_filename = f"{uuid.uuid4().hex}_{safe_name}"
        new_image_path = image_folder / image_filename

        try:
            image.save(new_image_path)
        except OSError:
            flash("Could not upload the new equipment image.", "error")
            return redirect(url_for("admin_equipment"))

    try:
        db.execute("""
            UPDATE equipment
            SET name = ?,
                description = ?,
                quantity = ?,
                condition = ?,
                image_filename = ?
            WHERE equipment_id = ?
        """, (
            name,
            description,
            quantity,
            condition,
            image_filename,
            equipment_id
        ))

        db.commit()

        # Remove the old image only after the database update succeeds
        if new_image_path and item["image_filename"]:
            old_image = (
                Path(app.static_folder)
                / "images" / "equipment"
                / item["image_filename"]
            )
            if old_image.is_file():
                old_image.unlink()

        flash(f"{name} was updated successfully.", "success")

    except sqlite3.Error:
        db.rollback()

        # Remove the newly uploaded image if the update failed
        if new_image_path and new_image_path.is_file():
            new_image_path.unlink()

        app.logger.exception("Could not update equipment")
        flash("Could not update the equipment. Please try again.", "error")

    return redirect(url_for("admin_equipment"))


@app.route("/admin/equipment/delete/<int:equipment_id>", methods=["POST"])
@admin_required
def delete_equipment(equipment_id):
    db = get_db()

    item = db.execute("""
        SELECT equipment_id, name, image_filename
        FROM equipment
        WHERE equipment_id = ?
    """, (equipment_id,)).fetchone()

    if item is None:
        flash("Equipment not found.", "error")
        return redirect(url_for("admin_equipment"))

    # Check whether this equipment has borrowing history
    has_requests = db.execute("""
        SELECT 1 FROM borrowing_requests
        WHERE equipment_id = ?
        LIMIT 1
    """, (equipment_id,)).fetchone()

    has_borrowings = db.execute("""
        SELECT 1 FROM borrowings
        WHERE equipment_id = ?
        LIMIT 1
    """, (equipment_id,)).fetchone()

    if has_requests or has_borrowings:
        flash(
            "This equipment cannot be deleted because it has borrowing records. "
            "You can edit it or change its status instead.",
            "warning"
        )
        return redirect(url_for("admin_equipment"))

    try:
        db.execute("""
            DELETE FROM equipment
            WHERE equipment_id = ?
        """, (equipment_id,))

        db.commit()

        # Remove its image after successful deletion
        if item["image_filename"]:
            image_path = (
                Path(app.static_folder)
                / "images" / "equipment"
                / item["image_filename"]
            )

            if image_path.is_file():
                image_path.unlink()

        flash(f"{item['name']} was deleted successfully.", "success")

    except sqlite3.Error:
        db.rollback()
        app.logger.exception("Could not delete equipment")
        flash("Could not delete the equipment. Please try again.", "error")

    return redirect(url_for("admin_equipment"))


# ==========================================
# ADMIN BORROWINGS MANAGEMENT
# ==========================================

def refresh_overdue_borrowings(db):
    """Mark unreturned borrowings past their due date as Overdue."""
    db.execute("""
        UPDATE borrowings
        SET status = 'Overdue'
        WHERE returned_at IS NULL
          AND status = 'Borrowed'
          AND date(due_date) < date('now', 'localtime')
    """)
    db.commit()


@app.route("/admin-borrowings")
@admin_required
def admin_borrowings():
    db = get_db()
    refresh_overdue_borrowings(db)

    request_list = db.execute("""
        SELECT
            r.request_id,
            r.quantity,
            r.purpose,
            r.requested_due_date,
            r.approved_due_date,
            r.status,
            r.admin_note,
            r.created_at,
            u.first_name,
            u.last_name,
            e.name AS equipment_name,
            e.quantity AS available_quantity
        FROM borrowing_requests r
        JOIN users u ON u.user_id = r.user_id
        JOIN equipment e ON e.equipment_id = r.equipment_id
        ORDER BY CASE r.status WHEN 'Pending' THEN 0 ELSE 1 END,
                 r.created_at DESC
    """).fetchall()

    borrowing_list = db.execute("""
        SELECT
            b.borrowing_id,
            b.quantity,
            b.borrowed_at,
            b.due_date,
            b.returned_at,
            b.return_condition,
            b.status,
            u.first_name,
            u.last_name,
            e.name AS equipment_name,
            COALESCE((SELECT SUM(p.amount) FROM penalties p
                      WHERE p.borrowing_id = b.borrowing_id
                        AND p.status != 'Waived'), 0) AS penalty_total,
            COALESCE((SELECT SUM(p.amount) FROM penalties p
                      WHERE p.borrowing_id = b.borrowing_id
                        AND p.status = 'Unpaid'), 0) AS penalty_unpaid
        FROM borrowings b
        JOIN users u ON u.user_id = b.user_id
        JOIN equipment e ON e.equipment_id = b.equipment_id
        ORDER BY CASE b.status
                     WHEN 'Overdue' THEN 0
                     WHEN 'Borrowed' THEN 1
                     ELSE 2
                 END,
                 b.borrowed_at DESC
    """).fetchall()

    counts = db.execute("""
        SELECT
            (SELECT COUNT(*) FROM borrowing_requests
             WHERE status = 'Pending') AS pending_requests,
            (SELECT COUNT(*) FROM borrowings
             WHERE status = 'Borrowed') AS active_borrowings,
            (SELECT COUNT(*) FROM borrowings
             WHERE status = 'Overdue') AS overdue_borrowings,
            (SELECT COUNT(*) FROM borrowings
             WHERE status = 'Returned') AS returned_borrowings,
            (SELECT COUNT(*) FROM penalties
             WHERE status = 'Unpaid') AS unpaid_penalties,
            (SELECT COALESCE(SUM(amount), 0) FROM penalties
             WHERE status = 'Unpaid') AS unpaid_amount
    """).fetchone()

    penalty_list = db.execute("""
        SELECT
            p.penalty_id,
            p.amount,
            p.reason,
            p.status,
            p.imposed_at,
            u.first_name,
            u.last_name,
            e.name AS equipment_name
        FROM penalties p
        JOIN borrowings b ON b.borrowing_id = p.borrowing_id
        JOIN users u ON u.user_id = b.user_id
        JOIN equipment e ON e.equipment_id = b.equipment_id
        ORDER BY CASE p.status WHEN 'Unpaid' THEN 0 ELSE 1 END,
                 p.penalty_id DESC
    """).fetchall()

    return render_template(
        "admin_borrowings.html",
        first_name=session.get("first_name", "Administrator"),
        request_list=request_list,
        borrowing_list=borrowing_list,
        penalty_list=penalty_list,
        counts=counts
    )


@app.route("/admin/borrowings/request/<int:request_id>/review", methods=["POST"])
@admin_required
def review_borrow_request(request_id):
    db = get_db()

    decision = request.form.get("decision", "").strip()
    admin_note = request.form.get("admin_note", "").strip()

    if decision not in ("Approved", "Rejected"):
        flash("Invalid request decision.", "error")
        return redirect(url_for("admin_borrowings"))

    borrow_request = db.execute("""
        SELECT
            r.request_id, r.user_id, r.equipment_id, r.quantity,
            r.requested_due_date, r.status,
            e.name AS equipment_name,
            e.quantity AS stock,
            e.status AS equipment_status,
            e.condition AS equipment_condition
        FROM borrowing_requests r
        JOIN equipment e ON e.equipment_id = r.equipment_id
        WHERE r.request_id = ?
    """, (request_id,)).fetchone()

    if borrow_request is None:
        flash("Borrowing request not found.", "error")
        return redirect(url_for("admin_borrowings"))

    if borrow_request["status"] != "Pending":
        flash("This request has already been reviewed.", "warning")
        return redirect(url_for("admin_borrowings"))

    # ---------- REJECT ----------
    if decision == "Rejected":
        if not admin_note:
            flash("Please give a reason for rejecting the request.", "error")
            return redirect(url_for("admin_borrowings"))

        try:
            db.execute("""
                UPDATE borrowing_requests
                SET status = 'Rejected', admin_note = ?
                WHERE request_id = ? AND status = 'Pending'
            """, (admin_note, request_id))

            add_notification(
                db, borrow_request["user_id"],
                f"Your request to borrow {borrow_request['equipment_name']} "
                f"was rejected. Reason: {admin_note}",
                "Request"
            )
            db.commit()
            flash("Request rejected.", "warning")
        except sqlite3.Error:
            db.rollback()
            app.logger.exception("Could not reject borrowing request")
            flash("Could not reject the request. Please try again.", "error")

        return redirect(url_for("admin_borrowings"))

    # ---------- APPROVE ----------
    due_text = (
        request.form.get("approved_due_date", "").strip()
        or borrow_request["requested_due_date"]
    )

    try:
        due_date = date.fromisoformat(due_text)
    except ValueError:
        flash("Please select a valid return date.", "error")
        return redirect(url_for("admin_borrowings"))

    if due_date <= date.today():
        flash("The return date must be in the future.", "error")
        return redirect(url_for("admin_borrowings"))

    if (
        borrow_request["equipment_status"] != "Active"
        or borrow_request["equipment_condition"] == "Needs Repair"
        or borrow_request["stock"] < borrow_request["quantity"]
    ):
        flash(
            "Cannot approve: the equipment is unavailable or there is "
            "not enough stock.",
            "error"
        )
        return redirect(url_for("admin_borrowings"))

    try:
        # Take the items out of available stock (guarded against races)
        cursor = db.execute("""
            UPDATE equipment
            SET quantity = quantity - ?
            WHERE equipment_id = ? AND quantity >= ?
        """, (
            borrow_request["quantity"],
            borrow_request["equipment_id"],
            borrow_request["quantity"]
        ))
        if cursor.rowcount == 0:
            raise ValueError("Not enough stock")

        db.execute("""
            UPDATE borrowing_requests
            SET status = 'Approved',
                approved_due_date = ?,
                admin_note = ?
            WHERE request_id = ? AND status = 'Pending'
        """, (due_date.isoformat(), admin_note or None, request_id))

        db.execute("""
            INSERT INTO borrowings (
                request_id, user_id, equipment_id, quantity, due_date
            ) VALUES (?, ?, ?, ?, ?)
        """, (
            request_id,
            borrow_request["user_id"],
            borrow_request["equipment_id"],
            borrow_request["quantity"],
            due_date.isoformat()
        ))

        add_notification(
            db, borrow_request["user_id"],
            f"Your request to borrow {borrow_request['equipment_name']} "
            f"was approved. Please return it by {due_date.isoformat()}.",
            "Request"
        )
        db.commit()
        flash(
            f"Request approved. {borrow_request['equipment_name']} "
            "is now marked as borrowed.",
            "success"
        )
    except (sqlite3.Error, ValueError):
        db.rollback()
        app.logger.exception("Could not approve borrowing request")
        flash("Could not approve the request. Please try again.", "error")

    return redirect(url_for("admin_borrowings"))


@app.route("/admin/borrowings/<int:borrowing_id>/return", methods=["POST"])
@admin_required
def return_borrowing(borrowing_id):
    db = get_db()

    return_condition = request.form.get("return_condition", "").strip()
    if return_condition not in ALLOWED_CONDITIONS:
        flash("Please select the condition of the returned equipment.", "error")
        return redirect(url_for("admin_borrowings", tab="borrowings"))

    # Optional penalty recorded together with the return
    penalty_text = request.form.get("penalty_amount", "").strip()
    penalty_reason = request.form.get("penalty_reason", "").strip()
    penalty_amount = None

    if penalty_text:
        penalty_amount = parse_penalty_amount(penalty_text)
        if penalty_amount is None:
            flash(
                "Enter a valid penalty amount, or leave it empty for no penalty.",
                "error"
            )
            return redirect(url_for("admin_borrowings", tab="borrowings"))
        if not penalty_reason:
            flash("Please give a reason for the penalty.", "error")
            return redirect(url_for("admin_borrowings", tab="borrowings"))
        if len(penalty_reason) > 200:
            flash("The penalty reason must be 200 characters or fewer.", "error")
            return redirect(url_for("admin_borrowings", tab="borrowings"))

    borrowing = db.execute("""
        SELECT
            b.borrowing_id, b.user_id, b.equipment_id,
            b.quantity, b.returned_at,
            e.name AS equipment_name
        FROM borrowings b
        JOIN equipment e ON e.equipment_id = b.equipment_id
        WHERE b.borrowing_id = ?
    """, (borrowing_id,)).fetchone()

    if borrowing is None:
        flash("Borrowing record not found.", "error")
        return redirect(url_for("admin_borrowings"))

    if borrowing["returned_at"] is not None:
        flash("This equipment has already been returned.", "warning")
        return redirect(url_for("admin_borrowings"))

    try:
        db.execute("""
            UPDATE borrowings
            SET returned_at = CURRENT_TIMESTAMP,
                return_condition = ?,
                status = 'Returned'
            WHERE borrowing_id = ? AND returned_at IS NULL
        """, (return_condition, borrowing_id))

        # Put the items back into available stock
        db.execute("""
            UPDATE equipment
            SET quantity = quantity + ?
            WHERE equipment_id = ?
        """, (borrowing["quantity"], borrowing["equipment_id"]))

        add_notification(
            db, borrowing["user_id"],
            f"Your return of {borrowing['equipment_name']} has been recorded.",
            "Return"
        )

        if penalty_amount is not None:
            db.execute("""
                INSERT INTO penalties (borrowing_id, amount, reason, imposed_by)
                VALUES (?, ?, ?, ?)
            """, (borrowing_id, penalty_amount, penalty_reason, session["user_id"]))

            add_notification(
                db, borrowing["user_id"],
                f"A penalty of \u20b1{penalty_amount:,.2f} was added for "
                f"{borrowing['equipment_name']}: {penalty_reason}",
                "Penalty"
            )

        db.commit()

        if penalty_amount is not None:
            flash(
                f"A penalty of \u20b1{penalty_amount:,.2f} was added.",
                "warning"
            )

        if return_condition == "Needs Repair":
            flash(
                f"{borrowing['equipment_name']} was returned and needs repair. "
                "Update its stock or condition on the Equipment page.",
                "warning"
            )
        else:
            flash(
                f"{borrowing['equipment_name']} was marked as returned.",
                "success"
            )
    except sqlite3.Error:
        db.rollback()
        app.logger.exception("Could not record return")
        flash("Could not record the return. Please try again.", "error")

    return redirect(url_for("admin_borrowings", tab="borrowings"))


# ==========================================
# ADMIN PENALTIES
# ==========================================

def parse_penalty_amount(text):
    """Return a valid penalty amount (rounded to centavos) or None."""
    try:
        amount = round(float(text), 2)
    except (TypeError, ValueError):
        return None

    if not math.isfinite(amount) or amount <= 0 or amount > 100000:
        return None
    return amount


@app.route("/admin/borrowings/<int:borrowing_id>/penalty", methods=["POST"])
@admin_required
def add_penalty(borrowing_id):
    db = get_db()
    back = url_for("admin_borrowings", tab="penalties")

    amount = parse_penalty_amount(request.form.get("amount", "").strip())
    reason = request.form.get("reason", "").strip()

    if amount is None:
        flash("Enter a penalty amount greater than zero.", "error")
        return redirect(back)
    if not reason:
        flash("Please give a reason for the penalty.", "error")
        return redirect(back)
    if len(reason) > 200:
        flash("The penalty reason must be 200 characters or fewer.", "error")
        return redirect(back)

    borrowing = db.execute("""
        SELECT b.borrowing_id, b.user_id, e.name AS equipment_name
        FROM borrowings b
        JOIN equipment e ON e.equipment_id = b.equipment_id
        WHERE b.borrowing_id = ?
    """, (borrowing_id,)).fetchone()

    if borrowing is None:
        flash("Borrowing record not found.", "error")
        return redirect(back)

    try:
        db.execute("""
            INSERT INTO penalties (borrowing_id, amount, reason, imposed_by)
            VALUES (?, ?, ?, ?)
        """, (borrowing_id, amount, reason, session["user_id"]))

        add_notification(
            db, borrowing["user_id"],
            f"A penalty of \u20b1{amount:,.2f} was added for "
            f"{borrowing['equipment_name']}: {reason}",
            "Penalty"
        )
        db.commit()
        flash(f"Penalty of \u20b1{amount:,.2f} added.", "success")
    except sqlite3.Error:
        db.rollback()
        app.logger.exception("Could not add penalty")
        flash("Could not add the penalty. Please try again.", "error")

    return redirect(back)


@app.route("/admin/penalties/<int:penalty_id>/status", methods=["POST"])
@admin_required
def update_penalty_status(penalty_id):
    db = get_db()
    back = url_for("admin_borrowings", tab="penalties")

    new_status = request.form.get("status", "").strip()
    if new_status not in ("Paid", "Waived"):
        flash("Invalid penalty status.", "error")
        return redirect(back)

    penalty = db.execute("""
        SELECT p.penalty_id, p.amount, p.status,
               b.user_id, e.name AS equipment_name
        FROM penalties p
        JOIN borrowings b ON b.borrowing_id = p.borrowing_id
        JOIN equipment e ON e.equipment_id = b.equipment_id
        WHERE p.penalty_id = ?
    """, (penalty_id,)).fetchone()

    if penalty is None:
        flash("Penalty not found.", "error")
        return redirect(back)

    if penalty["status"] != "Unpaid":
        flash("This penalty has already been settled.", "warning")
        return redirect(back)

    try:
        db.execute("""
            UPDATE penalties SET status = ?
            WHERE penalty_id = ? AND status = 'Unpaid'
        """, (new_status, penalty_id))

        wording = "marked as paid" if new_status == "Paid" else "waived"
        add_notification(
            db, penalty["user_id"],
            f"Your penalty of \u20b1{penalty['amount']:,.2f} for "
            f"{penalty['equipment_name']} was {wording}.",
            "Penalty"
        )
        db.commit()
        flash(f"Penalty {wording}.", "success")
    except sqlite3.Error:
        db.rollback()
        app.logger.exception("Could not update penalty")
        flash("Could not update the penalty. Please try again.", "error")

    return redirect(back)


# ==========================================
# ADMIN REPORTS
# ==========================================

@app.route("/admin-reports")
@admin_required
def admin_reports():
    db = get_db()
    refresh_overdue_borrowings(db)

    # ---- optional date range (?from=YYYY-MM-DD&to=YYYY-MM-DD) ----
    def read_date(name):
        try:
            return date.fromisoformat(request.args.get(name, "").strip())
        except ValueError:
            return None

    date_from = read_date("from")
    date_to = read_date("to")
    if date_from and date_to and date_from > date_to:
        date_from, date_to = date_to, date_from

    def date_filter(column):
        clause, params = "", []
        if date_from:
            clause += f" AND date({column}) >= ?"
            params.append(date_from.isoformat())
        if date_to:
            clause += f" AND date({column}) <= ?"
            params.append(date_to.isoformat())
        return clause, params

    # ---- snapshots: how things stand today (not date filtered) ----
    equipment_summary = db.execute("""
        SELECT
            COUNT(*) AS total_equipment_types,
            COALESCE(SUM(quantity), 0) AS total_stock,
            COALESCE(SUM(CASE WHEN status = 'Active' THEN 1 ELSE 0 END), 0)
                AS active_equipment,
            COALESCE(SUM(CASE WHEN status != 'Active' THEN 1 ELSE 0 END), 0)
                AS inactive_equipment
        FROM equipment
    """).fetchone()

    user_summary = db.execute("""
        SELECT
            COUNT(*) AS total_users,
            COALESCE(SUM(CASE WHEN status = 'Approved' THEN 1 ELSE 0 END), 0)
                AS approved_users,
            COALESCE(SUM(CASE WHEN status = 'Pending' THEN 1 ELSE 0 END), 0)
                AS pending_users,
            COALESCE(SUM(CASE WHEN status = 'Rejected' THEN 1 ELSE 0 END), 0)
                AS rejected_users
        FROM users
    """).fetchone()

    overdue_list = db.execute("""
        SELECT
            u.first_name,
            u.last_name,
            e.name AS equipment_name,
            b.quantity,
            b.due_date,
            CAST(
                julianday(date('now', 'localtime')) - julianday(date(b.due_date))
                AS INTEGER
            ) AS days_overdue
        FROM borrowings b
        JOIN users u ON u.user_id = b.user_id
        JOIN equipment e ON e.equipment_id = b.equipment_id
        WHERE b.status = 'Overdue'
        ORDER BY b.due_date ASC
    """).fetchall()

    low_stock = db.execute("""
        SELECT name, quantity, condition
        FROM equipment
        WHERE status = 'Active' AND quantity <= 2
        ORDER BY quantity, name
        LIMIT 10
    """).fetchall()

    awaiting_review = db.execute("""
        SELECT COUNT(*) FROM borrowing_requests WHERE status = 'Pending'
    """).fetchone()[0]

    # ---- activity inside the chosen period ----
    borrow_clause, borrow_params = date_filter("b.borrowed_at")
    period_borrowings = db.execute(f"""
        SELECT
            b.borrowing_id, b.quantity, b.borrowed_at, b.due_date,
            b.returned_at, b.status,
            u.first_name, u.last_name,
            e.name AS equipment_name
        FROM borrowings b
        JOIN users u ON u.user_id = b.user_id
        JOIN equipment e ON e.equipment_id = b.equipment_id
        WHERE 1 = 1{borrow_clause}
        ORDER BY b.borrowed_at DESC, b.borrowing_id DESC
    """, borrow_params).fetchall()

    request_clause, request_params = date_filter("r.created_at")
    period_requests = db.execute(f"""
        SELECT r.status FROM borrowing_requests r
        WHERE 1 = 1{request_clause}
    """, request_params).fetchall()

    penalty_clause, penalty_params = date_filter("p.imposed_at")
    penalty_totals = db.execute(f"""
        SELECT
            COALESCE(SUM(CASE WHEN p.status != 'Waived'
                              THEN p.amount ELSE 0 END), 0) AS total,
            COALESCE(SUM(CASE WHEN p.status = 'Unpaid'
                              THEN p.amount ELSE 0 END), 0) AS unpaid
        FROM penalties p
        WHERE 1 = 1{penalty_clause}
    """, penalty_params).fetchone()

    top_equipment = db.execute(f"""
        SELECT
            e.name,
            COUNT(b.borrowing_id) AS times_borrowed,
            COALESCE(SUM(b.quantity), 0) AS total_quantity
        FROM borrowings b
        JOIN equipment e ON e.equipment_id = b.equipment_id
        WHERE 1 = 1{borrow_clause}
        GROUP BY e.equipment_id
        ORDER BY times_borrowed DESC, e.name
        LIMIT 5
    """, borrow_params).fetchall()

    summary = {
        "requests_total": len(period_requests),
        "requests_approved": sum(1 for r in period_requests if r["status"] == "Approved"),
        "requests_closed": sum(
            1 for r in period_requests if r["status"] in ("Rejected", "Cancelled")
        ),
        "awaiting_review": awaiting_review,
        "borrowings_total": len(period_borrowings),
        "items_total": sum(b["quantity"] for b in period_borrowings),
        "returned": sum(1 for b in period_borrowings if b["status"] == "Returned"),
        "not_returned": sum(
            1 for b in period_borrowings if b["status"] in ("Borrowed", "Overdue")
        ),
        "returned_late": sum(
            1 for b in period_borrowings
            if b["returned_at"] and b["returned_at"][:10] > b["due_date"]
        ),
        "overdue_now": len(overdue_list),
        "penalties_total": penalty_totals["total"],
        "penalties_unpaid": penalty_totals["unpaid"],
    }

    # The printed table shows the 100 newest records of the period
    transactions_limit = 100

    def pretty(value):
        return value.strftime("%B %d, %Y")

    if date_from and date_to:
        period = f"{pretty(date_from)} to {pretty(date_to)}"
    elif date_from:
        period = f"From {pretty(date_from)}"
    elif date_to:
        period = f"Until {pretty(date_to)}"
    else:
        period = "All time"

    admin_row = db.execute(
        "SELECT first_name, last_name FROM users WHERE user_id = ?",
        (session["user_id"],)
    ).fetchone()
    prepared_by = (
        f"{admin_row['first_name']} {admin_row['last_name']}"
        if admin_row else session.get("first_name", "Administrator")
    )

    return render_template(
        "admin_reports.html",
        first_name=session.get("first_name", "Administrator"),
        prepared_by=prepared_by,
        report_date=date.today().strftime("%B %d, %Y"),
        period=period,
        date_from=date_from.isoformat() if date_from else "",
        date_to=date_to.isoformat() if date_to else "",
        equipment_summary=equipment_summary,
        user_summary=user_summary,
        summary=summary,
        overdue_list=overdue_list,
        low_stock=low_stock,
        top_equipment=top_equipment,
        transactions=period_borrowings[:transactions_limit],
        transactions_total=len(period_borrowings),
        transactions_limit=transactions_limit
    )


# ==========================================
# USER DASHBOARD
# ==========================================

@app.route("/user-dashboard")
@user_required
def user_dashboard():
    db = get_db()
    user_id = session["user_id"]
    refresh_overdue_borrowings(db)

    pending_equipment_ids = [
        row["equipment_id"] for row in db.execute("""
            SELECT DISTINCT equipment_id FROM borrowing_requests
            WHERE user_id = ? AND status = 'Pending'
        """, (user_id,)).fetchall()
    ]

    available_equipment = db.execute("""
        SELECT equipment_id, name, description, image_filename,
               quantity, condition
        FROM equipment
        WHERE status = 'Active' AND quantity > 0
          AND condition != 'Needs Repair'
        ORDER BY name
    """).fetchall()

    active_borrowings = db.execute("""
        SELECT b.borrowing_id, b.quantity, b.due_date, b.status,
               e.name AS equipment_name
        FROM borrowings b
        JOIN equipment e ON e.equipment_id = b.equipment_id
        WHERE b.user_id = ? AND b.returned_at IS NULL
        ORDER BY b.due_date
    """, (user_id,)).fetchall()

    pending_requests = db.execute("""
        SELECT COUNT(*) FROM borrowing_requests
        WHERE user_id = ? AND status = 'Pending'
    """, (user_id,)).fetchone()[0]

    overdue_count = db.execute("""
        SELECT COUNT(*) FROM borrowings
        WHERE user_id = ? AND returned_at IS NULL
          AND date(due_date) < date('now', 'localtime')
    """, (user_id,)).fetchone()[0]

    unpaid_penalties = db.execute("""
        SELECT COALESCE(SUM(p.amount), 0)
        FROM penalties p
        JOIN borrowings b ON b.borrowing_id = p.borrowing_id
        WHERE b.user_id = ? AND p.status = 'Unpaid'
    """, (user_id,)).fetchone()[0]

    notifications = db.execute("""
        SELECT notification_id, message, notification_type,
               is_read, created_at
        FROM notifications WHERE user_id = ?
        ORDER BY created_at DESC, notification_id DESC LIMIT 5
    """, (user_id,)).fetchall()

    return render_template(
        "user_dashboard.html",
        user_id=user_id,
        username=session["username"],
        first_name=session["first_name"],
        available_equipment=available_equipment,
        pending_equipment_ids=pending_equipment_ids,
        active_borrowings=active_borrowings,
        pending_requests=pending_requests,
        overdue_count=overdue_count,
        unpaid_penalties=unpaid_penalties,
        notifications=notifications
    )


# ==========================================
# USER BORROWING REQUEST
# ==========================================

@app.route("/borrow/request/<int:equipment_id>", methods=["POST"])
@user_required
def request_borrow(equipment_id):
    db = get_db()
    try:
        quantity = int(request.form.get("quantity", "1"))
    except ValueError:
        flash("Please enter a valid quantity.", "error")
        return redirect(url_for("user_dashboard"))

    purpose = request.form.get("purpose", "").strip()
    requested_due_date = request.form.get("requested_due_date", "").strip()

    if quantity < 1 or not purpose or not requested_due_date:
        flash("Enter a quantity, purpose, and requested return date.", "error")
        return redirect(url_for("user_dashboard"))

    try:
        due_date = date.fromisoformat(requested_due_date)
    except ValueError:
        flash("Please select a valid return date.", "error")
        return redirect(url_for("user_dashboard"))

    if due_date <= date.today():
        flash("The requested return date must be in the future.", "error")
        return redirect(url_for("user_dashboard"))

    equipment = db.execute("""
        SELECT equipment_id, name, quantity, condition, status
        FROM equipment WHERE equipment_id = ?
    """, (equipment_id,)).fetchone()

    if (
        equipment is None or equipment["status"] != "Active"
        or equipment["condition"] == "Needs Repair"
        or equipment["quantity"] < quantity
    ):
        flash("Equipment is unavailable in the requested quantity.", "error")
        return redirect(url_for("user_dashboard"))

    duplicate = db.execute("""
        SELECT request_id FROM borrowing_requests
        WHERE user_id = ? AND equipment_id = ? AND status = 'Pending'
    """, (session["user_id"], equipment_id)).fetchone()

    if duplicate:
        flash("You already have a pending request for this equipment.", "warning")
        return redirect(url_for("user_dashboard"))

    db.execute("""
        INSERT INTO borrowing_requests (
            user_id, equipment_id, quantity, purpose, requested_due_date
        ) VALUES (?, ?, ?, ?, ?)
    """, (
        session["user_id"], equipment_id, quantity, purpose, requested_due_date
    ))
    add_notification(
        db, session["user_id"],
        f"Your request to borrow {equipment['name']} has been submitted.",
        "Request"
    )

    # Let the administrators know that someone wants to borrow equipment
    requester = db.execute(
        "SELECT first_name, last_name FROM users WHERE user_id = ?",
        (session["user_id"],)
    ).fetchone()
    requester_name = (
        f"{requester['first_name']} {requester['last_name']}"
        if requester else session["first_name"]
    )
    notify_admins(
        db,
        f"{requester_name} wants to borrow {quantity} x {equipment['name']}.",
        "Request"
    )
    db.commit()
    flash("Request submitted. Wait for administrator approval.", "success")
    return redirect(url_for("user_dashboard"))


# ==========================================
# USER REQUESTS, BORROWINGS, NOTIFICATIONS
# ==========================================

@app.route("/borrow/request/<int:request_id>/cancel", methods=["POST"])
@user_required
def cancel_borrow_request(request_id):
    db = get_db()

    borrow_request = db.execute("""
        SELECT r.request_id, r.status, e.name AS equipment_name
        FROM borrowing_requests r
        JOIN equipment e ON e.equipment_id = r.equipment_id
        WHERE r.request_id = ? AND r.user_id = ?
    """, (request_id, session["user_id"])).fetchone()

    if borrow_request is None:
        flash("Request not found.", "error")
        return redirect(url_for("my_requests"))

    if borrow_request["status"] != "Pending":
        flash("Only pending requests can be cancelled.", "warning")
        return redirect(url_for("my_requests"))

    try:
        db.execute("""
            UPDATE borrowing_requests
            SET status = 'Cancelled'
            WHERE request_id = ? AND user_id = ? AND status = 'Pending'
        """, (request_id, session["user_id"]))

        requester = db.execute(
            "SELECT first_name, last_name FROM users WHERE user_id = ?",
            (session["user_id"],)
        ).fetchone()
        requester_name = (
            f"{requester['first_name']} {requester['last_name']}"
            if requester else session["first_name"]
        )
        notify_admins(
            db,
            f"{requester_name} cancelled the request for "
            f"{borrow_request['equipment_name']}.",
            "Request"
        )
        db.commit()
        flash("Your request was cancelled.", "success")
    except sqlite3.Error:
        db.rollback()
        app.logger.exception("Could not cancel request")
        flash("Could not cancel the request. Please try again.", "error")

    return redirect(url_for("my_requests"))


@app.route("/my-requests")
@user_required
def my_requests():
    db = get_db()
    requests_list = db.execute("""
        SELECT r.request_id, r.quantity, r.purpose,
               r.requested_due_date, r.approved_due_date,
               r.status, r.admin_note, r.created_at,
               e.name AS equipment_name
        FROM borrowing_requests r
        JOIN equipment e ON e.equipment_id = r.equipment_id
        WHERE r.user_id = ? ORDER BY r.created_at DESC
    """, (session["user_id"],)).fetchall()
    return render_template(
        "my_requests.html",
        first_name=session["first_name"],
        requests_list=requests_list
    )


@app.route("/my-borrowings")
@user_required
def my_borrowings():
    db = get_db()
    refresh_overdue_borrowings(db)
    borrowing_list = db.execute("""
        SELECT b.borrowing_id, b.quantity, b.borrowed_at, b.due_date,
               b.returned_at, b.status, e.name AS equipment_name,
               (SELECT SUM(p.amount) FROM penalties p
                WHERE p.borrowing_id = b.borrowing_id
                  AND p.status != 'Waived') AS penalty_amount,
               (SELECT group_concat(p.reason, '; ') FROM penalties p
                WHERE p.borrowing_id = b.borrowing_id
                  AND p.status != 'Waived') AS penalty_reason,
               (SELECT CASE
                    WHEN SUM(CASE WHEN p.status = 'Unpaid' THEN 1 ELSE 0 END) > 0
                        THEN 'Unpaid'
                    ELSE 'Paid'
                END
                FROM penalties p
                WHERE p.borrowing_id = b.borrowing_id
                  AND p.status != 'Waived') AS penalty_status
        FROM borrowings b
        JOIN equipment e ON e.equipment_id = b.equipment_id
        WHERE b.user_id = ? ORDER BY b.borrowed_at DESC
    """, (session["user_id"],)).fetchall()
    return render_template(
        "my_borrowings.html",
        first_name=session["first_name"],
        borrowing_list=borrowing_list
    )


@app.route("/my-report")
@user_required
def my_report():
    db = get_db()
    refresh_overdue_borrowings(db)
    user_id = session["user_id"]

    # ---- optional date range (?from=YYYY-MM-DD&to=YYYY-MM-DD) ----
    def read_date(name):
        try:
            return date.fromisoformat(request.args.get(name, "").strip())
        except ValueError:
            return None

    date_from = read_date("from")
    date_to = read_date("to")
    if date_from and date_to and date_from > date_to:
        date_from, date_to = date_to, date_from

    def date_filter(column):
        clause, params = "", []
        if date_from:
            clause += f" AND date({column}) >= ?"
            params.append(date_from.isoformat())
        if date_to:
            clause += f" AND date({column}) <= ?"
            params.append(date_to.isoformat())
        return clause, params

    student = db.execute("""
        SELECT user_id, first_name, last_name, username
        FROM users WHERE user_id = ?
    """, (user_id,)).fetchone()

    borrow_clause, borrow_params = date_filter("b.borrowed_at")
    borrowings = db.execute(f"""
        SELECT
            b.borrowing_id, b.quantity, b.borrowed_at, b.due_date,
            b.returned_at, b.return_condition, b.status,
            e.name AS equipment_name,
            COALESCE((SELECT SUM(p.amount) FROM penalties p
                      WHERE p.borrowing_id = b.borrowing_id
                        AND p.status != 'Waived'), 0)
                AS penalty_total,
            COALESCE((SELECT SUM(p.amount) FROM penalties p
                      WHERE p.borrowing_id = b.borrowing_id
                        AND p.status = 'Unpaid'), 0)
                AS penalty_unpaid
        FROM borrowings b
        JOIN equipment e ON e.equipment_id = b.equipment_id
        WHERE b.user_id = ?{borrow_clause}
        ORDER BY b.borrowed_at DESC
    """, [user_id] + borrow_params).fetchall()

    request_clause, request_params = date_filter("r.created_at")
    requests_list = db.execute(f"""
        SELECT
            r.request_id, r.quantity, r.purpose, r.requested_due_date,
            r.approved_due_date, r.status, r.created_at,
            e.name AS equipment_name
        FROM borrowing_requests r
        JOIN equipment e ON e.equipment_id = r.equipment_id
        WHERE r.user_id = ?{request_clause}
        ORDER BY r.created_at DESC
    """, [user_id] + request_params).fetchall()

    summary = {
        "requests_total": len(requests_list),
        "requests_approved": sum(1 for r in requests_list if r["status"] == "Approved"),
        "requests_pending": sum(1 for r in requests_list if r["status"] == "Pending"),
        "requests_rejected": sum(1 for r in requests_list if r["status"] == "Rejected"),
        "requests_cancelled": sum(1 for r in requests_list if r["status"] == "Cancelled"),
        "borrowings_total": len(borrowings),
        "items_total": sum(b["quantity"] for b in borrowings),
        "returned": sum(1 for b in borrowings if b["status"] == "Returned"),
        "active": sum(1 for b in borrowings if b["status"] == "Borrowed"),
        "overdue": sum(1 for b in borrowings if b["status"] == "Overdue"),
        "returned_late": sum(
            1 for b in borrowings
            if b["returned_at"] and b["returned_at"][:10] > b["due_date"]
        ),
        "penalty_total": sum(b["penalty_total"] for b in borrowings),
        "penalty_unpaid": sum(b["penalty_unpaid"] for b in borrowings),
    }

    def pretty(value):
        return value.strftime("%B %d, %Y")

    if date_from and date_to:
        period = f"{pretty(date_from)} to {pretty(date_to)}"
    elif date_from:
        period = f"From {pretty(date_from)}"
    elif date_to:
        period = f"Until {pretty(date_to)}"
    else:
        period = "All time"

    return render_template(
        "my_report.html",
        first_name=session.get("first_name", ""),
        student=student,
        borrowings=borrowings,
        requests_list=requests_list,
        summary=summary,
        period=period,
        report_date=date.today().strftime("%B %d, %Y"),
        date_from=date_from.isoformat() if date_from else "",
        date_to=date_to.isoformat() if date_to else ""
    )


@app.route("/notifications/feed")
@login_required
def user_notifications_feed():
    db = get_db()
    return jsonify(get_notification_data(db, session["user_id"]))


@app.route("/notifications/read", methods=["POST"])
@login_required
def user_notifications_read():
    db = get_db()
    notification_id = request.form.get("notification_id", "").strip()

    if notification_id.isdigit():
        db.execute("""
            UPDATE notifications SET is_read = 1
            WHERE user_id = ? AND notification_id = ?
        """, (session["user_id"], int(notification_id)))
    else:
        db.execute("""
            UPDATE notifications SET is_read = 1
            WHERE user_id = ? AND is_read = 0
        """, (session["user_id"],))

    db.commit()
    return jsonify(get_notification_data(db, session["user_id"]))


@app.route("/notifications")
@login_required
def view_notifications():
    db = get_db()
    notices = db.execute("""
        SELECT notification_id, message, notification_type,
               is_read, created_at
        FROM notifications WHERE user_id = ?
        ORDER BY created_at DESC, notification_id DESC
    """, (session["user_id"],)).fetchall()

    db.execute(
        "UPDATE notifications SET is_read = 1 WHERE user_id = ?",
        (session["user_id"],)
    )
    db.commit()
    return render_template(
        "notifications.html",
        first_name=session.get("first_name", ""),
        notifications=notices
    )


# ==========================================
# LOGOUT
# ==========================================

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("login"))


# ==========================================
# START APPLICATION
# ==========================================

if __name__ == "__main__":
    init_db()
    app.run(debug=True)