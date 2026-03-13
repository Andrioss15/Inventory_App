import streamlit as st
import pandas as pd
import time
import os
import shutil  
import io  
import tempfile
import psycopg2 # Changed from sqlite3 to psycopg2
import logic
from PIL import Image, ImageDraw, ImageFont 
from datetime import datetime
from fpdf import FPDF
from streamlit_drawable_canvas import st_canvas
from sqlalchemy import create_engine
from streamlit_cookies_controller import CookieController # <--- ADDED: Library for persistence
from login_logic import check_login, logout

controller = CookieController()

if not check_login():
    st.stop()

# --- FIX 1: Page Config must be the absolute first Streamlit command ---
st.set_page_config(page_title="Asset Manager", layout="wide", page_icon="logoo.png")
# Remove use_container_width and set a specific pixel width

# Centralized connection settings
DB_CONFIG = {
    "host": "127.0.0.1",
    "database": "inventory_manager_db",
    "user": "postgres",
    "password": "Furemedy",
    "port": "5432"
}

def get_db_engine():
    """Creates a SQLAlchemy engine for Pandas and Postgres."""
    url = f"postgresql+psycopg2://{DB_CONFIG['user']}:{DB_CONFIG['password']}@{DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['database']}"
    return create_engine(url)

def get_db_connection():
    """Helper for raw SQL actions (INSERT/UPDATE/DELETE)."""
    return psycopg2.connect(**DB_CONFIG)
# --- UPDATED IMPORTS: SQL FUNCTIONS ---
from logic import (
    load_data, get_qr_code, generate_pdf,
    generate_offboarding_pdf, get_canvas_image, 
    send_automated_email, get_local_ip,
    generate_next_asset_tag, 
    add_asset_to_db, update_asset_in_db, delete_asset_from_db,
    generate_bulk_qr_pdf,
    get_combined_qr_label  # <--- Added correct import for the label generator
)

# --- HELPER: GET REGISTERED USERS (UPDATED TO POSTGRES) ---
def get_registered_users():
    """Fetches a list of all usernames from the database."""
    try:
        conn = get_db_connection() 
        cursor = conn.cursor()
        cursor.execute("SELECT username FROM users")
        users = [row[0] for row in cursor.fetchall()]
        conn.close()
        
        if "None" not in users:
            users.insert(0, "None")
        return users
    except Exception as e:
        print(f"Error fetching users: {e}")
        return ["None"]
    
def force_refresh():
    """Clears the data cache and forces the dashboard to instantly reload."""
    st.cache_data.clear()
    st.cache_resource.clear()
    time.sleep(1) # Gives the user 1 second to read the "Success!" message
    try:
        st.rerun()
    except AttributeError:
        st.experimental_rerun() # Fallback for older Streamlit versions

# --- CUSTOM GREEN CSS (PRESERVED) ---
st.markdown("""
    <style>
    :root { --primary-color: #126f20; }
    div.stButton > button:first-child { background-color: #126f20; color: white; border-radius: 6px; border: none; font-weight: bold; }
    div.stButton > button:hover { background-color: #126f20; color: white; }
    [data-testid="stExpander"] svg { fill: #126f20; }
    [data-testid="stIconMaterial"], .stTextInput svg, .stSelectbox svg, .stDateInput svg, .stMultiSelect svg { fill: #126f20 !important; color: #1B4D3E !important; }
    [data-testid="stMetricDelta"] svg { fill: #126f20 !important; }
    .stSpinner > div { border-top-color: #126f20 !important; }
    [data-testid="stMetricValue"] { color: #1B4D3E; }
    h1, h2, h3 { color: #1B4D3E; }
    .stTabs [data-baseweb="tab-list"] button[aria-selected="true"] { background-color: #F0FFF4; border-top: 2px solid #126f20; color: #2E8B57; }
    section[data-testid="stSidebar"] a, section[data-testid="stSidebar"] [data-testid="stIconMaterial"] { color: #2E8B57 !important; }
    div[data-testid="stStatusWidget"] { border: 1px solid #126f20 !important; border-radius: 10px !important; }
    div[data-testid="stNotification"] { background-color: #126f20 !important; color: white !important; border-radius: 10px !important; }
    div[data-testid="stNotification"] svg { fill: white !important; }
    button[kind="primary"] svg, button[kind="secondary"] svg { fill: white !important; color: white !important; }
    section[data-testid="stSidebar"] div[data-testid="stRadio"] label p { color: white !important; font-weight: bold; }
    </style>
""", unsafe_allow_html=True)

def local_css(file_name):
    try:
        with open(file_name) as f:
            st.markdown(f'<style>{f.read()}</style>', unsafe_allow_html=True)
    except FileNotFoundError: pass 

if os.path.exists("style.css"): local_css("style.css")

st.sidebar.image("logoo.png", use_container_width=True)
st.sidebar.divider()
is_readonly = st.session_state.user_role in ["Guest"]





# --- 3. INITIALIZE DATA ---
st.sidebar.title("Data Source")

try:
    df, current_file, _ = load_data()
    st.sidebar.success("Connected to PostgreSQL")
except Exception as e:
    st.error(f"Error loading data: {e}")
    st.stop()

def calculate_age(buy_date):
    try:
        buy_date = pd.to_datetime(buy_date)
        years = (datetime.now() - buy_date).days / 365.25
        return round(years, 1)
    except: return 0

if 'Purchase Date' in df.columns:
    df['Age (Years)'] = df['Purchase Date'].apply(calculate_age)
else:
    df['Age (Years)'] = 0

query_params = st.query_params
url_search = query_params.get("search", "")
COLS_TO_HIDE = ['Primary Column', 'Completeness Rank', 'Device Rank', 'device rank', 'completeness rank']

# --- SIDEBAR NAVIGATION ---
view_mode = st.sidebar.selectbox(
    "System View", 
    ["All", "IT Assets", "Furniture & Fixtures", "PPE", "Vehicles", "Office Supplies"], 
    key="view_mode_toggle"
)

# Define categories for specific views
furniture_cats = ["Office Chair", "Desk", "Meeting Table", "Cabinet", "Sofa", "Table"]
ppe_cats = ["Reflector Vest", "SAFETY SHOES", "Full Body Harness", "Safety Helmet", "Gloves"]
vehicle_cats = ["Utility Van", "Cargo Truck", "Motorcycle", "Company Car"]
supply_cats = ["Paper Shredder", "Cash Box", "Stationery", "Ink Cartridge", "Bond Paper"]

# --- DYNAMIC FILTERING LOGIC ---
if view_mode == "All":
    # Do nothing to the dataframe to show everything
    st.sidebar.info("Global View Active")
    
elif view_mode == "Furniture & Fixtures":
    df = df[df['Device'].isin(furniture_cats)].copy()
    st.sidebar.warning("Furniture Mode Active")
    
elif view_mode == "PPE":
    df = df[df['Device'].isin(ppe_cats)].copy()
    st.sidebar.warning("PPE Mode Active")
    
elif view_mode == "Vehicles":
    df = df[df['Device'].isin(vehicle_cats)].copy()
    st.sidebar.warning("Vehicles Mode Active")
    
elif view_mode == "Office Supplies":
    df = df[df['Device'].isin(supply_cats)].copy()
    st.sidebar.warning("Supplies Mode Active")
    
else:
    # IT ASSETS: Show everything that is NOT in the other lists
    all_non_it = furniture_cats + ppe_cats + vehicle_cats + supply_cats
    df = df[~df['Device'].isin(all_non_it)].copy()
    st.sidebar.success("IT Assets View Active")

# --- AUTHENTICATION & SIDEBAR TOOLS ---
if st.session_state.user_role == "Guest":
    st.sidebar.warning("Non-Admin Mode (Read-Only)")
else:
    st.sidebar.success(f"User: {st.session_state.username.upper()}")


# ... (rest of your app code) ...

# 2. THE SIDEBAR LOGOUT
if st.sidebar.button("Log Out", use_container_width=True, type="secondary"):
    # We call the function and give the user a 'success' toast 
    # so they know the session is closing.
    st.toast("Logging out... See you soon!", icon="🔒")
    time.sleep(1)
    logout()

st.sidebar.caption(f"Database: PostgreSQL (inventory_manager_db)")
st.sidebar.divider()
def add_notification(message, n_type="success"):
    current_user = st.session_state.get('username', 'Unknown')
    logic.add_notification(message, n_type, target_user=current_user)

