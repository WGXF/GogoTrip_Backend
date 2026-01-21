
import sqlite3
import os

DB_PATH = 'gogotrip.db'

def add_column_if_not_exists(cursor, table_name, column_name, column_type, default_value=None):
    try:
        if default_value is not None:
            cursor.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type} DEFAULT '{default_value}' NOT NULL")
        else:
            cursor.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}")
        print(f"✅ Added column {column_name} to {table_name}")
    except sqlite3.OperationalError as e:
        if 'duplicate column name' in str(e):
            print(f"ℹ️ Column {column_name} already exists in {table_name}")
        else:
            print(f"❌ Error adding {column_name}: {e}")

def migrate_db():
    if not os.path.exists(DB_PATH):
        print(f"❌ Database not found at {DB_PATH}")
        return

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    print("--- Starting Migration for User Preferences ---")
    
    # Add preferred_language column to users table
    add_column_if_not_exists(cursor, 'users', 'preferred_language', 'VARCHAR(10)', 'en')

    conn.commit()
    conn.close()
    print("--- Migration Completed ---")

if __name__ == '__main__':
    migrate_db()
