import sqlite3
import pandas as pd
from datetime import datetime

print("🚀 Starting Grand Master Database Migration...")

# 1. Connect to the database and find the table
conn = sqlite3.connect('inventory.db')
cursor = conn.cursor()
cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('assets', 'inventory');")
table_name = cursor.fetchone()[0]

cursor.execute(f"PRAGMA table_info({table_name})")
db_columns = [row[1] for row in cursor.fetchall()]

# 2. Load the ORIGINAL 230 Laptops & Cellphones
old_df = pd.read_csv('ready_for_sqlite.csv')

# 3. Load the NEW 82 Furniture & Tools
furn_df = pd.read_excel('Furniture_Import.xlsx')
new_df = pd.concat([furn_df], ignore_index=True)

# 4. Format the new Excel files so they match the database exactly
now_str = datetime.now().strftime('%Y-%m-%d %H:%M')
new_df['Model / Brand'] = new_df['Model']
new_df['Purchase Date'] = new_df['Date']
new_df['History'] = f"[{now_str}] HISTORICAL EXCEL MIGRATION\n"
new_df['Created Date'] = now_str
new_df['Modified Date'] = now_str
new_df['Employee Email'] = 'None'
new_df['VAT Ex'] = 0.0

# 5. Smart Column Mapper (links Excel words to SQLite words)
def normalize(name):
    return str(name).lower().replace(' ', '').replace('_', '').replace('/', '')

db_map = {normalize(col): col for col in db_columns}

# Rename new data columns
rename_dict = {col: db_map[normalize(col)] for col in new_df.columns if normalize(col) in db_map}
new_df = new_df.rename(columns=rename_dict)

# Rename old data columns (just to be 100% safe)
rename_dict_old = {col: db_map[normalize(col)] for col in old_df.columns if normalize(col) in db_map}
old_df = old_df.rename(columns=rename_dict_old)

# 6. STITCH EVERYTHING TOGETHER
master_df = pd.concat([old_df, new_df], ignore_index=True)

# Filter out any messy columns that don't belong in the database
final_df = master_df[[col for col in master_df.columns if col in db_columns]]

# 7. Wipe the partial database and inject the FULL combined list
cursor.execute(f"DELETE FROM {table_name}")
final_df.to_sql(table_name, conn, if_exists='append', index=False)
conn.commit()
conn.close()

print(f"✅ Success! Injected {len(final_df)} TOTAL items (Old + New) perfectly into the system.")