# ==========================================
# MAIN DASHBOARD HEADER
# ==========================================
header = st.container()
with header:
    col_title, col_notif = st.columns([4, 1])
    
    with col_title:
        st.title("Wireless Link Asset Manager")
    
    with col_notif:
        st.markdown("<br>", unsafe_allow_html=True) 
        
        user_role = st.session_state.get('user_role', 'Guest')
        current_user = st.session_state.get('username', 'Unknown')
        
        is_admin = (user_role == 'Admin')
        is_head = (user_role == 'Head')
        is_readonly = (user_role == 'Guest')
        
        current_role = user_role
        
        notifs_df = logic.get_unread_notifications(current_user, current_role)
        notif_count = len(notifs_df)
        
        btn_label = f"Notifications ({notif_count})" if notif_count > 0 else "No Notifications"
        
        st.markdown("""
            <style>
            div[data-testid="stPopover"] button { background-color: #126f20 !important; border: 1px solid #126f20 !important; transition: all 0.3s ease !important; }
            div[data-testid="stPopover"] button p, div[data-testid="stPopover"] button span, div[data-testid="stPopover"] button div { color: #ffffff !important; font-weight: bold !important; }
            div[data-testid="stPopover"] button:hover { background-color: #0d5217 !important; border-color: #0d5217 !important; }
            </style>
        """, unsafe_allow_html=True)
        
        with st.popover(btn_label, use_container_width=True):
            st.markdown("<p style='color: #126f20; font-weight: bold; margin-bottom: 0;'>Recent Actions</p>", unsafe_allow_html=True)
            
            if notif_count == 0:
                st.info("You're all caught up! No recent actions.")
            else:
                st.markdown("<br>", unsafe_allow_html=True) 
                # Ensure columns are lowercase for reliable matching
                notifs_df.columns = [c.lower() for c in notifs_df.columns]
                
                for _, n in notifs_df.iterrows():
                    n_type = str(n.get('type', 'info')).lower()
                    msg = n.get('message', 'No message')
                    if n_type == 'success': st.success(msg)
                    elif n_type == 'error': st.error(msg)
                    elif n_type == 'warning': st.warning(msg)
                    else: st.info(msg)
                
                st.divider() 
                
                # --- CORRECTED NOTIFICATION BELL BLOCK ---
                if st.button("Clear All", type="primary", use_container_width=True, key="clear_notifs_btn"):
                    # Everything below must be INDENTED to stay inside the button
                    notifs_df.columns = [c.lower() for c in notifs_df.columns]
    
                    if 'notif_id' in notifs_df.columns:
                        # Filter out any lingering NULLs and convert to native Python integers
                        active_ids = [int(nid) for nid in notifs_df['notif_id'].tolist() if pd.notna(nid)]
                        
                        if active_ids:
                            logic.clear_specific_notifications(active_ids)
                            st.cache_data.clear()
                            st.toast("Notifications Cleared!")
                            time.sleep(0.5)
                            st.rerun()
                        else:
                            st.warning("No unread notifications found to clear.")
                    else:
                        st.error(f"Column 'notif_id' missing. Available: {list(notifs_df.columns)}")
                   

    
    m1, m2, m3, m4, m5, m6 = st.columns(6)
    
    m1.metric("Total Assets", len(df))
    m2.metric("Available", len(df[df['Status'].astype(str).str.contains('Available', case=False, na=False)]))
    m3.metric("Assigned", len(df[df['Status'].astype(str).str.contains('Assigned', case=False, na=False)]))
    m4.metric("Repair", len(df[df['Status'].astype(str).str.contains('Repair', case=False, na=False)]))
    
    total_val = df['Price'].sum() if not df.empty else 0.0
    m5.metric("Total Value", f"₱{total_val:,.2f}")
    
    today_ts = datetime.now()
    if 'Expiry Date' in df.columns:
        df['Expiry_DT'] = pd.to_datetime(df['Expiry Date'], errors='coerce')
        expiring_mask = (df['Expiry_DT'] <= (today_ts + pd.Timedelta(days=150))) & (df['Expiry_DT'].notna())
        expiring_count = len(df[expiring_mask])
    else:
        expiring_count = 0
    
    m6.metric("Expiring Soon", expiring_count, delta="Action Needed" if expiring_count > 0 else "All Good", delta_color="inverse")
    
    if m6.button("View List", key="view_exp_btn", help="Click to see expiring devices in Inventory", use_container_width=True):
        st.session_state['show_expiring_filter'] = True
        st.rerun()

    with st.expander("View Analytics"):
        analysis_choice = st.selectbox("Select Metric", ["Device Distribution", "Cost per Department", "Department Quantity", "Financial Depreciation"])
        
        if analysis_choice == "Device Distribution":
            st.bar_chart(df['Device'].value_counts(), horizontal=True, color="#126f20") 
        elif analysis_choice == "Cost per Department":
            dept_cost = df.groupby('Department')['Price'].sum()
            st.bar_chart(dept_cost, horizontal=True, color="#126f20")
        elif analysis_choice == "Department Quantity":
            st.bar_chart(df['Department'].value_counts(), horizontal=True, color="#126f20")
        
        # --- FEATURE 3: FINANCIAL DEPRECIATION ---
        elif analysis_choice == "Financial Depreciation":
            st.markdown("### Straight-Line Depreciation Estimate")
            st.caption("Calculates current asset value based on Purchase Date vs Expiry/Depreciation Date.")
            dep_df = df.dropna(subset=['Purchase Date', 'Expiry Date', 'Price']).copy()
            
            if not dep_df.empty:
                dep_df['Purchase_DT'] = pd.to_datetime(dep_df['Purchase Date'], errors='coerce')
                dep_df['Expiry_DT'] = pd.to_datetime(dep_df['Expiry Date'], errors='coerce')
                dep_df['Price'] = pd.to_numeric(dep_df['Price'], errors='coerce').fillna(0)
                
                today = pd.Timestamp(datetime.now())
                
                # Calculate total lifespan and days lived
                dep_df['Total_Days'] = (dep_df['Expiry_DT'] - dep_df['Purchase_DT']).dt.days
                dep_df['Days_Lived'] = (today - dep_df['Purchase_DT']).dt.days
                
                # Calculate Current Value (cannot drop below 0)
                def calc_value(row):
                    if row['Total_Days'] <= 0: return 0.0
                    if row['Days_Lived'] >= row['Total_Days']: return 0.0
                    if row['Days_Lived'] < 0: return row['Price']
                    ratio = 1 - (row['Days_Lived'] / row['Total_Days'])
                    return row['Price'] * ratio
                
                dep_df['Current_Value'] = dep_df.apply(calc_value, axis=1)
                
                c1, c2 = st.columns(2)
                c1.metric("Original Purchase Value", f"₱{dep_df['Price'].sum():,.2f}")
                c2.metric("Current Depreciated Value", f"₱{dep_df['Current_Value'].sum():,.2f}")
                
                st.dataframe(dep_df[['Asset Tag', 'Device', 'Purchase Date', 'Price', 'Current_Value']].style.format({"Price": "₱{:,.2f}", "Current_Value": "₱{:,.2f}"}), use_container_width=True, hide_index=True)
            else:
                st.info("Not enough dates/prices logged to calculate depreciation.")
        # ----------------------------------------
# --- TABS ---
if is_readonly:
    tab1, tab2, tab_inbox, tab_helpdesk, tab4, tab5, tab_req = st.tabs([
        "Inventory", "Action Center", "My Inbox", "IT Helpdesk", "User Lookup", "Bulk Labels", "Requisitions"
    ])
elif is_head:
    tab1, tab2, tab3, tab4, tab5, tab_helpdesk, tab7, tab_req = st.tabs([
        "Inventory", "Action Center", "➕ Registration", "User Lookup", "Bulk Labels", "IT Helpdesk", "Settings", "Requisitions"
    ])
elif is_admin:
    tab1, tab2, tab3, tab4, tab5, tab_helpdesk, tab6, tab7, tab_req = st.tabs([
        "Inventory", "Action Center", "➕ Registration", "User Lookup", "Bulk Labels", "IT Helpdesk", "User Manager", "Settings", "Requisitions"
    ])

# --- TAB 1: INVENTORY ---
with tab1:
    st.subheader("Asset Inventory")
    
    def clear_inventory_filters():
        st.session_state['show_expiring_filter'] = False
        st.session_state.main_search = ""
        st.query_params.clear()

    st.markdown("""
        <div style="background-color: #126f20; padding: 12px; border-radius: 8px 8px 0 0; margin-bottom: 0px;">
            <p style="color: white; font-weight: bold; margin: 0; font-size: 1.1rem;">Search & Filter </p>
        </div>
    """, unsafe_allow_html=True)
    
    with st.container(border=True):
        is_expiring_mode = st.session_state.get('show_expiring_filter', False)
        
        if is_expiring_mode:
            st.warning("⚠️ **EXPIRING FILTER ACTIVE:** Currently showing devices expiring within 5 months.")
            st.button("✖️ Clear Filter & Show All Data", type="primary", use_container_width=True, on_click=clear_inventory_filters)
            mask_exp = (pd.to_datetime(df['Expiry Date'], errors='coerce') <= (datetime.now() + pd.Timedelta(days=150)))
            display_df = df[mask_exp]
        else:
            col_search, col_dev, col_stat = st.columns([2, 1, 1])
            with col_search:
                search_term = st.text_input("Global Search", value=st.session_state.get('main_search', url_search), key="main_search", placeholder="Search by Tag, User, Serial, or Model...")
            with col_dev:
                unique_devs = sorted([x for x in df['Device'].unique() if pd.notna(x)]) if not df.empty else []
                filter_device = st.selectbox("Device Type", ["All"] + unique_devs)
            with col_stat:
                filter_status = st.selectbox("Status", ["All", "Available", "Assigned", "Repair", "Disposal"])

            display_df = df.copy()
            if filter_device != "All": display_df = display_df[display_df['Device'] == filter_device]
            if filter_status != "All": display_df = display_df[display_df['Status'].astype(str).str.contains(filter_status, case=False, na=False)]
            if search_term:
                target_cols = ['Asset Tag', 'Serial', 'Model / Brand', 'Employee Name', 'Department']
                valid_cols = [c for c in target_cols if c in display_df.columns]
                mask = display_df[valid_cols].astype(str).apply(lambda x: x.str.contains(search_term, case=False)).any(axis=1)
                display_df = display_df[mask]

    st.markdown(f"<p style='color: #126f20; font-weight: bold; margin-top: 10px; margin-bottom: 5px;'>Showing {len(display_df)} assets</p>", unsafe_allow_html=True)
    
    def highlight_status(val):
        status = str(val).strip().lower()
        if status == 'available': return 'background-color: #d4edda; color: #155724; font-weight: bold; border-radius: 4px; padding: 2px;' 
        elif status in ['assigned to', 'checked out', 'reassigned to', 'returned by', 'assigned']: return 'background-color: #cce5ff; color: #004085; font-weight: bold; border-radius: 4px; padding: 2px;' 
        elif status in ['for repair', 'broken', 'repair']: return 'background-color: #fff3cd; color: #856404; font-weight: bold; border-radius: 4px; padding: 2px;' 
        elif status in ['for disposal', 'lost/missing', 'sold', 'disposal']: return 'background-color: #f8d7da; color: #721c24; font-weight: bold; border-radius: 4px; padding: 2px;' 
        return ''
        
    def highlight_expiry(val):
        try:
            if pd.isna(val) or str(val).strip() == "": return ''
            exp_date = pd.to_datetime(val)
            days_left = (exp_date - datetime.now()).days
            if days_left < 30: return 'color: #D8000C; font-weight: bold; background-color: #FFD2D2;'
            elif days_left < 150: return 'color: #9F6000; font-weight: bold; background-color: #FEEFB3;'
        except: pass
        return ''

    if 'Price' in display_df.columns: display_df['Price'] = pd.to_numeric(display_df['Price'], errors='coerce').fillna(0.0)
    if 'VAT Ex' in display_df.columns: display_df['VAT Ex'] = pd.to_numeric(display_df['VAT Ex'], errors='coerce').fillna(0.0)
    display_df = display_df.fillna("N/A")

    styler = display_df.style.map(highlight_status, subset=['Status'])
    if 'Expiry Date' in display_df.columns: styler = styler.map(highlight_expiry, subset=['Expiry Date'])
    styled_df = styler.format({"Price": "₱{:,.2f}", "VAT Ex": "₱{:,.2f}"})
    
    st.dataframe(styled_df, use_container_width=True, hide_index=True, column_config={
        "Age (Years)": st.column_config.ProgressColumn("Device Age (0-4 Yrs)", format="%.1f Yrs", min_value=0, max_value=4, help="Green = New, Red = Old")
    })

