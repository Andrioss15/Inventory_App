import streamlit as st
import os
import time
from logic import verify_user, register_new_user
from streamlit_cookies_controller import CookieController # <--- ADDED: Library for persistence

# Initialize the cookie controller at the top
controller = CookieController()

def check_login():
    """Returns True if logged in, False if not."""
    if "logged_in" not in st.session_state:
        st.session_state.logged_in = False
        st.session_state.user_role = None
        st.session_state.username = None
    
    # --- GHOST COOKIE BYPASS ---
    # If we are in the middle of logging out, ignore cookies and show login UI
    if st.session_state.get("logging_out") == True:
        st.session_state.logging_out = False # Reset the flag
        show_login_ui()
        return False

    # --- PERSISTENT LOGIN CHECK ---
    if not st.session_state.logged_in:
        saved_user = controller.get('wl_persisted_user')
        saved_role = controller.get('wl_persisted_role')
        
        if saved_user and saved_role:
            st.session_state.logged_in = True
            st.session_state.username = saved_user
            st.session_state.user_role = saved_role
            return True 
            
        show_login_ui()
        return False
    return True

def show_login_ui():
    # --- ENHANCED GREEN AESTHETIC CSS ---
    split_screen_css = """
    <style>
        .block-container { padding: 0 !important; max-width: 100% !important; margin: 0 !important; }
        header, footer {visibility: hidden;}
        
        /* FULL SCREEN SPLIT */
        [data-testid="stHorizontalBlock"] { gap: 0 !important; width: 100vw !important; margin: 0 !important; }
        
        /* LEFT SIDE: DEEP EMERALD GRADIENT */
        [data-testid="stHorizontalBlock"] > div:nth-child(1) {
            background: linear-gradient(135deg, #126f20 0%, #06261D 100%) !important;
            height: 100vh !important; display: flex !important; flex-direction: column !important;
            justify-content: center !important; align-items: center !important; padding: 40px !important;
            box-shadow: inset -10px 0 20px rgba(0,0,0,0.2);
        }
        
        /* RIGHT SIDE: CLEAN WHITE WITH GREEN ACCENTS */
        [data-testid="stHorizontalBlock"] > div:nth-child(2) {
            background-color: #FFFFFF !important; height: 100vh !important; display: flex !important;
            flex-direction: column !important; justify-content: center !important; 
            padding: 2rem !important;
        }
        
        .right-content-wrapper { width: 100%; max-width: 400px; display: flex; flex-direction: column; }
        
        /* BRANDING TEXT */
        .left-subtext { 
            color: #E0E0E0 !important; font-size: 2rem !important; font-weight: 700; 
            margin-top: 25px; text-align: center; line-height: 1.2; letter-spacing: 1px;
            font-family: 'Inter', sans-serif;
        }
        
        h2 { font-weight: 800 !important; color: #1B4D3E !important; margin-bottom: 10px !important; }
        
        /* GREEN INPUT FIELDS */
        .stTextInput input { 
            background-color: #F0F4F2 !important; 
            border: 1px solid #D1DBD6 !important;
            border-radius: 10px !important; height: 50px; 
            color: #1B4D3E !important;
        }
        .stTextInput input:focus {
            border: 2px solid #2E8B57 !important;
            background-color: #FFFFFF !important;
        }

        /* CUSTOM CHECKBOX COLORING */
        div[data-testid="stCheckbox"] label p { color: #1B4D3E !important; font-weight: 500; }
        
        /* THE "WIRELESS LINK" DARK GREEN BUTTON */
        div.stButton > button:first-child { 
            background: linear-gradient(90deg, #1B4D3E 0%, #2E8B57 100%) !important;
            color: white !important; border-radius: 10px !important; 
            width: 100%; font-weight: 700; padding: 0.9rem;
            border: none !important; transition: 0.3s;
            text-transform: uppercase; letter-spacing: 1px;
        }
        div.stButton > button:hover {
            transform: translateY(-2px);
            box-shadow: 0 4px 15px rgba(46, 139, 87, 0.4);
        }
        
        /* TAB STYLING - REFINED GREEN */
        .stTabs [data-baseweb="tab-list"] { gap: 30px; border-bottom: 1px solid #E0E0E0; }
        .stTabs [aria-selected="true"] { 
            color: #2E8B57 !important; 
            border-bottom: 3px solid #1B4D3E !important; 
            font-weight: bold !important;
        }
        
        /* ERROR MESSAGES */
        .stAlert { border-radius: 10px !important; border: 1px solid #FFD2D2 !important; }
    </style>
    """
    st.markdown(split_screen_css, unsafe_allow_html=True)

    col_brand, col_form = st.columns([1.2,2])

    with col_brand:
        if os.path.exists("logoo.png"):
            st.markdown("<div style='width:100%; display:flex; justify-content:center;'>", unsafe_allow_html=True)
            st.image("logoo.png", width=600)
            st.markdown("""
                <style>
                img[src*='logoo.png'] {
                    display: block;
                    margin: 0 auto;
                        padding: 20px;
                    background: transparent !important;
                    box-shadow: none !important;
                }
                </style>
            """, unsafe_allow_html=True)
        else:
            st.markdown("<h1 style='color: white; font-size: 4rem; text-align: center;'>WL</h1>", unsafe_allow_html=True)
        st.markdown('<p class="left-subtext">Wireless Link Technologies, Inc.<br><span style="font-weight: 300; font-size: 1.5rem; color: #A8C3B8;">Asset Management System</span></p>', unsafe_allow_html=True)

    with col_form:
        st.markdown('<div class="right-content-wrapper">', unsafe_allow_html=True)
        
        st.markdown("""
            <div style="width: 100%; text-align: left; margin-bottom: 30px;">
                <h2 style="font-size: 3rem;">Portal Access</h2>
                <p style="color: #6B7280; font-size: 1rem;">For Employees only. Log in to manage Wireless Link inventory.</p>
            </div>
        """, unsafe_allow_html=True)

        tab_login, tab_signup = st.tabs(["LOG IN", "CREATE ACCOUNT"])
        
        with tab_login:
            st.markdown("<br>", unsafe_allow_html=True)
            with st.form("login_form", clear_on_submit=False):
                u = st.text_input("Email Address", placeholder="name@wireless-link.net")
                p = st.text_input("Password", type="password", placeholder="••••••••")
                
                # --- ADDED: Remember Me Checkbox ---
                remember_me = st.checkbox("Stay logged in for 30 days")
                
                st.markdown("<br>", unsafe_allow_html=True)
                
                if st.form_submit_button("Log in"):
                    clean_u = u.lower().strip()
                    
                    if not clean_u.endswith("@wireless-link.net"):
                        st.error("Access restricted: Please use a valid wireless link email address.")
                    else:
                        try:
                            role, db_username = verify_user(clean_u, p)
                            if role:
                                st.session_state.logged_in = True
                                st.session_state.user_role = role
                                st.session_state.username = db_username
                                
                                # --- PERSISTENT LOGIN: Save Cookies if checked ---
                                if remember_me:
                                    controller.set('wl_persisted_user', db_username)
                                    controller.set('wl_persisted_role', role)
                                
                                st.rerun()
                            else:
                                st.error("Invalid Email or Password.")
                        except ValueError:
                            st.error("Backend mismatch: Please ensure logic.py verify_user is updated to return two values.")

        with tab_signup:
            # (Signup logic remains exactly the same as your previous version)
            st.markdown("<br>", unsafe_allow_html=True)
            with st.form("signup_form", clear_on_submit=True):
                new_display_name = st.text_input("Username (Display Name)", placeholder="e.g. Juan Dela Cruz")
                new_u = st.text_input("Email Address", placeholder="name@wireless-link.net")
                new_p = st.text_input("Password", type="password")
                conf_p = st.text_input("Confirm Password", type="password")
                st.markdown("<br>", unsafe_allow_html=True)
                
                if st.form_submit_button("Register Account"):
                    clean_new_u = new_u.lower().strip()
                    clean_username = new_display_name.strip()
                    
                    if not clean_username:
                        st.error("Please enter a Display Name.")
                    elif not clean_new_u.endswith("@wireless-link.net"):
                        st.error("Registration restricted: Use @wireless-link.net email.")
                    elif new_p != conf_p:
                        st.error("Passwords do not match.")
                    elif len(new_p) < 6:
                        st.error("Security risk: Password must be at least 6 characters.")
                    else:
                        try:
                            success, msg = register_new_user(clean_username, clean_new_u, new_p)
                            if success:
                                st.success("Account created! Switch to Login tab.")
                            else:
                                st.error(f"❌ {msg}")
                        except TypeError:
                            st.error("Backend mismatch: Check register_new_user arguments.")

def logout():
    # 1. Set the flag so check_login ignores the ghost cookie
    st.session_state.logging_out = True

    # 2. Safe Cookie Removal
    try:
        if controller.get('wl_persisted_user'):
            controller.remove('wl_persisted_user')
        if controller.get('wl_persisted_role'):
            controller.remove('wl_persisted_role')
    except Exception as e:
        pass 

    # 3. Wipe the session dictionary (except our new flag)
    keys_to_delete = list(st.session_state.keys())
    for key in keys_to_delete:
        if key != 'logging_out':
            del st.session_state[key]
        
    # 4. Refresh the app to trigger the redirect
    st.rerun()