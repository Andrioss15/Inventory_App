import pandas as pd

data = {
    "Device": [
        "Laptop", "Desktop", "Monitor", "Laptop", "Printer", 
        "Cellphone", "Monitor", "Desktop", "Office Chair", "Desk", 
        "Cabinet", "Laptop"
    ],
    "Model": [
        "MacBook Pro M3 14-inch", "Dell OptiPlex 7090", "Dell UltraSharp 27", 
        "ThinkPad T14 Gen 3", "Epson EcoTank L3250", "iPhone 15 Pro 256GB", 
        "LG 24-inch IPS", "HP ProDesk 600 G6", "Ergonomic Mesh Chair", 
        "L-Shaped Executive Desk", "Steel Filing Cabinet (4-Drawer)", "Lenovo Yoga 7i"
    ],
    "Serial": [
        "C02XABCD123", "4XCVB12", "CN-0ABCD-123", "PF2AB34C", "XGH123456", 
        "FGH890XYZ", "LG24XYZ12", "HP9876ABC", "IT Office", "IT Office", 
        "HR Dept", "YOG71234"
    ],
    "Price": [
        85000.00, 45000.00, 22000.00, 72000.00, 11500.00, 
        70000.00, 12000.00, 42000.00, 8500.00, 15000.00, 
        12500.00, 65000.00
    ],
    "Date": [
        "2025-01-15", "2021-01-10", "2023-05-05", "2023-03-10", "2025-02-10",
        "2025-09-01", "2024-06-18", "2023-11-30", "2024-01-20", "2024-01-20",
        "2023-03-15", "2026-01-10"
    ],
    "Expiry Date": [
        "2028-01-15", "2026-01-10", "2026-06-05", "2026-03-15", "2028-02-10",
        "2027-09-01", "2027-06-18", "2026-11-30", "2029-01-20", "2029-01-20",
        "2028-03-15", "2029-01-10"
    ]
}

df = pd.DataFrame(data)
df.to_excel("Golden_Dataset_Presentation.xlsx", index=False)
print("✅ Golden_Dataset_Presentation.xlsx successfully created!")