# --- TAB 2: ACTION CENTER ---
with tab2:
    st.subheader("Action Center")

    def clear_scanner_session():
        st.session_state.action_lookup = ""
        st.session_state.active_tag = ""
        st.query_params.clear()

    if 'active_tag' not in st.session_state:
        st.session_state.active_tag = url_search

    st.markdown("""
        <div style="background-color: #126f20; padding: 12px; border-radius: 8px 8px 0 0; margin-bottom: 0px;">
            <p style="color: white; font-weight: bold; margin: 0; font-size: 1.1rem;">Asset Lookup & Scanner</p>
        </div>
    """, unsafe_allow_html=True)
    
    # --- FEATURE 5: BULK CHECKOUT TABS ---
    tab_single, tab_bulk = st.tabs(["Single Asset Lookup", "Bulk Reassignment"])
    
    with tab_single:
        with st.container(border=True):
            st.caption("Click the box below and use a barcode scanner, or manually type the Asset Tag.")
            col_input, col_clear = st.columns([4, 1])
            with col_input:
                lookup = st.text_input("Asset Tag", value=st.session_state.get('active_tag', ""), key="action_lookup", label_visibility="collapsed", placeholder="e.g. 00012 or scan QR code...")
            with col_clear:
                st.button("Clear", use_container_width=True, on_click=clear_scanner_session)
                
    with tab_bulk:
        st.markdown("### Bulk Scan & Reassign")
        st.caption("Scan multiple barcodes rapidly, or paste a list of Asset Tags (one per line).")
        # Change from st.text_area to st.text_input
        bulk_tags = st.text_input("Scan Tag Here:", placeholder="Tap to Scan...", key="mobile_scanner")
        
        if bulk_tags:
            tag_list = [t.strip() for t in bulk_tags.split('\n') if t.strip()]
            # Load unfiltered data so bulk lookup ignores the sidebar
            full_df, _, _ = load_data()
            bulk_match = full_df[full_df['Asset Tag'].astype(str).str.strip().isin(tag_list)]
            
            if not bulk_match.empty:
                st.success(f"Found {len(bulk_match)} assets.")
                st.dataframe(bulk_match[['Asset Tag', 'Device', 'Model / Brand', 'Status', 'Employee Name']], hide_index=True)
                
                if not is_readonly:
                    st.markdown("#### Assign All To:")
                    c_name, c_user = st.columns(2)
                    with c_name: new_bulk_emp = st.text_input("Employee Name (Real Name)", key="bulk_emp")
                    
                    user_list = get_registered_users()
                    with c_user: new_bulk_username = st.selectbox("System Username (For Inbox Routing)", options=user_list, key="bulk_user")

                    # --- ADDED: Digital Signatures for Bulk Processing ---
                    st.markdown("#### Bulk Handover Authorization")
                    st.info("These signatures will be applied to the Handover PDF of EVERY scanned item.")
                    it_sig_col, em_sig_col = st.columns(2)
                    with it_sig_col: bulk_it_can = st_canvas(height=80, key="bulk_it_sig", background_color="#F0FFF4", stroke_width=2, drawing_mode="freedraw")
                    with em_sig_col: bulk_em_can = st_canvas(height=80, key="bulk_em_sig", background_color="#F0FFF4", stroke_width=2, drawing_mode="freedraw")

                    if st.button("Authorize & Bulk Assign Assets", type="primary", use_container_width=True):
                        if not new_bulk_emp or new_bulk_username == "None":
                            st.error("Please provide both the Employee Name and select a System Username.")
                        else:
                            # 1. Create an empty list to hold the generated PDFs for the Admin
                            generated_pdfs = []
                            
                            with st.status(f"Processing Handover for {len(bulk_match)} assets...", expanded=True) as s:
                                editor = st.session_state.get('username', 'Admin')
                                safe_username = str(new_bulk_username).strip().replace(" ", "_")
                                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                                
                                # Loop through every scanned item
                                for index, row in bulk_match.iterrows():
                                    atag = row['Asset Tag']
                                    st.write(f"Generating documents for {atag}...")
                                    
                                    # AUDIT TRAIL & DB UPDATE
                                    current_h = str(row.get('History', ''))
                                    if current_h.lower() == 'nan' or current_h == 'None': current_h = ""
                                    new_h = f"[{datetime.now().strftime('%Y-%m-%d %H:%M')}] BULK HANDOVER by {editor} to {new_bulk_emp} ({new_bulk_username})\n{current_h}".strip()
                                    
                                    update_asset_in_db(atag, {
                                        'status': 'Assigned To', 
                                        'employee_name': new_bulk_emp,
                                        'employee_email': new_bulk_username,
                                        'history': new_h
                                    })
                                    
                                    # PDF GENERATION
                                    pdf_bytes = generate_pdf(row, get_canvas_image(bulk_it_can), get_canvas_image(bulk_em_can))
                                    os.makedirs("handover_docs", exist_ok=True) 
                                    # Change this line inside your bulk loop:
                                    file_path = f"handover_docs/{new_bulk_username}_{atag}.pdf" # Simple naming for better matching
                                    
                                    with open(file_path, "wb") as f:
                                        f.write(bytes(pdf_bytes))
                                        
                                    # 2. Save the PDF to our temporary list
                                    generated_pdfs.append({"tag": atag, "bytes": pdf_bytes})
                                        
                                s.update(label="Bulk Handover Complete!", state="complete")
                                
                                # NOTIFICATIONS
                                try: logic.add_notification(f"You received {len(bulk_match)} new assets via Bulk Handover. Check your inbox.", "info", target_user=new_bulk_username)
                                except Exception: pass
                                add_notification(f"Bulk reassignment of {len(bulk_match)} items to {new_bulk_emp} complete.", "success")
                                
                                st.success(f"All {len(bulk_match)} PDFs successfully routed to {new_bulk_username}'s account inbox.")
                                
                                # --- ADDED: Download Buttons for Admin Copies ---
                                st.markdown("#### Download Admin Copies")
                                # We put them in columns so it looks neat instead of a long vertical list
                                cols = st.columns(3) 
                                for i, pdf in enumerate(generated_pdfs):
                                    with cols[i % 3]:
                                        st.download_button(
                                            label=f"PDF: {pdf['tag']}", 
                                            data=bytes(pdf['bytes']), 
                                            file_name=f"Handover_{pdf['tag']}_BULK.pdf", 
                                            mime="application/pdf",
                                            key=f"dl_bulk_{pdf['tag']}_{timestamp}",
                                            use_container_width=True
                                        )
                                # Notice we REMOVED st.rerun() here so the buttons stay on screen!
    # ----------------------------------------

    if lookup:
        # Load unfiltered data so single lookup ignores the sidebar
        full_df, _, _ = load_data()
        match = full_df[full_df['Asset Tag'].astype(str).str.strip() == str(lookup).strip()]
        if not match.empty:
            row = match.iloc[0]
            atag = row['Asset Tag']
            
            is_furniture = row.get('Device') in furniture_cats
            lbl_serial = "Location / Room" if is_furniture else "Serial Number"
            lbl_model = "Description / Material" if is_furniture else "Model / Brand"
            
            # --- ADDED: Separate specific labels for PPE, Vehicles, and Office Supplies ---
            device_type = str(row.get('Device', ''))
            if device_type in ["Vehicle", "Motorcycle", "Utility Van", "Cargo Truck", "Company Car"]:
                lbl_serial = "Plate Number / Engine No."
                lbl_model = "Make / Model / Color"
            elif device_type in ["PPE", "Safety Helmet", "Reflector Vest", "SAFETY SHOES", "Full Body Harness", "Gloves"]:
                lbl_serial = "Batch Number / ID"
                lbl_model = "PPE Specification"
            elif device_type in ["Office Supplies", "Stationery", "Paper Shredder", "Cash Box", "Ink Cartridge", "Bond Paper"]:
                lbl_serial = "Storage Location"
                lbl_model = "Item Description"
            # ------------------------------------------------------------------------------

            col_act, col_spacer, col_hist = st.columns([1.2, 0.1, 1])
            with col_act:
                if is_readonly: st.warning("**Read-Only Mode:** You cannot modify asset details.")
                with st.expander("QR Label & Details", expanded=True):
                    current_ip = get_local_ip()
                    qr_link = f"http://{current_ip}:8501/?search={atag}"
                    qr_img_bytes = get_qr_code(qr_link)
                    
                    # --- UPDATED LABEL LOGIC ---
                    labeled_qr = get_combined_qr_label(qr_img_bytes, str(atag), str(row.get('Serial', 'N/A')), str(row.get('Model / Brand', 'N/A')), device_type=str(row.get('Device')))
                    
                    q1, q2 = st.columns([1, 1.5])
                    with q1: 
                        st.image(qr_img_bytes, use_container_width=True, caption="Scan for Details")
                        st.download_button("Download Labeled QR", data=bytes(labeled_qr), file_name=f"QR_{atag}.pdf", mime="application/pdf", use_container_width=True)
                    with q2:
                        emp_name = row.get('Employee Name', 'None')
                        emp_display = "No Current User" if not str(emp_name).strip() or emp_name == "None" else emp_name
                        
                        table_html = f"""
                        <style>
                            .info-table {{ width: 100%; border-collapse: collapse; font-family: sans-serif; margin-bottom: 10px; }}
                            .info-table th {{ background-color: #126f20; color: white; padding: 8px; text-align: left; font-weight: 600; border: 1px solid #126f20; }}
                            .info-table td {{ padding: 8px; border: 1px solid #e0e0e0; color: #333; background-color: white; }}
                            .info-table tr:nth-child(even) td {{ background-color: #f0fff4; }}
                        </style>
                        <table class="info-table">
                            <tr><th colspan="2">Asset Information</th></tr>
                            <tr><td width="40%"><b>Asset Tag</b></td><td>{atag}</td></tr>
                            <tr><td><b>Device Type</b></td><td>{row.get('Device', 'N/A')}</td></tr>
                            <tr><td><b>{lbl_model}</b></td><td>{row.get('Model / Brand', 'N/A')}</td></tr>
                            <tr><td><b>{lbl_serial}</b></td><td>{row.get('Serial', 'N/A')}</td></tr>
                            <tr><td><b>Department</b></td><td>{row.get('Department', 'N/A')}</td></tr>
                            <tr><td><b>Total Price</b></td><td>₱{row.get('Price', 0):,.2f}</td></tr>
                            <tr><td><b>VAT Ex Price</b></td><td>₱{row.get('VAT Ex', 0):,.2f}</td></tr>
                            <tr><td><b>Expiry Date</b></td><td>{row.get('Expiry Date', 'N/A')}</td></tr>
                            <tr><td><b>Current User</b></td><td>{emp_display}</td></tr>
                            <tr><td><b>Status</b></td><td>{row.get('Status', 'N/A')}</td></tr>
                        </table>
                        """
                        st.markdown(table_html, unsafe_allow_html=True)
                
                st.markdown("### Digital Archive")
                doc_path = logic.get_attachment(atag)
                if doc_path:
                    with open(doc_path, "rb") as f:
                        st.download_button(label="Download Digital Receipt / Invoice", data=f, file_name=os.path.basename(doc_path), use_container_width=True, key=f"dl_{atag}")
                else:
                    st.info("No digital receipt attached.")
                    if not is_readonly:
                        new_doc = st.file_uploader("Upload Missing Receipt", type=["pdf", "jpg", "png"], key=f"up_{atag}")
                        if new_doc:
                            if st.button("Save to Digital Archive", use_container_width=True):
                                logic.save_attachment(new_doc, atag)
                                st.success("Document Archived!"); time.sleep(1); st.rerun()

                st.markdown("### Update Asset Details")
                with st.container(border=True):
                    n_serial = st.text_input(lbl_serial, value=str(row.get('Serial', '')), disabled=is_readonly)
                    n_model = st.text_input(lbl_model, value=str(row.get('Model / Brand', '')), disabled=is_readonly)
                    
                    dept_options = ["IT", "HR", "Channel Sales", "Operations", "Sales", "Accounting", "Unassigned"]
                    try: 
                        curr_dept_val = str(row.get('Department', 'Unassigned'))
                        d_idx = dept_options.index(curr_dept_val) if curr_dept_val in dept_options else 6
                    except: d_idx = 6
                    n_dept = st.selectbox("Update Department", dept_options, index=d_idx, disabled=is_readonly)
                    c_p1, c_p2 = st.columns(2)
                    with c_p1: n_price = st.number_input("Total Price (VAT Inc) ₱", value=float(row.get('Price', 0.0)), step=100.0, disabled=is_readonly)
                    with c_p2: n_vatex = st.number_input("VAT Exclusive Price ₱", value=float(row.get('VAT Ex', 0.0)), step=100.0, disabled=is_readonly)
                    c_d1, c_d2 = st.columns(2)
                    with c_d1: n_pdate = st.date_input("Purchase Date", value=pd.to_datetime(row.get('Purchase Date', datetime.now())), disabled=is_readonly, key=f"pd_{atag}")
                    with c_d2: n_expiry = st.date_input("Expiry Date", value=pd.to_datetime(row.get('Expiry Date', datetime.now())), disabled=is_readonly, key=f"ed_{atag}")
                
                if st.button("Update Details", use_container_width=True, disabled=is_readonly):
                    with st.status("Updating Asset Record...", expanded=False) as s:
                        current_h = str(row.get('History', ''))
                        if current_h.lower() == 'nan' or current_h == 'None': current_h = ""
                        
                        editor = st.session_state.get('username', 'Admin')
                        new_h = f"[{datetime.now().strftime('%Y-%m-%d %H:%M')}] EDIT by {editor}: Details Updated\n{current_h}".strip()
                        
                        updates = {
                            'serial': n_serial, 'model_brand': n_model, 'department': n_dept, 
                            'price': n_price, 'vat_ex': n_vatex, 
                            'purchase_date': n_pdate.strftime('%Y-%m-%d'), 
                            'expiry_date': n_expiry.strftime('%Y-%m-%d'), 
                            'history': new_h
                        }
                        if update_asset_in_db(atag, updates): s.update(label="Record Updated Successfully", state="complete") 
                        
                        add_notification(f"Asset {atag} details were updated.", "info")
                        time.sleep(1); st.rerun()

                st.markdown("### Update Status & Assignment")
                with st.container(border=True):
                    status_options = ["Available", "Assigned To", "Reassigned To", "For Repair", "For Disposal", "Returned By"]
                    curr_stat = str(row.get('Status', 'Available'))
                    try: s_idx = next(i for i, s in enumerate(status_options) if s.lower() in curr_stat.lower())
                    except: s_idx = 0
                    n_status = st.selectbox("Update Status", status_options, index=s_idx, disabled=is_readonly)
                    
                    n_emp = st.text_input("Employee Name (Real Name)", value=str(row.get('Employee Name', '')), disabled=is_readonly)
                    
                    user_list = get_registered_users()
                    curr_username = str(row.get('Employee Email', 'None'))
                    
                    if curr_username and curr_username not in user_list and curr_username.lower() != 'nan':
                        user_list.append(curr_username)
                    
                    try: user_idx = user_list.index(curr_username)
                    except ValueError: user_idx = 0
                    
                    n_username = st.selectbox("System Username (For Inbox Routing)", options=user_list, index=user_idx, disabled=is_readonly)
                
                if n_status == "For Repair":
                    issue = st.text_input("Issue", disabled=is_readonly); cost = st.number_input("Cost (₱)", disabled=is_readonly)
                    if st.button("Log Repair", use_container_width=True, disabled=is_readonly):
                        with st.status("Logging Maintenance...", expanded=False) as s:
                            current_m = str(row.get('Maintenance Log', ''))
                            if current_m.lower() == 'nan': current_m = ""
                            editor = st.session_state.get('username', 'Admin')
                            new_m = f"[{datetime.now().strftime('%Y-%m-%d %H:%M')}] REPAIR by {editor}: {issue} (₱{cost})\n{current_m}".strip()
                            if update_asset_in_db(atag, {'status': "For Repair", 'maintenance_log': new_m}):
                                s.update(label="Repair Logged", state="complete") 
                                add_notification(f"Asset {atag} flagged for Repair: {issue}.", "warning")
                                try: logic.add_notification(f"Asset {atag} flagged for Repair: {issue}", "warning", target_role="Admin")
                                except Exception: pass
                                time.sleep(1); st.rerun()
                
                else:
                    st.info("Handover Authorization")
                    it_sig_col, em_sig_col = st.columns(2)
                    with it_sig_col: it_can = st_canvas(height=80, key="it_sig", background_color="#F0FFF4", stroke_width=2, drawing_mode="freedraw" if not is_readonly else "transform")
                    with em_sig_col: em_can = st_canvas(height=80, key="em_sig", background_color="#F0FFF4", stroke_width=2, drawing_mode="freedraw" if not is_readonly else "transform")
                    
                    c_save, c_pdf = st.columns(2)
                    if c_save.button("Save Changes Only", use_container_width=True, disabled=is_readonly):
                        with st.status("Saving status changes...", expanded=False) as s:
                            current_h = str(row.get('History', ''))
                            if current_h.lower() == 'nan' or current_h == 'None': current_h = ""
                            editor = st.session_state.get('username', 'Admin')
                            new_h = f"[{datetime.now().strftime('%Y-%m-%d %H:%M')}] STATUS CHANGE by {editor}: {n_status} | User: {n_emp} ({n_username})\n{current_h}".strip()
                            
                            if update_asset_in_db(atag, {'status': n_status, 'employee_name': n_emp, 'employee_email': n_username, 'history': new_h}):
                                s.update(label="Status Saved", state="complete"); time.sleep(1); st.rerun()

                    if c_pdf.button("Generate & Handover", type="primary", use_container_width=True, disabled=is_readonly):
                        with st.status("Initiating Handover Protocol", expanded=False) as s:
                            current_h = str(row.get('History', ''))
                            if current_h.lower() == 'nan': current_h = ""
                            editor = st.session_state.get('username', 'Admin')
                            new_h = f"[{datetime.now().strftime('%Y-%m-%d %H:%M')}] HANDOVER by {editor} to {n_emp} ({n_username})\n{current_h}".strip()
                            
                            update_asset_in_db(atag, {'status': n_status, 'employee_name': n_emp, 'employee_email': n_username, 'history': new_h})
                            pdf_bytes = generate_pdf(row, get_canvas_image(it_can), get_canvas_image(em_can))
                            
                            os.makedirs("handover_docs", exist_ok=True) 
                            safe_username = str(n_username).strip().replace(" ", "_")
                            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                            file_path = f"handover_docs/{safe_username}_{atag}_{timestamp}.pdf"
                            
                            with open(file_path, "wb") as f:
                                f.write(bytes(pdf_bytes))
                                
                            s.update(label="Handover Saved to System Inbox", state="complete")
                            st.success(f"PDF successfully routed to {n_username}'s account.")
                            add_notification(f"Asset {atag} was assigned to {n_emp}.", "success")
                            try:
                                try: logic.add_notification(f"Asset {atag} has been officially assigned to you.", "info", target_user=n_username)
                                except Exception: pass
                            except Exception: pass
                            
                            st.download_button("Download Admin Copy", data=bytes(pdf_bytes), file_name=f"Handover_{atag}.pdf", use_container_width=True)

                with st.expander("Delete Asset Permanently"):
                    confirm_delete = st.checkbox(f"I confirm I want to delete Asset {lookup} forever.", key=f"del_{lookup}")
                    if st.button("Permanently Delete Entry", type="primary", use_container_width=True, disabled=not confirm_delete or is_readonly):
                        if delete_asset_from_db(atag): st.success("Asset Deleted") 
                        add_notification(f"Asset {atag} was permanently deleted from the database.", "error")
                        time.sleep(1); st.rerun()
            with col_hist:
                st.markdown("### Device History")
                tab_maint, tab_audit = st.tabs(["Maintenance Logs", "Status Audit Trail"])
                with tab_maint: 
                    m_log = str(row.get('Maintenance Log', 'No repairs'))
                    if m_log.lower() == 'nan' or m_log == 'None': m_log = "No repairs"
                    st.text_area("Maintenance Logs", value=m_log, height=400, disabled=True, label_visibility="collapsed", key=f"ml_{atag}_{time.time()}")
                with tab_audit: 
                    h_log = str(row.get('History', 'No history'))
                    if h_log.lower() == 'nan' or h_log == 'None': h_log = "No history"
   
                    st.text_area("Status Audit Trail", value=h_log, height=400, disabled=True, label_visibility="collapsed", key=f"ha_{atag}_{time.time()}")
