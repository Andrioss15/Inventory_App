import psycopg2 
import pandas as pd
import qrcode
import io
import socket
import smtplib
import os
import tempfile
import hashlib

from email.message import EmailMessage
from datetime import datetime
from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFont 
from io import BytesIO
from sqlalchemy import create_engine

# --- POSTGRESQL CONFIGURATION ---
DB_CONFIG = {
    "host": "127.0.0.1",
    "database": "inventory_manager_db",
    "user": "postgres",
    "password": "Furemedy", 
    "port": "5432"
}

def get_db_connection():
    """Helper to establish a connection to PostgreSQL."""
    return psycopg2.connect(**DB_CONFIG)

def get_db_engine():
    """Creates a SQLAlchemy engine specifically for Pandas read_sql."""
    url = f"postgresql+psycopg2://{DB_CONFIG['user']}:{DB_CONFIG['password']}@{DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['database']}"
    return create_engine(url)

# ==========================================
# PART 1: SQL DATABASE HANDLERS
# ==========================================

def save_attachment(uploaded_file, asset_tag):
    """Saves an uploaded file to the attachments folder."""
    try:
        if not os.path.exists("attachments"):
            os.makedirs("attachments")
        
        ext = os.path.splitext(uploaded_file.name)[1]
        file_path = f"attachments/{asset_tag}{ext}"
        
        with open(file_path, "wb") as f:
            f.write(uploaded_file.getbuffer())
        return file_path
    except Exception as e:
        print(f"File Save Error: {e}")
        return None

def get_attachment(asset_tag):
    """Checks if an attachment exists for a tag and returns the path."""
    if not os.path.exists("attachments"): return None
    for file in os.listdir("attachments"):
        if file.startswith(str(asset_tag)):
            return f"attachments/{file}"
    return None

