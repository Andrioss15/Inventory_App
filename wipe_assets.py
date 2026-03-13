import sqlite3
from logic import DB_FILE 

# Connect to your database
conn = sqlite3.connect(DB_FILE)
cursor = conn.cursor()

try:
    # 1. Ask the database for a list of ALL tables
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = cursor.fetchall()
    
    wiped_tables = []
    
    # 2. Loop through every table found
    for table_name in tables:
        table = table_name[0]
        
        # 3. If it is NOT the 'users' table and NOT a system table, wipe it!
        if table not in ['users', 'sqlite_sequence']:
            cursor.execute(f"DELETE FROM {table}")
            
            # Bonus: Reset the ID counter so new tickets/reqs start at #1
            cursor.execute("DELETE FROM sqlite_sequence WHERE name=?", (table,))
            
            wiped_tables.append(table)
            
    conn.commit()
    
    if wiped_tables:
        print(f"✅ Successfully wiped and reset: {', '.join(wiped_tables)}")
    else:
        print("⚠️ No tables found to wipe (other than users).")
        
except Exception as e:
    print(f"❌ Error: {e}")

finally:
    conn.close()

print("🔐 Your user accounts are perfectly safe. You are ready for the presentation!")