# --- TAB 3: REGISTRATION ---
if not is_readonly:
    with tab3:
        st.subheader("Asset Registration")
        st.markdown(f"""
            <style>
                input, select, textarea {{ border-color: #126f20 !important; }}
                div[data-testid="stRadio"] label p {{ color: #126f20; font-weight: bold; }}
                div[data-testid="stForm"] button {{ background-color: #126f20 !important; color: white !important; border: 1px solid #126f20 !important; font-weight: bold !important; height: 3em !important; }}
                div[data-testid="stForm"] button:hover {{ background-color: #0d5217 !important; border-color: #0d5217 !important; }}
            </style>
        """, unsafe_allow_html=True)

        st.markdown(f"""
            <div style="background-color: #126f20; padding: 12px; border-radius: 8px 8px 0 0; margin-bottom: 0px;">
                <p style="color: white; font-weight: bold; margin: 0; font-size: 1.1rem;">New Asset Entry</p>
            </div>
        """, unsafe_allow_html=True)

        with st.container(border=True):
            # Using a selectbox keeps the UI clean now that we have 5 distinct asset classes
            asset_class = st.selectbox("Asset Class", ["IT Asset", "Furniture & Fixtures", "PPE", "Vehicles", "Office Supplies"])
            
            # --- NEW CATEGORY DEFINITIONS FOR REGISTRATION ---
            if asset_class == "IT Asset":
                cat_options = ["Laptop", "Desktop", "Cellphone", "Monitor", "Printer", "Other"]
                label_serial, label_model, placeholder_model = "Serial Number", "Model / Brand Name", "e.g. MacBook Pro M3"
                add_years = 3
            elif asset_class == "Furniture & Fixtures":
                cat_options = ["Office Chair", "Desk", "Meeting Table", "Cabinet", "Whiteboard", "Sofa", "Appliance", "Table"]
                label_serial, label_model, placeholder_model = "Location / Room (Stores in Serial Col)", "Description / Material", "e.g. Ergonomic Mesh or Oak Wood"
                add_years = 5
            elif asset_class == "PPE":
                cat_options = ["Safety Helmet", "Reflector Vest", "SAFETY SHOES", "Full Body Harness", "Gloves", "PPE"]
                label_serial, label_model, placeholder_model = "Batch Number / ID (Stores in Serial Col)", "PPE Specification", "e.g. Class G Hard Hat"
                add_years = 2
            elif asset_class == "Vehicles":
                cat_options = ["Utility Van", "Cargo Truck", "Motorcycle", "Company Car", "Vehicle"]
                label_serial, label_model, placeholder_model = "Plate Number / Engine No. (Stores in Serial Col)", "Make / Model / Color", "e.g. Toyota Hilux White"
                add_years = 10
            elif asset_class == "Office Supplies":
                cat_options = ["Paper Shredder", "Cash Box", "Stationery", "Ink Cartridge", "Bond Paper", "Office Supplies"]
                label_serial, label_model, placeholder_model = "Storage Location (Stores in Serial Col)", "Item Description", "e.g. Supply Closet B"
                add_years = 1

            reg_mode = st.radio("Select Input Mode", ["Single Entry", "Bulk Excel Import"], horizontal=True)
            st.divider()
            
            if reg_mode == "Single Entry":
                suggested_tag = generate_next_asset_tag()
                
                with st.form("add_new_asset_form", clear_on_submit=True):
                    st.markdown(f"#### {asset_class} Specifications")
                    c1, c2 = st.columns(2)
                    with c1:
                        atag_reg = st.text_input("Asset Tag *", value=suggested_tag) 
                        model_name = st.text_input(label_model, placeholder=placeholder_model)
                        reg_price = st.number_input("Purchase Price (VAT Inc) ₱", min_value=0.0, step=100.0)
                        reg_vatex = st.number_input("VAT Exclusive Price ₱", min_value=0.0, step=100.0)
                        
                        # ---> THE MISSING QUANTITY BOX HAS BEEN ADDED HERE <---
                        if asset_class == "Office Supplies":
                            reg_qty = st.number_input("Quantity Received", min_value=1, value=1)
                        else:
                            reg_qty = 1 
                            
                    with c2:
                        dev_cat = st.selectbox("Category", cat_options)
                        serial_num = st.text_input(label_serial)
                        reg_pdate = st.date_input("Purchase Date", value=datetime.now())
                        # Updated to use the dynamic add_years variable we set above
                        reg_expiry = st.date_input("Expiry / Depreciate Date", value=reg_pdate.replace(year=reg_pdate.year + add_years))
                        
                    st.markdown("#### Documentation")
                    uploaded_doc = st.file_uploader("Attach Invoice/Receipt (PDF/JPG)", type=["pdf", "jpg", "png"])
                    submit_reg = st.form_submit_button(f"Register New {asset_class}", use_container_width=True)
                    
                    if submit_reg:
                        with st.status("Building Asset Record...", expanded=False) as s:
                            creator = st.session_state.get('username', 'Admin')
                            now_str = datetime.now().strftime('%Y-%m-%d %H:%M')
                            final_model = model_name if model_name else "Generic"
                            final_serial = serial_num if serial_num else "Unassigned"
                            
                            data = {
                                'Asset Tag': atag_reg, 'Device': dev_cat, 'Model / Brand': final_model, 'Serial': final_serial,
                                'Price': reg_price, 'VAT Ex': reg_vatex, 'Purchase Date': reg_pdate.strftime('%Y-%m-%d'), 
                                'Expiry Date': reg_expiry.strftime('%Y-%m-%d'), 'Status': 'Available', 
                                'History': f"[{now_str}] REGISTERED ({asset_class}) by {creator}",
                                'Created Date': now_str, 'Modified Date': now_str,
                                'quantity': reg_qty 
                            }
                            
                            # Catch the result of the save attempt
                            save_successful = add_asset_to_db(data)
                            
                            if save_successful:
                                if uploaded_doc: logic.save_attachment(uploaded_doc, atag_reg)
                                s.update(label="Registered Successfully!", state="complete")
                                add_notification(f"Registered new {asset_class}: {atag_reg}.", "success")
                                time.sleep(1); st.rerun()
                            else:
                                # ---> NEW: Stops the infinite loading and shows the error!
                                s.update(label="Registration Failed!", state="error")
                                st.error("Database Error: Could not save the asset. Check your VS Code terminal to see if the 'quantity' column is missing from PostgreSQL.")
            
            else:
                st.markdown("#### Bulk Import via Excel")
                uploaded_file = st.file_uploader("Choose Excel File", type="xlsx")
                st.info("Note: For non-IT items, put the Plate/Batch/Location in the 'Serial' column of your Excel.")
                
                if uploaded_file and st.button("Import Assets to Database", use_container_width=True):
                    try:
                        bulk_df = pd.read_excel(uploaded_file)
                        required_cols = ['Device', 'Model', 'Serial', 'Price', 'Date', 'Expiry Date']
                        
                        if not all(col in bulk_df.columns for col in required_cols):
                            st.error(f"Excel is missing columns. Needs: {required_cols}")
                        else:
                            success_count = 0
                            with st.status("Processing Excel Data...", expanded=True) as s:
                                for index, row in bulk_df.iterrows():
                                    new_tag = generate_next_asset_tag() 
                                    now_str = datetime.now().strftime('%Y-%m-%d %H:%M')
                                    
                                    data = {
                                        'Asset Tag': new_tag, 'Device': row['Device'], 'Model / Brand': row['Model'],
                                        'Serial': row['Serial'], 'Price': row['Price'], 
                                        'Purchase Date': pd.to_datetime(row['Date']).strftime('%Y-%m-%d'),
                                        'Expiry Date': pd.to_datetime(row['Expiry Date']).strftime('%Y-%m-%d'),
                                        'Status': 'Available', 'History': f"[{now_str}] BULK IMPORT",
                                        'Created Date': now_str, 'Modified Date': now_str,
                                        'quantity': 1 # ---> EXCEL BULK ASSUMES 1 PER ROW
                                    }
                                    if add_asset_to_db(data): success_count += 1
                                s.update(label=f"Successfully Imported {success_count} Assets!", state="complete")
                                add_notification(f"Bulk Import Complete: {success_count} new assets added.", "success") 
                                time.sleep(1.5); st.rerun()
                    except Exception as e:
                        st.error(f"Import Failed: {e}")