def load_data(filename=None):
    """Loads data from Postgres and maps columns back to UI Title Case."""
    conn = get_db_connection()
    c = conn.cursor()
    
    c.execute('''
        CREATE TABLE IF NOT EXISTS assets (
            asset_tag VARCHAR PRIMARY KEY,
            device VARCHAR,
            model_brand VARCHAR,
            serial VARCHAR,
            department VARCHAR,
            price NUMERIC(10,2),
            vat_ex NUMERIC(10,2),
            purchase_date VARCHAR,
            expiry_date VARCHAR,
            status VARCHAR DEFAULT 'Available',
            employee_name VARCHAR,
            employee_email VARCHAR,
            history TEXT,
            maintenance_log TEXT,
            created_date VARCHAR,
            modified_date VARCHAR,
            last_audited VARCHAR
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS tickets (
            ticket_id SERIAL PRIMARY KEY,
            asset_tag VARCHAR,
            username VARCHAR,
            issue TEXT,
            status VARCHAR DEFAULT 'Open',
            created_date VARCHAR,
            resolution TEXT
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS requisitions (
            req_id SERIAL PRIMARY KEY,
            username VARCHAR,
            item_requested TEXT,
            reason TEXT,
            status VARCHAR DEFAULT 'Pending',
            request_date VARCHAR,
            reviewer_notes TEXT
        )
    ''')
    
    c.execute('''
        CREATE TABLE IF NOT EXISTS notifications (
            notif_id SERIAL PRIMARY KEY,
            target_user VARCHAR,
            target_role VARCHAR,
            message TEXT,
            type VARCHAR,
            is_read INTEGER DEFAULT 0,
            created_at VARCHAR
        )
    ''')

    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            username VARCHAR PRIMARY KEY,
            email VARCHAR UNIQUE,
            password VARCHAR,
            role VARCHAR DEFAULT 'Guest'
        )
    ''')
    conn.commit()

    # --- SAFETY SCRIPT: Adds the 'email' column if you already created the table previously ---
    c.execute("SELECT column_name FROM information_schema.columns WHERE table_name='users' AND column_name='email'")
    if not c.fetchone():
        try:
            c.execute("ALTER TABLE users ADD COLUMN email VARCHAR UNIQUE")
            conn.commit()
        except:
            conn.rollback()
            
    conn.close()

    # --- FIX: Use SQLAlchemy Engine for reading to stop warnings ---
    try:
        engine = get_db_engine()
        query = "SELECT * FROM assets"
        df = pd.read_sql(query, engine)
    except Exception as e:
        print(f"DB Error: {e}")
        df = pd.DataFrame()
    
    ui_mapping = {
        'asset_tag': 'Asset Tag', 'device': 'Device', 'model_brand': 'Model / Brand',
        'serial': 'Serial', 'department': 'Department', 'price': 'Price',
        'vat_ex': 'VAT Ex', 'purchase_date': 'Purchase Date', 'expiry_date': 'Expiry Date',
        'status': 'Status', 'employee_name': 'Employee Name', 'employee_email': 'Employee Email',
        'history': 'History', 'maintenance_log': 'Maintenance Log',
        'created_date': 'Created Date', 'modified_date': 'Modified Date',
        'last_audited': 'Last Audited'
    }
    df = df.rename(columns=ui_mapping)
    return df, "PostgreSQL", ["PostgreSQL"]

# --- HELPDESK DB FUNCTIONS ---
def submit_ticket(asset_tag, username, issue):
    conn = get_db_connection()
    c = conn.cursor()
    try:
        now = datetime.now().strftime('%Y-%m-%d %H:%M')
        c.execute("INSERT INTO tickets (asset_tag, username, issue, status, created_date, resolution) VALUES (%s, %s, %s, 'Open', %s, '')", 
                  (asset_tag, username, issue, now))
        conn.commit()
        return True
    except Exception as e:
        print(e)
        return False
    finally: conn.close()

def update_ticket_status(ticket_id, new_status, resolution_notes):
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("UPDATE tickets SET status = %s, resolution = %s WHERE ticket_id = %s", 
                  (new_status, resolution_notes, ticket_id))
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        conn.close()

def delete_ticket(ticket_id):
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("DELETE FROM tickets WHERE ticket_id = %s", (ticket_id,))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error deleting ticket: {e}")
        return False
    finally:
        conn.close()

def add_asset_to_db(data):
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("""
            INSERT INTO assets (
                asset_tag, device, model_brand, serial, 
                price, vat_ex, purchase_date, expiry_date, 
                status, history, created_date, modified_date, quantity
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            # ... the data variables below stay exactly the same!
            data.get('Asset Tag'), data.get('Device'), data.get('Model / Brand'), data.get('Serial'),
            data.get('Price'), data.get('VAT Ex'), data.get('Purchase Date'), data.get('Expiry Date'),
            data.get('Status'), data.get('History'), data.get('Created Date'), data.get('Modified Date'),
            data.get('quantity', 1)  # <--- This catches the 50!
        ))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error saving asset: {e}")
        return False
    finally:
        conn.close()

def update_asset_in_db(asset_tag, updates):
    """Updates specific fields for an asset in SQL."""
    conn = get_db_connection()
    c = conn.cursor()
    try:
        set_clause = []
        values = []
        for col, val in updates.items():
            sql_col = col.lower().replace(" / ", "_").replace(" ", "_")
            if val is None or str(val).lower() == 'nan': 
                val = ""
            set_clause.append(f"{sql_col} = %s")
            values.append(val)
            
        set_clause.append("modified_date = %s")
        values.append(datetime.now().strftime('%Y-%m-%d %H:%M'))
        values.append(asset_tag)
        
        query = f"UPDATE assets SET {', '.join(set_clause)} WHERE asset_tag = %s"
        c.execute(query, values)
        conn.commit()
        return True
    except Exception as e:
        print(f"Update Error: {e}")
        return False
    finally: conn.close()

def delete_asset_from_db(asset_tag):
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("DELETE FROM assets WHERE asset_tag = %s", (asset_tag,))
        conn.commit()
        return True
    except Exception: return False
    finally: conn.close()

def generate_next_asset_tag():
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT asset_tag FROM assets")
    tags = [row[0] for row in c.fetchall()]
    conn.close()
    highest = 0
    for tag in tags:
        try:
            num = int(''.join(filter(str.isdigit, str(tag))))
            if num > highest: highest = num
        except: pass
    return str(highest + 1).zfill(5)


# ==========================================
# PART 2: HELPERS & COHERENT QR LOGIC
# ==========================================

def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0); s.connect(('10.254.254.254', 1))
        ip = s.getsockname()[0]; s.close(); return ip
    except: return "localhost"

def get_qr_code(data):
    """Generates the base QR code matching bulk specs."""
    qr = qrcode.QRCode(version=1, box_size=10, border=1)
    qr.add_data(data); qr.make(fit=True)
    img = qr.make_image(fill='black', back_color='white')
    buf = BytesIO(); img.save(buf); return buf.getvalue()

def get_combined_qr_label(qr_bytes, asset_tag, serial, model, device_type="Unknown"):
    """Solo PDF Label generator (66mm x 42mm)."""
    from fpdf import FPDF
    import tempfile
    import os

    pdf = FPDF(unit="mm", format=(66, 42))
    pdf.add_page()
    pdf.set_auto_page_break(False, margin=0)
    
    with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
        tmp.write(qr_bytes)
        tmp_path = tmp.name

    try:
        pdf.set_draw_color(27, 77, 62) 
        pdf.rect(0.5, 0.5, 65, 41)     
        pdf.image(tmp_path, x=2, y=4, w=28, h=28)
        
        pdf.set_xy(32, 6)
        pdf.set_font("helvetica", 'B', 8); pdf.set_text_color(27, 77, 62) 
        pdf.cell(30, 4, txt="WIRELESS LINK INC.", ln=2)
        
        pdf.set_text_color(0, 0, 0); pdf.set_font("helvetica", 'B', 14)
        pdf.cell(30, 8, txt=str(asset_tag), ln=2)
        
        pdf.set_font("helvetica", size=7)
        pdf.cell(30, 4, txt=str(device_type)[:18], ln=2)
        pdf.cell(30, 4, txt="Scan for Details", ln=2)

        return pdf.output(dest='S').encode('latin-1')
    finally:
        if os.path.exists(tmp_path): os.remove(tmp_path)


def generate_bulk_qr_pdf(assets_df):
    """Generates bulk labels in a 3x7 grid."""
    pdf = FPDF(format='A4')
    pdf.set_auto_page_break(auto=True, margin=10)
    pdf.add_page()
    col_width, row_height = 66, 42
    margin_x, margin_y = 8, 12
    cols_per_row = 3
    idx = 0
    for _, row in assets_df.iterrows():
        tag = str(row['Asset Tag'])
        device = str(row.get('Device', 'Unknown'))
        qr_data = f"http://{get_local_ip()}:8501/?search={tag}" 
        
        qr = qrcode.QRCode(box_size=10, border=1)
        qr.add_data(qr_data); qr.make(fit=True)
        img = qr.make_image(fill='black', back_color='white')
        
        with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
            img.save(tmp); tmp_path = tmp.name
            
        col = idx % cols_per_row
        row_num = (idx // cols_per_row) % 7 
        
        if idx > 0 and idx % 21 == 0: pdf.add_page()
        x, y = margin_x + (col * col_width), margin_y + (row_num * row_height)
        
        pdf.set_draw_color(27, 77, 62) 
        pdf.rect(x, y, col_width-2, row_height-2)
        pdf.image(tmp_path, x=x+2, y=y+4, w=28, h=28)
        pdf.set_xy(x + 32, y + 6)
        pdf.set_font("helvetica", 'B', 8); pdf.set_text_color(27, 77, 62) 
        pdf.cell(30, 4, txt="WIRELESS LINK INC.", ln=2)
        
        pdf.set_text_color(0, 0, 0); pdf.set_font("helvetica", 'B', 14)
        pdf.cell(30, 8, txt=tag, ln=2)
        
        pdf.set_font("helvetica", size=7)
        pdf.cell(30, 4, txt=device[:18], ln=2)
        pdf.cell(30, 4, txt="Scan for Details", ln=2)
        
        os.remove(tmp_path)
        idx += 1
        
    return pdf.output(dest='S').encode('latin-1')

def generate_pdf(row, it_sig_data=None, emp_sig_data=None):
    pdf = FPDF()
    pdf.add_page()
    if os.path.exists("logoo.png"): pdf.image("logoo.png", x=10, y=5, w=45)
    pdf.set_font("helvetica", 'B', 20); pdf.set_text_color(27, 77, 62)
    pdf.cell(0, 15, txt="ASSET HANDOVER FORM", ln=True, align='R')
    pdf.line(10, 50, 200, 50); pdf.ln(15)
    
    furniture_cats = ["Office Chair", "Desk", "Meeting Table", "Cabinet", "Whiteboard", "Sofa", "Appliance"]
    is_furniture = str(row.get('Device', '')) in furniture_cats
    lbl_model = "Material / Description" if is_furniture else "Model / Brand"
    lbl_serial = "Location / Room" if is_furniture else "Serial Number"

    details = [
        ("Asset Tag", str(row.get('Asset Tag', 'N/A'))),
        ("Device Category", str(row.get('Device', 'N/A'))),
        ("User / Employee", str(row.get('Employee Name', 'N/A'))),
        ("Department", str(row.get('Department', 'Unassigned'))),
        (lbl_model, str(row.get('Model / Brand', 'N/A'))),
        (lbl_serial, str(row.get('Serial', 'N/A'))),
        ("Price", f"PHP {float(row.get('Price', 0)):,.2f}"),
        ("Issue Date", datetime.now().strftime('%B %d, %Y'))
    ]
    
    for label, val in details:
        pdf.set_fill_color(240, 250, 244); pdf.set_font("helvetica", 'B', 10)
        pdf.cell(50, 12, txt=f" {label}", border=1, fill=True)
        pdf.set_font("helvetica", size=10); pdf.cell(140, 12, txt=f" {val}", border=1, ln=True)

    pdf.ln(12); pdf.set_font("helvetica", 'I', 9)
    pdf.multi_cell(0, 6, txt="The employee acknowledges receipt of the asset in good condition.")
    pdf.ln(50); y_pos = pdf.get_y(); pdf.line(20, y_pos, 80, y_pos); pdf.line(130, y_pos, 190, y_pos)
    pdf.cell(90, 12, txt="IT DEPARTMENT", align='C'); pdf.cell(90, 12, txt="EMPLOYEE SIGNATURE", ln=1, align='C')

    it_path, em_path = None, None
    try:
        if it_sig_data:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
                tmp.write(it_sig_data.getvalue() if hasattr(it_sig_data, 'getvalue') else it_sig_data)
                it_path = tmp.name
            pdf.image(it_path, x=22, y=y_pos - 28, w=60)
        if emp_sig_data:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
                tmp.write(emp_sig_data.getvalue() if hasattr(emp_sig_data, 'getvalue') else emp_sig_data)
                em_path = tmp.name
            pdf.image(em_path, x=132, y=y_pos - 28, w=60)
    finally:
        for p in [it_path, em_path]:
            if p and os.path.exists(p): os.remove(p)
    
    return pdf.output(dest='S').encode('latin-1')

def generate_offboarding_pdf(u_search, results_df, emp_sig_data=None):
    pdf = FPDF()
    pdf.add_page()
    if os.path.exists("logoo.png"): pdf.image("logoo.png", x=10, y=5, w=45)
    pdf.set_font("helvetica", 'B', 18); pdf.set_text_color(114, 28, 36)
    pdf.cell(0, 15, txt="OFFBOARDING CLEARANCE", ln=True, align='R')
    pdf.line(10, 50, 200, 50); pdf.ln(15)
    pdf.set_font("helvetica", 'B', 11); pdf.set_text_color(0, 0, 0)
    pdf.cell(0, 12, txt=f"EMPLOYEE: {u_search.upper()}", ln=True); pdf.ln(12)

    pdf.set_fill_color(230, 230, 230); pdf.set_font("helvetica", 'B', 10)
    pdf.cell(40, 12, " Asset Tag", 1); pdf.cell(50, 12, " Device", 1); pdf.cell(100, 12, " Serial / Location", 1, 1)

    pdf.set_font("helvetica", '', 10)
    for _, row in results_df.iterrows():
        pdf.cell(40, 12, f" {row.get('Asset Tag', 'N/A')}", 1)
        pdf.cell(50, 12, f" {row.get('Device', 'Unknown')}", 1)
        pdf.cell(100, 12, f" {row.get('Serial', 'N/A')}", 1, 1)

    if emp_sig_data:
        pdf.ln(50); y = pdf.get_y(); pdf.line(75, y, 135, y)
        path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
                tmp.write(emp_sig_data.getvalue() if hasattr(emp_sig_data, 'getvalue') else emp_sig_data) 
                path = tmp.name
            pdf.image(path, x=75, y=y - 28, w=60)
        finally:
            if path and os.path.exists(path): os.remove(path)
            
    return pdf.output(dest='S').encode('latin-1')

def get_canvas_image(canvas_result):
    if canvas_result is not None and canvas_result.image_data is not None:
        import numpy as np
        if np.any(canvas_result.image_data[:, :, 3] > 0):
            img = Image.fromarray(canvas_result.image_data.astype('uint8'), 'RGBA')
            bg = Image.new('RGB', img.size, (255, 255, 255))
            bg.paste(img, (0, 0), img)
            buffered = BytesIO(); bg.save(buffered, format="PNG"); buffered.seek(0)
            return buffered
    return None

def send_automated_email(sender, app_password, recipient, subject, body, pdf_file=None, filename=""):
    if not sender or not app_password: return False, "Credentials missing!"
    msg = EmailMessage(); msg['Subject'] = subject; msg['From'] = sender; msg['To'] = recipient
    msg.set_content(body)
    if pdf_file:
        content = bytes(pdf_file) if isinstance(pdf_file, (bytes, bytearray)) else pdf_file.getvalue()
        msg.add_attachment(content, maintype='application', subtype='pdf', filename=filename)
    try:
        with smtplib.SMTP_SSL('smtp.gmail.com', 465) as smtp:
            smtp.login(sender, app_password); smtp.send_message(msg)
        return True, "Email Sent"
    except Exception as e: return False, str(e)


# ==========================================
# PART 3: USER AUTHENTICATION LOGIC
# ==========================================

def make_hash(password):
    return hashlib.sha256(str.encode(password)).hexdigest()

def verify_user(email, password):
    """Checks the email, but returns BOTH the role and the clean username."""
    conn = get_db_connection()
    c = conn.cursor()
    
    # --- AUTO-FIX: Create users table and email column if missing ---
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            username VARCHAR PRIMARY KEY,
            email VARCHAR UNIQUE,
            password VARCHAR,
            role VARCHAR DEFAULT 'Guest'
        )
    ''')
    conn.commit()

    c.execute("SELECT column_name FROM information_schema.columns WHERE table_name='users' AND column_name='email'")
    if not c.fetchone():
        try:
            c.execute("ALTER TABLE users ADD COLUMN email VARCHAR UNIQUE")
            conn.commit()
        except Exception:
            conn.rollback()

    # Now searching by email instead of username
    c.execute("SELECT role, password, username FROM users WHERE email = %s", (email,))
    result = c.fetchone()
    conn.close()
    
    if result:
        db_role, db_pass, db_username = result
        if db_pass == make_hash(password): 
            return db_role, db_username  # Returns the clean Display Name to app.py
    return None, None

