
import sqlite3
from pathlib import Path

DATABASE = Path(__file__).resolve().parent / "school_equipment.db"

username = input("Enter the username you registered: ").strip()

with sqlite3.connect(DATABASE) as db:
    cursor = db.execute("""
        UPDATE users
        SET user_type = 'Admin',
            status = 'Approved'
        WHERE username = ?
    """, (username,))

    if cursor.rowcount == 1:
        print(f"\nSuccess! {username} is now an approved administrator.")
        print("You can log in to the Admin Dashboard.")
    else:
        print("\nAccount not found. Please check the username.")