# --- TAB 4: OFFBOARDING & RETURNS ---
with tab4:
    st.subheader("Asset Offboarding & Returns")
    st.markdown(f"""
        <style>
        div[data-testid="stDownloadButton"] button, div[data-testid="stButton"] button {{ background-color: #126f20 !important; color: white !important; border: none !important; font-weight: bold !important; }}
        div[data-testid="stDownloadButton"] button:hover, div[data-testid="stButton"] button:hover {{ background-color: #0d5217 !important; }}
        .stTextInput input {{ border-color: #126f20 !important; }}
        </style>
    """, unsafe_allow_html=True)

    st.markdown(f"""
        <div style="background-color: #126f20; padding: 12px; border-radius: 8px 8px 0 0; margin-bottom: 0px;">
            <p style="color: white; font-weight: bold; margin: 0; font-size: 1.1rem;">Employee Clearance Lookup</p>
        </div>
    """, unsafe_allow_html=True)

    with st.container(border=True):
        st.caption("Enter the employee's name or system username to see all assets currently assigned to them across ALL categories.")
        u_search = st.text_input("Search Employee Name or Username", key="offboarding_search", label_visibility="collapsed", placeholder="e.g. Juan Dela Cruz...")
    
    if 'last_search' not in st.session_state or st.session_state.last_search != u_search:
        st.session_state.last_search = u_search
        if 'clearance_pdf' in st.session_state: del st.session_state['clearance_pdf']

    if u_search:
        # --- THE FIX: Load UNFILTERED data here to bypass sidebar filters ---
        full_df, _, _ = load_data() 
        
        # We use full_df instead of the filtered df
        mask = full_df['Employee Name'].astype(str).str.contains(u_search, case=False, na=False) | \
               full_df['Employee Email'].astype(str).str.contains(u_search, case=False, na=False)
        results = full_df[mask]
        
        if 'clearance_pdf' in st.session_state:
            st.success(f"Return Processed for {u_search}!")
            st.download_button(label="Download Official Return Receipt (PDF)", data=bytes(st.session_state['clearance_pdf']), file_name=f"Return_Receipt_{u_search}.pdf", use_container_width=True, type="primary")
            
        elif not results.empty:
            st.markdown(f"<p style='color: #126f20; font-weight: bold; font-size: 1.2rem; margin-top: 15px;'>Assets assigned to: {u_search}</p>", unsafe_allow_html=True)
            st.warning("Select the specific items to be surrendered today by checking the boxes below:")
            
            desired_cols = ['Asset Tag', 'Device', 'Model / Brand', 'Status']
            safe_cols = [c for c in desired_cols if c in results.columns]
            
            edit_df = results[safe_cols].copy()
            edit_df.insert(0, 'Return Item', True) 
            
            table_lock = True if is_readonly else safe_cols
            edited_df = st.data_editor(edit_df, hide_index=True, use_container_width=True, disabled=table_lock)
            
            selected_tags = edited_df[edited_df['Return Item'] == True]['Asset Tag'].tolist()
            tag_col = 'Asset Tag' if 'Asset Tag' in results.columns else results.columns[0]
            items_to_return = results[results[tag_col].isin(selected_tags)]
            
            if is_readonly:
                if not items_to_return.empty: st.info("Guest Mode: You can view assigned assets, but you do not have permission to process returns.")
            else:
                if not items_to_return.empty:
                    st.markdown("#### Employee Signature")
                    st.caption("Please sign below to authorize the return of the selected assets.")
                    
                    with st.container(border=True):
                        off_canvas = st_canvas(fill_color="rgba(255, 255, 255, 0)", stroke_width=3, stroke_color="#000", background_color="#F0FFF4", height=150, key="off_canv")
                    
                    if st.checkbox(f"Verified {len(items_to_return)} item(s)."):
                        if st.button("Process Selected Returns", type="primary", use_container_width=True):
                            with st.status("Archiving Data & Clearing Inbox...", expanded=False) as s:
                                folder_path = "handover_docs"
                                for _, r in items_to_return.iterrows(): 
                                    atag = r['Asset Tag']
                                    now_str = datetime.now().strftime('%Y-%m-%d %H:%M')
                                    
                                    updates = {
                                        'status': 'Available', 'employee_name': 'None', 'employee_email': 'None', 
                                        'history': f"[{now_str}] Surrendered/Returned\n" + str(r.get('History', ''))
                                    }
                                    update_asset_in_db(atag, updates)
                                    
                                    # Clear related handover files from the server
                                    if os.path.exists(folder_path):
                                        for file_name in os.listdir(folder_path):
                                            if atag in file_name:
                                                try: os.remove(os.path.join(folder_path, file_name))
                                                except Exception: pass 
                                                
                                pdf_bytes = generate_offboarding_pdf(u_search.upper(), items_to_return, get_canvas_image(off_canvas))
                                st.session_state['clearance_pdf'] = pdf_bytes
                                s.update(label="Receipt Generated & Database Updated!", state="complete")
                                add_notification(f"Successfully processed {len(items_to_return)} return(s) for {u_search}.", "success") 
                                time.sleep(1); st.rerun() 
                else: st.info("Please check at least one item to process a return.")
        else: st.info("No assigned assets found for this user.")