def register_new_user(username, email, password):
    """Saves the clean display name, the company email, and the password."""
    conn = get_db_connection()
    c = conn.cursor()
    
    # --- AUTO-FIX: Create users table and email column if missing ---
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            username VARCHAR PRIMARY KEY,
            email VARCHAR UNIQUE,
            password VARCHAR,
            role VARCHAR DEFAULT 'Guest'
        )
    ''')
    conn.commit()

    c.execute("SELECT column_name FROM information_schema.columns WHERE table_name='users' AND column_name='email'")
    if not c.fetchone():
        try:
            c.execute("ALTER TABLE users ADD COLUMN email VARCHAR UNIQUE")
            conn.commit()
        except Exception:
            conn.rollback()

    try:
        # We insert 3 things now: username (Display Name), email, and password
        c.execute("INSERT INTO users (username, email, password, role) VALUES (%s, %s, %s, 'Guest')", 
                  (username, email, make_hash(password)))
        conn.commit()
        return True, "Account created! You can now log in."
    except psycopg2.IntegrityError: 
        conn.rollback()
        return False, "Username or Email already exists."
    finally: 
        conn.close()

def update_user_role(username, new_role):
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("UPDATE users SET role = %s WHERE username = %s", (new_role, username))
        conn.commit(); return True
    except Exception as e:
        print(f"Error updating user role: {e}"); return False
    finally: conn.close()

def delete_user(username):
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("DELETE FROM users WHERE username = %s", (username,))
        conn.commit(); return True
    except Exception as e:
        print(f"Error deleting user: {e}"); return False
    finally: conn.close()

# ==========================================
# PART 4: REQUISITIONS
# ==========================================

def submit_requisition(username, item_requested, reason):
    conn = get_db_connection()
    c = conn.cursor()
    try:
        now = datetime.now().strftime('%Y-%m-%d %H:%M')
        c.execute("INSERT INTO requisitions (username, item_requested, reason, status, request_date, reviewer_notes) VALUES (%s, %s, %s, 'Pending', %s, '')", 
                  (username, item_requested, reason, now))
        conn.commit(); return True
    except Exception as e:
        print(f"Error submitting requisition: {e}"); return False
    finally: conn.close()

def update_requisition_status(req_id, new_status, notes):
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("UPDATE requisitions SET status = %s, reviewer_notes = %s WHERE req_id = %s", 
                  (new_status, notes, req_id))
        conn.commit(); return True
    except Exception as e:
        print(f"Error updating requisition: {e}"); return False
    finally: conn.close()

def delete_requisition(req_id):
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("DELETE FROM requisitions WHERE req_id = %s", (req_id,))
        conn.commit(); return True
    except Exception as e:
        print(f"Error deleting requisition: {e}"); return False
    finally: conn.close()

# ==========================================
# PART 5: NOTIFICATION SYSTEM HANDLERS
# ==========================================

# ==========================================
# PART 5: NOTIFICATION SYSTEM HANDLERS
# ==========================================

def add_notification(message, n_type="info", target_user="NONE", target_role="NONE"):
    conn = get_db_connection()
    c = conn.cursor()
    try:
        now = datetime.now().strftime('%Y-%m-%d %H:%M')
        # We leave out notif_id so the database can use its new SERIAL counter
        c.execute("""
            INSERT INTO notifications (target_user, target_role, message, type, created_at) 
            VALUES (%s, %s, %s, %s, %s)
        """, (str(target_user).strip(), str(target_role).strip(), message, n_type, now))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error: {e}")
        return False
    finally:
        conn.close()

def get_unread_notifications(username, role):
    """Fetches unread notifications using single-layer wildcard matching."""
    conn = get_db_connection()
    c = conn.cursor()
    
    safe_user = str(username).strip()
    clean_role = str(role).strip()
    
    try:
        c.execute("SELECT email FROM users WHERE username ILIKE %s", (safe_user,))
        res = c.fetchone()
        user_email = res[0] if (res and res[0]) else "UNKNOWN_FALLBACK"
    except Exception:
        conn.rollback()
        user_email = "UNKNOWN_FALLBACK"
        
    query = """
        SELECT notif_id, message, type, created_at 
        FROM notifications 
        WHERE (is_read = 0 OR is_read IS NULL) 
        AND (
            target_user ILIKE %s 
            OR target_user ILIKE %s
            OR target_role ILIKE %s
        )
        ORDER BY notif_id DESC LIMIT 15
    """
    try:
        # Fixed: We only wrap in % once here.
        c.execute(query, (f"%{safe_user}%", f"%{user_email}%", f"%{clean_role}%"))
        rows = c.fetchall()
        
        if not rows: 
            return pd.DataFrame(columns=['notif_id', 'message', 'type', 'created_at'])
            
        cols = [desc[0] for desc in c.description]
        return pd.DataFrame(rows, columns=cols)
        
    except Exception as e:
        print(f"Fetch Notifs Error: {e}")
        return pd.DataFrame()
    finally:
        conn.close()

def clear_specific_notifications(notif_ids):
    """Marks notifications as read with explicit transaction handling."""
    if not notif_ids: 
        return True 
        
    conn = get_db_connection()
    c = conn.cursor()
    try:
        # Create the (%s, %s, %s) string
        placeholders = ','.join(['%s'] * len(notif_ids))
        
        # We use a very direct query
        query = f"UPDATE notifications SET is_read = 1 WHERE notif_id IN ({placeholders})"
        
        c.execute(query, tuple(notif_ids))
        
        # This is the most important part - ensuring it's SAVED
        conn.commit() 
        return True
    except Exception as e:
        print(f"DATABASE ERROR: {e}")
        conn.rollback() # Undo the failed attempt so the next one can work
        return False
    finally:
        conn.close()