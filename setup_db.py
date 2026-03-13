# setup_db.py
import sqlite3

def init_db():
    conn = sqlite3.connect('inventory.db')
    c = conn.cursor()
    
    # We create the table with specific columns matching your needs
    # 'asset_tag' is the PRIMARY KEY (It must be unique)
    c.execute('''
        CREATE TABLE IF NOT EXISTS assets (
            asset_tag TEXT PRIMARY KEY,
            device TEXT,
            model_brand TEXT,
            serial TEXT,
            department TEXT,
            price REAL,
            vat_ex REAL,
            purchase_date TEXT,
            expiry_date TEXT,
            status TEXT,
            employee_name TEXT,
            employee_email TEXT,
            history TEXT,
            maintenance_log TEXT,
            created_date TEXT,
            modified_date TEXT
        )
    ''')
    
    conn.commit()
    conn.close()
    print("✅ Success: 'inventory.db' has been created!")

if __name__ == "__main__":
    init_db()