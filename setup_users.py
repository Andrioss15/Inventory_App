import sqlite3
import hashlib

def make_hash(password):
    """Simple SHA-256 hashing so passwords aren't plain text."""
    return hashlib.sha256(str.encode(password)).hexdigest()

def init_users():
    conn = sqlite3.connect('inventory.db')
    c = conn.cursor()
    
    # Create table
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY,
            password TEXT,
            role TEXT
        )
    ''')
    
    # --- DEFINE YOUR 3 ADMINS HERE ---
    # Format: (Username, Password, Role)
    admins = [
        ('admin', make_hash('admin123'), 'Admin'),
        ('accounting_head', make_hash('acountant2026'), 'Admin'),
        ('it_head', make_hash('securepass'), 'Admin')
    ]
    
    print("Adding Admin accounts...")
    for user, pw, role in admins:
        try:
            c.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)", (user, pw, role))
            print(f"✅ Created {role}: {user}")
        except sqlite3.IntegrityError:
            print(f"⚠️  Skipped {user} (Already exists)")
            
    conn.commit()
    conn.close()
    print("User setup complete.")

if __name__ == "__main__":
    init_users()