# --- TAB 5: BULK QR LABEL GENERATOR ---
with tab5:
    st.subheader("Bulk QR Label Generator")
    st.markdown(f"""
        <style>
        .stSelectbox div[data-baseweb="select"] {{ border-color: #126f20 !important; }}
        div[data-testid="stRadio"] label p {{ color: #126f20; font-weight: bold; }}
        div.stButton > button:first-child {{ background-color: #126f20 !important; color: white !important; border: none !important; }}
        div.stButton > button:hover {{ background-color: #0d5217 !important; }}
        </style>
    """, unsafe_allow_html=True)

    st.markdown(f"""
        <div style="background-color: #126f20; padding: 12px; border-radius: 8px 8px 0 0; margin-bottom: 0px;">
            <p style="color: white; font-weight: bold; margin: 0; font-size: 1.1rem;">Label Filtering & Selection</p>
        </div>
    """, unsafe_allow_html=True)

    with st.container(border=True):
        filter_mode = st.radio("Choose Selection Method", ["Manual Pick", "By Device Category", "By Department", "New Assets (Today)"], horizontal=True)
        st.divider()
        selected_assets = pd.DataFrame()

        if filter_mode == "Manual Pick":
            asset_list = df['Asset Tag'].unique().tolist()
            selected_tags = st.multiselect("Select Asset Tags to Print", asset_list)
            if selected_tags: selected_assets = df[df['Asset Tag'].isin(selected_tags)]

        elif filter_mode == "By Device Category":
            dev_types = sorted(df['Device'].unique().tolist())
            selected_dev = st.selectbox("Select Category to Print", dev_types)
            selected_assets = df[df['Device'] == selected_dev]

        elif filter_mode == "By Department":
            depts = sorted(df['Department'].unique().tolist())
            selected_dept = st.selectbox("Select Department to Print", depts)
            selected_assets = df[df['Department'] == selected_dept]

        elif filter_mode == "New Assets (Today)":
            today_date = datetime.now().date()
            target_col = 'Created Date' if 'Created Date' in df.columns else 'Purchase Date'
            df_copy = df.copy()
            df_copy['temp_date_filter'] = pd.to_datetime(df_copy[target_col], errors='coerce').dt.date
            selected_assets = df_copy[df_copy['temp_date_filter'] == today_date]
            
            if selected_assets.empty:
                df_copy['temp_purchase_filter'] = pd.to_datetime(df_copy['Purchase Date'], errors='coerce').dt.date
                selected_assets = df_copy[df_copy['temp_purchase_filter'] == today_date]

            if selected_assets.empty: st.warning(f"No assets found for today ({today_date}).")
            else: st.success(f"Found {len(selected_assets)} assets for today.")

    if not selected_assets.empty:
        st.markdown(f"<p style='color: #126f20; font-weight: bold; margin-top: 15px;'>Preview: {len(selected_assets)} Labels Ready</p>", unsafe_allow_html=True)
        st.dataframe(selected_assets[['Asset Tag', 'Device', 'Model / Brand', 'Department']], use_container_width=True, hide_index=True)

        if st.button("Generate PDF Label Sheet", type="primary", use_container_width=True):
            with st.status("Preparing Label Grid (3x7)...", expanded=False) as s:
                try:
                    bulk_pdf = generate_bulk_qr_pdf(selected_assets)
                    s.update(label="PDF Label Sheet Ready!", state="complete")
                    st.download_button(label="Download Printable Label Sheet (PDF)", data=bulk_pdf, file_name=f"WL_Bulk_Labels_{datetime.now().strftime('%m%d_%H%M')}.pdf", mime="application/pdf", use_container_width=True)
                except Exception as e:
                    s.update(label=f"Error: {e}", state="error")
    else:
        if filter_mode != "Manual Pick" and filter_mode != "New Assets (Today)": st.warning("No assets found for the selected criteria.")

# --- TAB 6: USER MANAGER (ADMIN ONLY) ---
if is_admin: 
    with tab6:
        st.subheader("Registered System Users")
        
        # --- FIX 1: Use the engine to stop the Pandas terminal warning ---
        engine = get_db_engine()
        users_df = pd.read_sql("SELECT username, role FROM users", engine)
        
        st.markdown("""
                <div style="background-color: #126f20; padding: 12px; border-radius: 8px 8px 0 0; margin-bottom: 0px;">
                    <p style="color: white; font-weight: bold; margin: 0; font-size: 1.1rem;">Active Accounts Overview</p>
                </div>
        """, unsafe_allow_html=True) 
        
        # --- FIX 2: Rename columns for the UI to handle the long email addresses gracefully ---
        display_df = users_df.rename(columns={"username": "Email Address", "role": "System Role"})
        
        def highlight_roles(val):
            if val == 'Admin': return 'background-color: #d1fae5; color: #065f46; font-weight: bold;'
            elif val == 'Head': return 'background-color: #fef3c7; color: #92400e; font-weight: bold;'
            return ''
            
        styled_users = display_df.style.map(highlight_roles, subset=['System Role'])
        st.dataframe(styled_users, use_container_width=True, hide_index=True)
        st.divider()

        st.markdown("### User Account Management")
        col_edit, col_delete = st.columns(2)
        
        with col_edit:
            with st.container(border=True):
                st.markdown("#### Edit User Role")
                st.caption("Promote staff to 'Head' or 'Admin', or restrict to 'Guest'.")
                
                with st.form("edit_user_role_form"):
                    # We still use the original users_df['username'] here so the database gets the exact email
                    selected_user = st.selectbox("Select User to Modify", users_df['username'].tolist())
                    new_role = st.radio("Assign New Role", ["Admin", "Head", "Guest"], horizontal=True)
                    
                    if st.form_submit_button("Update User Role", type="primary", use_container_width=True):
                        if selected_user == st.session_state.username and new_role != "Admin": 
                            st.error("You cannot demote your own account!")
                        else:
                            if logic.update_user_role(selected_user, new_role):
                                st.success(f"Successfully updated {selected_user} to {new_role}!")
                                time.sleep(1); st.rerun()
                            else: st.error("Database error: Failed to update user.")
        
        with col_delete:
            with st.container(border=True):
                st.markdown("#### Remove User")
                st.caption("Permanently delete a user's login access to the system.")
                
                with st.form("delete_user_form"):
                    del_user = st.selectbox("Select User to Remove", users_df['username'].tolist())
                    st.markdown("<br><br>", unsafe_allow_html=True) 
                    
                    if st.form_submit_button("Delete Account", use_container_width=True):
                        if del_user == st.session_state.username: 
                            st.error("You cannot delete your own account while logged in!")
                        else:
                            if logic.delete_user(del_user):
                                st.success(f"User {del_user} successfully deleted.")
                                time.sleep(1); st.rerun()
                            else: st.error("Database error: Failed to delete user.")
# --- TAB 7: ADMIN SETTINGS (BACKUP & RESTORE) ---
if not is_readonly:
    with tab7:
        st.subheader("System Administration")
        
        st.markdown("""
            <style>
            div[data-testid="stVerticalBlock"] > div[data-testid="stHorizontalBlock"] button { background-color: #126f20 !important; color: white !important; border: 1px solid #126f20 !important; font-weight: bold !important; }
            div[data-testid="stVerticalBlock"] > div[data-testid="stHorizontalBlock"] button:hover { background-color: #126f20 !important; border-color: #126f20 !important; }
            </style>
        """, unsafe_allow_html=True) 

        col_backup, col_restore = st.columns(2)

        # --- UPDATED FOR POSTGRESQL ---
        with col_backup:
            st.markdown('<div class="settings-card">', unsafe_allow_html=True)
            st.markdown("### Backup Database")
            st.info("Your database is running on PostgreSQL. File-based backups are currently handled externally.")
            st.warning("To generate a full SQL backup, please use `pg_dump` from your Mac terminal.")
            st.markdown('</div>', unsafe_allow_html=True)

        with col_restore:
            st.markdown('<div class="settings-card">', unsafe_allow_html=True)
            st.markdown("### Restore Database")
            st.info("Your database is running on PostgreSQL. Direct file restore via the dashboard is disabled.")
            st.warning("Use TablePlus or `psql` to restore `.sql` backup files.")
            st.markdown('</div>', unsafe_allow_html=True)

        st.divider()


