import sqlite3
import psycopg2
import pandas as pd
from sqlalchemy import create_engine
# 1. Connect to SQLite
sqlite_conn = sqlite3.connect('inventory.db')

# 2. Connect to PostgreSQL (Replace with your password)
pg_engine = create_engine('postgresql+psycopg2://postgres:Furemedy@127.0.0.1:5432/inventory_manager_db')

# 3. List of tables to move
tables_to_move = ['assets', 'users', 'tickets', 'requisitions', 'notifications']

for table in tables_to_move:
    try:
        # Read from old DB
        df = pd.read_sql(f"SELECT * FROM {table}", sqlite_conn)
        
        # Write to new DB (appends data to the tables we just made)
        if not df.empty:
            df.to_sql(table, pg_engine, if_exists='append', index=False)
            print(f"✅ Successfully migrated {len(df)} rows to '{table}'")
        else:
            print(f"⚠️ Table '{table}' was empty, skipping.")
    except Exception as e:
        print(f"❌ Error moving table {table}: {e}")

sqlite_conn.close()
print("🎉 Migration Complete! You can now safely delete inventory.db")