# ==========================================
        # --- FEATURE 2: PREVENTATIVE MAINTENANCE SCAN ---
        # ==========================================
        st.markdown("### Automated Health Check")
        st.info("Scans database for Vehicles, PPE, and IT Assets nearing expiration to automatically schedule maintenance/replacements.")
        
        if st.button("Run Preventative Maintenance Scan", type="primary", use_container_width=True):
            with st.spinner("Scanning database for critical dates..."):
                current_df, _, _ = load_data()
                
                # --- THIS IS THE FIX: Create a temporary copy ---
                scan_df = current_df.copy() 
                
                if 'Expiry Date' in scan_df.columns:
                    scan_df['Expiry_DT'] = pd.to_datetime(scan_df['Expiry Date'], errors='coerce')
                    
                    today = pd.Timestamp(datetime.now())
                    thirty_days_from_now = today + pd.Timedelta(days=30)
                    
                    mask = (scan_df['Expiry_DT'] <= thirty_days_from_now) & (~scan_df['Status'].astype(str).str.contains('Disposal|Repair', case=False, na=False))
                    expiring_items = scan_df[mask]
                    # ... (the rest of the for-loop stays exactly the same, just use expiring_items)
                    
                    alerts_made = 0
                    for _, item in expiring_items.iterrows():
                        tag = item['Asset Tag']
                        dev = str(item.get('Device', 'Unknown'))
                        exp = item['Expiry Date']
                        
                        # 1. VEHICLE LOGIC
                        if dev in ["Vehicle", "Motorcycle", "Utility Van", "Cargo Truck", "Company Car"]:
                            msg = f"[AUTO-ALERT] Fleet vehicle {tag} registration/maintenance expires on {exp}. Schedule checkup."
                            logic.submit_ticket(tag, "SYSTEM_AUTO", msg) 
                            logic.add_notification(msg, "warning", target_role="Admin")
                            alerts_made += 1
                            
                        # 2. IT ASSET LOGIC
                        elif dev in ["Laptop", "Desktop", "Monitor", "Printer"]:
                            msg = f"[AUTO-ALERT] IT Asset {tag} reaches end-of-life on {exp}. Schedule replacement."
                            logic.submit_ticket(tag, "SYSTEM_AUTO", msg)
                            logic.add_notification(msg, "warning", target_role="Admin")
                            alerts_made += 1
                            
                        # 3. PPE LOGIC
                        elif dev in ["PPE", "Safety Helmet", "Reflector Vest", "SAFETY SHOES", "Full Body Harness"]:
                            msg = f"[AUTO-ALERT] PPE {tag} expires on {exp}. Issue replacements to assigned user."
                            logic.submit_ticket(tag, "SYSTEM_AUTO", msg)
                            logic.add_notification(msg, "warning", target_role="Admin")
                            alerts_made += 1
                    
                    if alerts_made > 0:
                        st.error(f"Scan complete! {alerts_made} maintenance tickets were automatically generated in the IT Helpdesk.")
                    else:
                        st.success("Scan complete! No active assets require immediate maintenance.")
                else:
                    st.error("Expiry Date column not found in database.")
        st.divider()
        # ----------------------------------------
        # --- EXPORT DATA (UPDATED FOR NEW CATEGORIES) ---
        st.markdown("### Export Data")
        export_type = st.selectbox("Select data to export:", ["All Assets", "IT Assets", "Furniture & Fixtures", "PPE", "Vehicles", "Office Supplies"])
        
        current_df, _, _ = load_data()
        
        # Reuse the category lists to filter the export
        if export_type == "Furniture & Fixtures":
            export_df = current_df[current_df['Device'].isin(furniture_cats)].copy()
        elif export_type == "PPE":
            export_df = current_df[current_df['Device'].isin(ppe_cats)].copy()
        elif export_type == "Vehicles":
            export_df = current_df[current_df['Device'].isin(vehicle_cats)].copy()
        elif export_type == "Office Supplies":
            export_df = current_df[current_df['Device'].isin(supply_cats)].copy()
        elif export_type == "IT Assets":
            all_non_it = furniture_cats + ppe_cats + vehicle_cats + supply_cats
            export_df = current_df[~current_df['Device'].isin(all_non_it)].copy()
        else:
            export_df = current_df.copy() # All Assets
            
        # Clean up sheet name so Excel doesn't crash (max 31 chars, no special symbols)
        sheet_name = export_type.replace(" & ", "_").replace(" ", "_")[:31]
            
        ts = datetime.now().strftime("%Y-%m-%d_%H-%M")
        filename = f"{sheet_name}_Export_{ts}.xlsx"
        
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            export_df.to_excel(writer, index=False, sheet_name=sheet_name)
            worksheet = writer.sheets[sheet_name]
            for i, col in enumerate(export_df.columns):
                max_len = export_df[col].astype(str).map(len).max() if not export_df.empty else 10
                column_len = max(max_len, len(col)) + 2
                worksheet.set_column(i, i, column_len)
                
        st.download_button(
            label=f"Download {export_type} to Excel", data=output.getvalue(), file_name=filename, 
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", use_container_width=True, type="primary"
        )

# --- NEW FEATURE: IT HELPDESK ---
with tab_helpdesk:
    st.markdown("""
        <style>
        div[data-testid="stForm"] { border: 2px solid #126f20 !important; border-radius: 12px; padding: 20px; }
        </style>
    """, unsafe_allow_html=True)

    st.subheader("IT Support Helpdesk")
    
    # --- UPDATED TO POSTGRESQL ---
    engine = get_db_engine()
    tickets_df = pd.read_sql("SELECT * FROM tickets ORDER BY ticket_id DESC", engine)

    st.markdown("### Ticket Dashboard")
    if tickets_df.empty: st.success("No active IT tickets! Everything is running smoothly.")
    else:
        if is_readonly: display_tickets = tickets_df[tickets_df['username'] == st.session_state.username]
        else: display_tickets = tickets_df
            
        def highlight_status(val):
            status = str(val).strip()
            if status in ['Open', 'Urgent']: return 'background-color: #fee2e2; color: #991b1b; font-weight: bold;'
            elif status == 'In Progress': return 'background-color: #fef3c7; color: #92400e; font-weight: bold;' 
            elif status == 'Resolved': return 'background-color: #d1fae5; color: #065f46; font-weight: bold;' 
            return ''

        styled_df = display_tickets[['ticket_id', 'status', 'asset_tag', 'username', 'issue']].style.map(highlight_status, subset=['status'])
        st.dataframe(styled_df, use_container_width=True, hide_index=True)
        
        if not is_readonly and not display_tickets.empty:
            st.markdown("#### Admin Actions")
            col_resolve, col_clear = st.columns(2)
            
            with col_resolve:
                open_tickets = display_tickets[display_tickets['status'].isin(['Open', 'In Progress'])]['ticket_id'].tolist()
                if open_tickets:
                    with st.form("resolve_ticket_form"):
                        t_id = st.selectbox("Select Ticket ID to Update", open_tickets)
                        new_stat = st.radio("Update Status", ["In Progress", "Resolved"], horizontal=True)
                        t_notes = st.text_input("Resolution Notes (What did you fix?)")
                        
                        if st.form_submit_button("Update Ticket", type="primary"):
                            if logic.update_ticket_status(t_id, new_stat, t_notes):
                                st.success(f"Ticket #{t_id} Updated!")
                                add_notification(f"Ticket #{t_id} has been resolved.", "success") 
                                if new_stat == "Resolved":
                                    try:
                                        ticket_owner = display_tickets[display_tickets['ticket_id'] == t_id]['username'].iloc[0]
                                        try: logic.add_notification(f"Your Helpdesk Ticket #{t_id} has been resolved by IT.", "success", target_user=ticket_owner)
                                        except Exception: pass
                                    except Exception: pass
                                time.sleep(1); st.rerun()
                else: st.info("All visible tickets are currently resolved.")
            
            with col_clear:
                all_ticket_ids = display_tickets['ticket_id'].tolist()
                with st.form("clear_ticket_form"):
                    del_id = st.selectbox("Select Ticket to Clear (Delete)", all_ticket_ids)
                    st.markdown("<p style='font-size: 13px; color: #666;'>This will permanently delete the ticket from the database.</p>", unsafe_allow_html=True)
                    if st.form_submit_button("Clear Ticket"):
                        if logic.delete_ticket(del_id): 
                            st.success(f"Ticket #{del_id} Cleared successfully!")
                            time.sleep(1); st.rerun()

    st.divider()

    st.markdown("### Submit a New Ticket")
    st.info("Report a broken device, software issue, or request IT assistance.")
    
    with st.form("new_ticket_form", clear_on_submit=True):
        current_user = st.session_state.get('username', '')
        user_assets = df[df['Employee Email'] == current_user]['Asset Tag'].tolist()
        
        col_type, col_tag = st.columns(2)
        with col_type: asset_selection = st.selectbox("Related Asset / Device Type", ["General IT Request"] + user_assets + ["Other Device (Type Tag manually)"])
        with col_tag: manual_tag = st.text_input("Manual Asset Tag (Optional)", placeholder="e.g., LT-12345 (Check device sticker)")
            
        ticket_issue = st.text_area("Detailed Description of the Issue", height=120, placeholder="What steps led to this issue? What is not working?")
        
        if st.form_submit_button("Submit Ticket", type="primary", use_container_width=True):
            if ticket_issue:
                final_tag = manual_tag if (manual_tag and manual_tag.strip() != "") else asset_selection
                if final_tag == "Other Device (Type Tag manually)": final_tag = "General IT Request"

                if logic.submit_ticket(final_tag, current_user, ticket_issue):
                    st.success("Ticket Submitted Successfully!")
                    add_notification(f"New Helpdesk Ticket submitted for {final_tag}.", "warning") 
                    try: logic.add_notification(f"New Helpdesk Ticket submitted for {final_tag} by {current_user}.", "error", target_role="Admin")
                    except Exception: pass
                    time.sleep(1); st.rerun()
            else: st.error("Please describe the issue before submitting.")

# ==========================================
# --- NEW FEATURE: ASSET REQUISITION ---
# ==========================================
with tab_req:
    st.subheader("Equipment Requisition & Approvals")
    st.markdown(f"""
        <style>
        div[data-testid="stDownloadButton"] button, div[data-testid="stButton"] button, div[data-testid="stForm"] button {{ background-color: #126f20 !important; color: white !important; border: none !important; font-weight: bold !important; }}
        div[data-testid="stDownloadButton"] button:hover, div[data-testid="stButton"] button:hover, div[data-testid="stForm"] button:hover {{ background-color: #0d5217 !important; }}
        .stTextInput input, .stTextArea textarea, .stSelectbox div[data-baseweb="select"] {{ border-color: #126f20 !important; }}
        div[data-testid="stRadio"] label p {{ color: #126f20; font-weight: bold; }}
        </style>
    """, unsafe_allow_html=True)

    # --- UPDATED TO POSTGRESQL ---
    engine = get_db_engine()
    req_df = pd.read_sql("SELECT * FROM requisitions ORDER BY req_id DESC", engine)

    if req_df.empty: 
        display_reqs = pd.DataFrame() 
    else:
        if is_readonly: 
            display_reqs = req_df[req_df['username'] == st.session_state.username]
        else: 
            display_reqs = req_df

    st.markdown("""
        <div style="background-color: #126f20; padding: 12px; border-radius: 8px 8px 0 0; margin-bottom: 0px;">
            <p style="color: white; font-weight: bold; margin: 0; font-size: 1.1rem;">Requisition Dashboard</p>
        </div>
    """, unsafe_allow_html=True)

    with st.container(border=True):
        if display_reqs.empty: 
            st.info("No equipment requests have been made yet.")
        else:
            def highlight_req_status(val):
                if val == 'Pending': return 'background-color: #fef3c7; color: #92400e; font-weight: bold;'
                elif val == 'Approved': return 'background-color: #d1fae5; color: #065f46; font-weight: bold;'
                elif val == 'Denied': return 'background-color: #fee2e2; color: #991b1b; font-weight: bold;'
                elif val == 'Fulfilled': return 'background-color: #e0e7ff; color: #3730a3; font-weight: bold;'
                return ''

            styled_reqs = display_reqs[['req_id', 'username', 'item_requested', 'status', 'request_date', 'reviewer_notes']].style.map(highlight_req_status, subset=['status'])
            st.dataframe(styled_reqs, use_container_width=True, hide_index=True)

    st.divider()

    st.markdown("""
        <div style="background-color: #126f20; padding: 12px; border-radius: 8px 8px 0 0; margin-bottom: 0px;">
            <p style="color: white; font-weight: bold; margin: 0; font-size: 1.1rem;">Submit New Request</p>
        </div>
    """, unsafe_allow_html=True)
    
    with st.container(border=True):
        st.caption("Request new hardware, software, or specialized tools for approval.")
        with st.form("new_requisition_form", clear_on_submit=True):
            col_r1, col_r2 = st.columns(2)
            with col_r1: req_item = st.text_input("Item Requested *", placeholder="e.g. 27-inch Monitor")
            with col_r2: req_link = st.text_input("Link/Reference (Optional)")
                
            req_reason = st.text_area("Business Justification *", height=100)
            
            if st.form_submit_button("Submit Requisition ", use_container_width=True):
                if req_item and req_reason:
                    full_item = f"{req_item} ({req_link})" if req_link else req_item
                    if logic.submit_requisition(st.session_state.username, full_item, req_reason):
                        st.success("Request submitted for review!")
                        # Notification to Head
                        try: logic.add_notification(f"New request from {st.session_state.username}: {req_item}", "info", target_role="Head, Admin")
                        except: pass
                        # Notification to User (Personal confirmation)
                        logic.add_notification(f"Your request for {req_item} has been submitted.", "info", target_user=st.session_state.username)
                        time.sleep(1); st.rerun()
                else: 
                    st.error("Please fill in required fields.")

    st.divider()

    if not is_readonly:
        st.markdown("""
            <div style="background-color: #126f20; padding: 12px; border-radius: 8px 8px 0 0; margin-bottom: 0px;">
                <p style="color: white; font-weight: bold; margin: 0; font-size: 1.1rem;">⚖️ Manager & IT Actions</p>
            </div>
        """, unsafe_allow_html=True)
        
        with st.container(border=True):
            if display_reqs.empty: 
                st.info("No requests available to manage.")
            else:
                pending_reqs = display_reqs[display_reqs['status'] == 'Pending']['req_id'].tolist()
                approved_reqs = display_reqs[display_reqs['status'] == 'Approved']['req_id'].tolist()
                cleanup_reqs = display_reqs[display_reqs['status'].isin(['Fulfilled', 'Denied'])]['req_id'].tolist()
                
                tab_approve, tab_fulfill, tab_cleanup = st.tabs(["Approve/Deny", "IT Fulfillment", "Cleanup Records"])
                
                with tab_approve:
                    if pending_reqs:
                        with st.form("approve_req_form"):
                            col_a1, col_a2 = st.columns(2)
                            with col_a1:
                                r_id = st.selectbox("Select Pending Request ID", pending_reqs)
                                new_stat = st.radio("Decision", ["Approved", "Denied"], horizontal=True)
                            with col_a2:
                                r_notes = st.text_input("Manager Notes")
                                if st.form_submit_button("Submit Decision", use_container_width=True):
                                    # 1. Identify owner FIRST to avoid NameError
                                    try:
                                        req_owner = display_reqs[display_reqs['req_id'] == r_id]['username'].iloc[0]
                                    except:
                                        req_owner = "Unknown"

                                    if logic.update_requisition_status(r_id, new_stat, r_notes):
                                        st.success(f"Request #{r_id} {new_stat}!")
                                        n_type = "success" if new_stat == "Approved" else "error"
                                        
                                        # 2. Notify the actual requester
                                        logic.add_notification(f"Your Requisition #{r_id} was {new_stat} by Management.", n_type, target_user=req_owner)
                                        
                                        # 3. If approved, ping IT Admin
                                        if new_stat == "Approved":
                                            try: logic.add_notification(f"Request #{r_id} Approved. IT fulfillment needed.", "warning", target_role="Admin")
                                            except: pass
                                        
                                        time.sleep(1); st.rerun()
                    else: st.success("All pending requests reviewed.")

                with tab_fulfill:
                    if is_admin:
                        if approved_reqs:
                            with st.form("fulfill_req_form"):
                                f_id = st.selectbox("Select Approved ID", approved_reqs)
                                if st.form_submit_button("Mark as Fulfilled", use_container_width=True):
                                    # 1. Identify owner FIRST
                                    try:
                                        req_owner = display_reqs[display_reqs['req_id'] == f_id]['username'].iloc[0]
                                    except:
                                        req_owner = "Unknown"

                                    if logic.update_requisition_status(f_id, 'Fulfilled', "Item prepared by IT."):
                                        st.success(f"Request #{f_id} Fulfilled!")
                                        # 2. Notify user their gear is ready
                                        logic.add_notification(f"Your item for Req #{f_id} is ready for pickup!", "success", target_user=req_owner)
                                        time.sleep(1); st.rerun()
                        else: st.info("No approved requests awaiting fulfillment.")
                    elif is_head: 
                        st.info("IT Admins will fulfill approved requests.")
                        
                with tab_cleanup:
                    if cleanup_reqs:
                        with st.form("delete_req_form"):
                            del_id = st.selectbox("Select Request to Remove", cleanup_reqs)
                            if st.form_submit_button("Delete Record", use_container_width=True):
                                if logic.delete_requisition(del_id):
                                    st.success("Record deleted.")
                                    time.sleep(1); st.rerun()

    else:
        st.info("Your requests will be reviewed by Management. Once approved, IT will process the gear.")


     # --- ENHANCED MY INBOX (EMPLOYEE PORTAL) ---
if is_readonly:
    with tab_inbox:
        st.markdown("""
            <style>
                .inbox-card {
                    background-color: white;
                    border: 1px solid #e6e9ef;
                    border-radius: 10px;
                    padding: 15px;
                    margin-bottom: 10px;
                    box-shadow: 0 2px 4px rgba(0,0,0,0.05);
                    transition: transform 0.2s;
                }
                .inbox-card:hover {
                    border-color: #126f20;
                    transform: translateY(-2px);
                }
                .doc-title {
                    color: #126f20;
                    font-size: 1.1rem;
                    font-weight: bold;
                    margin-bottom: 5px;
                }
                .doc-meta {
                    color: #666;
                    font-size: 0.85rem;
                }
            </style>
        """, unsafe_allow_html=True)

        st.subheader("My Assigned Documents")
        
        current_user = str(st.session_state.username).strip()
        folder_path = "handover_docs"
        
        if not os.path.exists(folder_path):
            os.makedirs(folder_path)
            
        user_files = [f for f in os.listdir(folder_path) 
                     if current_user.lower() in f.lower() and f.endswith(".pdf")]
        
        if user_files:
            # Header with "Clear All" option
            h_col1, h_col2 = st.columns([4, 1])
            with h_col2:
                if st.button("Clear All", use_container_width=True, help="Delete all files in your inbox"):
                    for f in user_files:
                        os.remove(os.path.join(folder_path, f))
                    st.rerun()

            # Display Files in a modern list
            for file_name in user_files:
                file_path = os.path.join(folder_path, file_name)
                # Get file creation time
                file_time = datetime.fromtimestamp(os.path.getmtime(file_path)).strftime('%Y-%m-%d %I:%M %p')
                
                # Card Wrapper
                with st.container():
                    st.markdown(f"""
                        <div class="inbox-card">
                            <div class="doc-title">{file_name.replace('.pdf', '').replace('_', ' ')}</div>
                            <div class="doc-meta">Received: {file_time}</div>
                        </div>
                    """, unsafe_allow_html=True)
                    
                    # Action Buttons inside the card area
                    btn_col1, btn_col2, btn_col3 = st.columns([1, 1, 3])
                    with btn_col1:
                        with open(file_path, "rb") as f:
                            st.download_button(
                                label="Download", 
                                data=f, 
                                file_name=file_name, 
                                mime="application/pdf", 
                                key=f"dl_{file_name}",
                                use_container_width=True
                            )
                    with btn_col2:
                        if st.button("Delete", key=f"del_{file_name}", use_container_width=True):
                            os.remove(file_path)
                            st.rerun()
                    st.markdown("<br>", unsafe_allow_html=True) # Spacer
        else:
            st.info("Your inbox is currently clear. Any new handover documents will appear here.")