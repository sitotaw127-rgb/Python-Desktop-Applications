import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import subprocess
import platform
import socket
import requests
import sqlite3
import threading
import json
import os
import csv
import time
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime

DB_FILE = "enterprise_it_devices.db"
CONFIG_FILE = "enterprise_tg_email_config.json"


def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS devices (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT,
                    dev_type TEXT,
                    ip_address TEXT,
                    port INTEGER
                )""")
    (cnt,) = c.execute("SELECT COUNT(*) FROM devices").fetchone()
    if cnt == 0:
        samples = [
            ("Internet DNS (Google)", "Internet / WAN", "8.8.8.8", 0),
            ("Main Office Router", "Router / Gateway", "192.168.1.1", 0),
            ("Hikvision CCTV NVR", "CCTV / NVR", "192.168.1.148", 80),
            ("Main File Server", "Server", "192.168.1.10", 445),
            ("Core PoE Switch", "Switch / AP", "192.168.1.2", 0),
            ("Office Laser Printer", "Printer", "192.168.1.50", 9100),
        ]
        c.executemany(
            "INSERT INTO devices (name, dev_type, ip_address, port) VALUES (?, ?, ?, ?)",
            samples,
        )
    conn.commit()
    conn.close()


class EnterpriseITMonitorApp:
    def __init__(self, root):
        self.root = root
        self.root.title(
            "Enterprise IT Infrastructure Monitor (Telegram + Email Alerts)"
        )
        self.root.geometry("1200x800")
        self.root.configure(bg="#0f172a")

        self.auto_scanning = False
        self.timer_id = None
        self.alerted_devices = set()
        self.latest_results = []

        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Treeview",
            background="#1e293b",
            foreground="#f8fafc",
            rowheight=30,
            fieldbackground="#1e293b",
            font=("Segoe UI", 10),
            borderwidth=0,
        )
        style.configure(
            "Treeview.Heading",
            background="#334155",
            foreground="#38bdf8",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            padding=6,
        )
        style.map("Treeview", background=[("selected", "#0284c7")])

        # 1. ራስጌ
        header = tk.Frame(root, bg="#1e293b", height=58)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        tk.Label(
            header,
            text="🛡️ ENTERPRISE IT INFRASTRUCTURE MONITOR (TELEGRAM + EMAIL)",
            font=("Segoe UI", 14, "bold"),
            bg="#1e293b",
            fg="#38bdf8",
        ).pack(side=tk.LEFT, padx=20, pady=14)

        # 2. የTelegram እና Email ማስተካከያ ካርድ
        alert_card = tk.LabelFrame(
            root,
            text="🔔 የማንቂያ መልዕክት መላኪያ ቅንብሮች (Telegram & Email Settings)",
            font=("Segoe UI", 9, "bold"),
            bg="#1e293b",
            fg="#38bdf8",
            padx=12,
            pady=8,
        )
        alert_card.pack(fill=tk.X, padx=20, pady=(10, 5))

        # መስመር 1: Telegram
        tk.Label(
            alert_card,
            text="✈️ Bot Token:",
            font=("Segoe UI", 9, "bold"),
            bg="#1e293b",
            fg="#e2e8f0",
        ).grid(row=0, column=0, sticky="w", padx=4, pady=4)
        self.tg_token_entry = tk.Entry(
            alert_card,
            font=("Segoe UI", 9),
            width=32,
            bg="#0f172a",
            fg="white",
            insertbackground="white",
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground="#475569",
        )
        self.tg_token_entry.grid(row=0, column=1, padx=4, pady=4, ipady=2)

        tk.Label(
            alert_card,
            text="🆔 Chat ID:",
            font=("Segoe UI", 9, "bold"),
            bg="#1e293b",
            fg="#e2e8f0",
        ).grid(row=0, column=2, sticky="w", padx=4, pady=4)
        self.tg_chat_entry = tk.Entry(
            alert_card,
            font=("Segoe UI", 9),
            width=15,
            bg="#0f172a",
            fg="white",
            insertbackground="white",
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground="#475569",
        )
        self.tg_chat_entry.grid(row=0, column=3, padx=4, pady=4, ipady=2)

        self.tg_enabled_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            alert_card,
            text="Telegram አብራ",
            variable=self.tg_enabled_var,
            font=("Segoe UI", 9, "bold"),
            bg="#1e293b",
            fg="#38bdf8",
            selectcolor="#0f172a",
            activebackground="#1e293b",
        ).grid(row=0, column=4, padx=8)

        tk.Button(
            alert_card,
            text="📩 Test All Alerts",
            font=("Segoe UI", 9, "bold"),
            bg="#0369a1",
            fg="white",
            relief=tk.FLAT,
            padx=12,
            pady=3,
            cursor="hand2",
            command=self.test_alerts,
        ).grid(row=0, column=5, padx=6)
        tk.Button(
            alert_card,
            text="💾 Save Settings",
            font=("Segoe UI", 9, "bold"),
            bg="#15803d",
            fg="white",
            relief=tk.FLAT,
            padx=12,
            pady=3,
            cursor="hand2",
            command=self.save_settings,
        ).grid(row=0, column=6, padx=4)

        # መስመር 2: Email (Gmail SMTP)
        tk.Label(
            alert_card,
            text="📧 ላኪ Email:",
            font=("Segoe UI", 9, "bold"),
            bg="#1e293b",
            fg="#e2e8f0",
        ).grid(row=1, column=0, sticky="w", padx=4, pady=4)
        self.sender_email_entry = tk.Entry(
            alert_card,
            font=("Segoe UI", 9),
            width=32,
            bg="#0f172a",
            fg="white",
            insertbackground="white",
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground="#475569",
        )
        self.sender_email_entry.grid(row=1, column=1, padx=4, pady=4, ipady=2)

        tk.Label(
            alert_card,
            text="🔑 App Pass:",
            font=("Segoe UI", 9, "bold"),
            bg="#1e293b",
            fg="#e2e8f0",
        ).grid(row=1, column=2, sticky="w", padx=4, pady=4)
        self.email_pass_entry = tk.Entry(
            alert_card,
            font=("Segoe UI", 9),
            width=15,
            show="*",
            bg="#0f172a",
            fg="white",
            insertbackground="white",
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground="#475569",
        )
        self.email_pass_entry.grid(row=1, column=3, padx=4, pady=4, ipady=2)

        tk.Label(
            alert_card,
            text="📨 ተቀባይ Email:",
            font=("Segoe UI", 9, "bold"),
            bg="#1e293b",
            fg="#e2e8f0",
        ).grid(row=1, column=4, sticky="w", padx=4, pady=4)
        self.receiver_email_entry = tk.Entry(
            alert_card,
            font=("Segoe UI", 9),
            width=24,
            bg="#0f172a",
            fg="white",
            insertbackground="white",
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground="#475569",
        )
        self.receiver_email_entry.grid(row=1, column=5, padx=4, pady=4, ipady=2)

        self.email_enabled_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            alert_card,
            text="Email አብራ",
            variable=self.email_enabled_var,
            font=("Segoe UI", 9, "bold"),
            bg="#1e293b",
            fg="#38bdf8",
            selectcolor="#0f172a",
            activebackground="#1e293b",
        ).grid(row=1, column=6, padx=4)

        # 3. አዲስ መሳሪያ መመዝገቢያ ካርድ (Add Device)
        add_card = tk.Frame(
            root,
            bg="#1e293b",
            padx=15,
            pady=8,
            highlightbackground="#0ea5e9",
            highlightthickness=1,
        )
        add_card.pack(fill=tk.X, padx=20, pady=5)

        tk.Label(
            add_card,
            text="የመሳሪያ ስም:",
            font=("Segoe UI", 9, "bold"),
            bg="#1e293b",
            fg="#e2e8f0",
        ).grid(row=0, column=0, padx=4)
        self.dev_name_entry = tk.Entry(
            add_card,
            font=("Segoe UI", 9),
            width=20,
            bg="#0f172a",
            fg="white",
            insertbackground="white",
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground="#475569",
        )
        self.dev_name_entry.grid(row=0, column=1, padx=4, ipady=3)

        tk.Label(
            add_card,
            text="ዓይነት:",
            font=("Segoe UI", 9, "bold"),
            bg="#1e293b",
            fg="#e2e8f0",
        ).grid(row=0, column=2, padx=4)
        self.dev_type_combo = ttk.Combobox(
            add_card,
            values=[
                "CCTV / NVR",
                "Server",
                "Router / Gateway",
                "Switch / AP",
                "Printer",
                "Internet / WAN",
            ],
            state="readonly",
            width=15,
            font=("Segoe UI", 9),
        )
        self.dev_type_combo.current(0)
        self.dev_type_combo.grid(row=0, column=3, padx=4)

        tk.Label(
            add_card,
            text="IP አድራሻ:",
            font=("Segoe UI", 9, "bold"),
            bg="#1e293b",
            fg="#e2e8f0",
        ).grid(row=0, column=4, padx=4)
        self.dev_ip_entry = tk.Entry(
            add_card,
            font=("Segoe UI", 9),
            width=15,
            bg="#0f172a",
            fg="white",
            insertbackground="white",
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground="#475569",
        )
        self.dev_ip_entry.grid(row=0, column=5, padx=4, ipady=3)

        tk.Label(
            add_card,
            text="Port (0=Ping):",
            font=("Segoe UI", 9, "bold"),
            bg="#1e293b",
            fg="#e2e8f0",
        ).grid(row=0, column=6, padx=4)
        self.dev_port_entry = tk.Entry(
            add_card,
            font=("Segoe UI", 9),
            width=7,
            bg="#0f172a",
            fg="white",
            insertbackground="white",
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground="#475569",
        )
        self.dev_port_entry.insert(0, "0")
        self.dev_port_entry.grid(row=0, column=7, padx=4, ipady=3)

        tk.Button(
            add_card,
            text="➕ መሳሪያ ጨምር",
            font=("Segoe UI", 9, "bold"),
            bg="#0284c7",
            fg="white",
            relief=tk.FLAT,
            padx=10,
            pady=3,
            cursor="hand2",
            command=self.add_device,
        ).grid(row=0, column=8, padx=6)
        
        tk.Button(
            add_card,
            text="🗑️ አጥፋ",
            font=("Segoe UI", 9, "bold"),
            bg="#dc2626",
            fg="white",
            relief=tk.FLAT,
            padx=8,
            pady=3,
            cursor="hand2",
            command=self.delete_device,
        ).grid(row=0, column=9, padx=4)

        # 4. የሰዓት መቆጣጠሪያ እና KPI ካርዶች
        ctrl_frame = tk.Frame(root, bg="#0f172a")
        ctrl_frame.pack(fill=tk.X, padx=20, pady=6)

        c1 = tk.Frame(
            ctrl_frame,
            bg="#1e293b",
            padx=15,
            pady=6,
            highlightbackground="#38bdf8",
            highlightthickness=1,
        )
        c1.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        tk.Label(
            c1,
            text="ጠቅላላ (TOTAL)",
            font=("Segoe UI", 8, "bold"),
            bg="#1e293b",
            fg="#94a3b8",
        ).pack(anchor="w")
        self.total_val = tk.Label(
            c1, text="0", font=("Segoe UI", 16, "bold"), bg="#1e293b", fg="#38bdf8"
        )
        self.total_val.pack(anchor="w")

        c2 = tk.Frame(
            ctrl_frame,
            bg="#1e293b",
            padx=15,
            pady=6,
            highlightbackground="#22c55e",
            highlightthickness=1,
        )
        c2.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        tk.Label(
            c2,
            text="የሚሰሩ (ONLINE)",
            font=("Segoe UI", 8, "bold"),
            bg="#1e293b",
            fg="#94a3b8",
        ).pack(anchor="w")
        self.online_val = tk.Label(
            c2, text="0", font=("Segoe UI", 16, "bold"), bg="#1e293b", fg="#22c55e"
        )
        self.online_val.pack(anchor="w")

        c3 = tk.Frame(
            ctrl_frame,
            bg="#1e293b",
            padx=15,
            pady=6,
            highlightbackground="#ef4444",
            highlightthickness=1,
        )
        c3.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        tk.Label(
            c3,
            text="የተቋረጡ (OFFLINE)",
            font=("Segoe UI", 8, "bold"),
            bg="#1e293b",
            fg="#94a3b8",
        ).pack(anchor="w")
        self.offline_val = tk.Label(
            c3, text="0", font=("Segoe UI", 16, "bold"), bg="#1e293b", fg="#ef4444"
        )
        self.offline_val.pack(anchor="w")

        btn_box = tk.Frame(
            ctrl_frame,
            bg="#1e293b",
            padx=12,
            pady=8,
            highlightbackground="#334155",
            highlightthickness=1,
        )
        btn_box.pack(side=tk.RIGHT, padx=(6, 0))

        self.intervals = {
            "15 Seconds": 15000,
            "30 Seconds": 30000,
            "1 Minute": 60000,
            "5 Minutes": 300000,
        }
        self.interval_combo = ttk.Combobox(
            btn_box,
            values=list(self.intervals.keys()),
            state="readonly",
            width=12,
            font=("Segoe UI", 9),
        )
        self.interval_combo.current(1)
        self.interval_combo.pack(side=tk.LEFT, padx=5)

        self.auto_btn = tk.Button(
            btn_box,
            text="▶️ Auto-Scan",
            font=("Segoe UI", 9, "bold"),
            bg="#16a34a",
            fg="white",
            relief=tk.FLAT,
            padx=10,
            pady=6,
            cursor="hand2",
            command=self.toggle_auto_scan,
        )
        self.auto_btn.pack(side=tk.LEFT, padx=4)

        tk.Button(
            btn_box,
            text="🔍 Scan Now",
            font=("Segoe UI", 9, "bold"),
            bg="#0284c7",
            fg="white",
            relief=tk.FLAT,
            padx=10,
            pady=6,
            cursor="hand2",
            command=self.start_scan_thread,
        ).pack(side=tk.LEFT, padx=4)
        tk.Button(
            btn_box,
            text="📊 Export CSV",
            font=("Segoe UI", 9, "bold"),
            bg="#475569",
            fg="white",
            relief=tk.FLAT,
            padx=10,
            pady=6,
            cursor="hand2",
            command=self.export_report,
        ).pack(side=tk.LEFT, padx=4)

        # 5. ሠንጠረዥ
        table_card = tk.Frame(
            root,
            bg="#1e293b",
            padx=12,
            pady=10,
            highlightbackground="#334155",
            highlightthickness=1,
        )
        table_card.pack(fill=tk.BOTH, expand=True, padx=20, pady=(0, 12))

        cols = ("ID", "Name", "Type", "IP", "Port", "Status", "Latency", "Checked")
        self.tree = ttk.Treeview(table_card, columns=cols, show="headings", height=12)
        headers = [
            "ID",
            "የመሳሪያ ስም",
            "ዓይነት",
            "IP አድራሻ",
            "ዘዴ / Port",
            "ሁኔታ (Status)",
            "ፍጥነት",
            "የተፈተሸበት ሰዓት",
        ]
        widths = (50, 210, 140, 140, 110, 160, 100, 170)

        for c, h, w in zip(cols, headers, widths):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, anchor="center")

        y_scroll = ttk.Scrollbar(
            table_card, orient=tk.VERTICAL, command=self.tree.yview
        )
        self.tree.configure(yscrollcommand=y_scroll.set)
        self.tree.tag_configure("offline", background="#450a0a", foreground="#fca5a5")
        self.tree.tag_configure("online", background="#052e16", foreground="#86efac")
        self.tree.tag_configure("pending", background="#1e293b", foreground="#94a3b8")

        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        y_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.load_settings()
        self.load_devices_initial()

    # ---------------- Settings & DB ----------------
    def save_settings(self):
        data = {
            "bot_token": self.tg_token_entry.get().strip(),
            "chat_id": self.tg_chat_entry.get().strip(),
            "tg_enabled": self.tg_enabled_var.get(),
            "sender_email": self.sender_email_entry.get().strip(),
            "email_pass": self.email_pass_entry.get().strip(),
            "receiver_email": self.receiver_email_entry.get().strip(),
            "email_enabled": self.email_enabled_var.get(),
            "interval": self.interval_combo.get(),
        }
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)
        messagebox.showinfo("ተቀምጧል", "የTelegram እና የEmail ቅንብሮች በተሳካ ሁኔታ ተቀምጠዋል!")

    def load_settings(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.tg_token_entry.insert(0, data.get("bot_token", ""))
                self.tg_chat_entry.insert(0, data.get("chat_id", ""))
                self.tg_enabled_var.set(data.get("tg_enabled", True))
                self.sender_email_entry.insert(0, data.get("sender_email", ""))
                self.email_pass_entry.insert(0, data.get("email_pass", ""))
                self.receiver_email_entry.insert(0, data.get("receiver_email", ""))
                self.email_enabled_var.set(data.get("email_enabled", True))
                saved_int = data.get("interval", "")
                if saved_int in self.intervals:
                    self.interval_combo.set(saved_int)
            except Exception:
                pass

    def add_device(self):
        name = self.dev_name_entry.get().strip()
        dtype = self.dev_type_combo.get()
        ip = self.dev_ip_entry.get().strip()
        if not name or not ip:
            messagebox.showwarning("ያልተሟላ", "እባክዎ የመሳሪያውን ስም እና IP አድራሻ ያስገቡ!")
            return
        try:
            port = int(self.dev_port_entry.get().strip())
        except ValueError:
            messagebox.showerror("ስህተት", "Port ቁጥር ብቻ መሆን አለበት!")
            return

        conn = sqlite3.connect(DB_FILE)
        conn.execute(
            "INSERT INTO devices (name, dev_type, ip_address, port) VALUES (?, ?, ?, ?)",
            (name, dtype, ip, port),
        )
        conn.commit()
        conn.close()

        self.dev_name_entry.delete(0, tk.END)
        self.dev_ip_entry.delete(0, tk.END)
        self.dev_port_entry.delete(0, tk.END)
        self.dev_port_entry.insert(0, "0")
        self.load_devices_initial()

    def delete_device(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("ምርጫ የለም", "እባክዎ የሚጠፋውን መሳሪያ ይምረጡ!")
            return
        row_id = sel[-1]
        dev_id = self.tree.set(row_id, "ID")
        dev_name = self.tree.set(row_id, "Name")
        if messagebox.askyesno("ማረጋገጫ", f"'{dev_name}' ከዝርዝሩ ላይ ይጥፋ?"):
            conn = sqlite3.connect(DB_FILE)
            conn.execute("DELETE FROM devices WHERE id = ?", (dev_id,))
            conn.commit()
            conn.close()
            self.load_devices_initial()

    def load_devices_initial(self):
        for r in self.tree.get_children():
            self.tree.delete(r)
        conn = sqlite3.connect(DB_FILE)
        rows = conn.execute(
            "SELECT id, name, dev_type, ip_address, port FROM devices"
        ).fetchall()
        conn.close()

        for did, name, dtype, ip, port in rows:
            method = "ICMP Ping" if port == 0 else f"TCP Port {port}"
            self.tree.insert(
                "",
                tk.END,
                values=(did, name, dtype, ip, method, "⏳ አልተፈተሸም", "-", "-"),
                tags=("pending",),
            )
        self.total_val.config(text=str(len(rows)))

    # ---------------- የመልዕክት መላኪያዎች (Telegram + Email) ----------------
    def send_telegram_msg(self, msg):
        if not self.tg_enabled_var.get():
            return False, "Telegram ጠፍቷል"
        token = self.tg_token_entry.get().strip()
        chat_id = self.tg_chat_entry.get().strip()
        if not token or not chat_id:
            return False, "Token ወይም Chat ID አልገባም"
        url = f"https://telegram.org{token}/sendMessage"
        try:
            r = requests.post(url, data={"chat_id": chat_id, "text": msg}, timeout=6)
            return (r.status_code == 200), r.text
        except Exception as e:
            return False, str(e)

    def send_email_msg(self, subject, body):
        if not self.email_enabled_var.get():
            return False, "Email ጠፍቷል"
        sender = self.sender_email_entry.get().strip()
        app_pass = self.email_pass_entry.get().strip()
        receiver = self.receiver_email_entry.get().strip()
        if not sender or not app_pass or not receiver:
            return False, "የEmail መረጃ አልተሟላም"
        try:
            msg = MIMEMultipart()
            msg["From"] = sender
            msg["To"] = receiver
            msg["Subject"] = subject
            msg.attach(MIMEText(body, "plain", "utf-8"))

            server = smtplib.SMTP("smtp.gmail.com", 587, timeout=8)
            server.starttls()
            server.login(sender, app_pass)
            server.send_message(msg)
            server.quit()
            return True, "ተልኳል"
        except Exception as e:
            return False, str(e)

    def broadcast_alert(self, subject, body):
        self.send_telegram_msg(f"{subject}\n\n{body}")
        self.send_email_msg(subject, body)

    def test_alerts(self):
        sub = "✅ IT Network Monitor - Test Alert"
        body = "ሰላም! የድርጅቱ የIT መሳሪያዎች (Server, Router, Switch, Printer, CCTV) መቆጣጠሪያ ሲስተም በትክክል ተገናኝቷል።"
        tg_ok, tg_err = self.send_telegram_msg(f"{sub}\n{body}")
        em_ok, em_err = self.send_email_msg(sub, body)

        status_msg = f"Telegram: {'✅ ተልኳል' if tg_ok else f'❌ {tg_err}'}\nEmail: {'✅ ተልኳል' if em_ok else f'❌ {em_err}'}"
        messagebox.showinfo("የሙከራ ውጤት", status_msg)

    # ---------------- የኔትወርክ መፈተሻ (Ping & Port) ----------------
    def check_single_device(self, ip, port):
        start_t = time.time()
        if port > 0:
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(2.5)
                res = sock.connect_ex((ip, port))
                sock.close()
                ms = round((time.time() - start_t) * 1000)
                return (res == 0), f"{ms} ms" if res == 0 else "Timeout"
            except Exception:
                return False, "Error"
        else:
            param = "-n" if platform.system().lower() == "windows" else "-c"
            timeout_param = "-w" if platform.system().lower() == "windows" else "-W"
            timeout_val = "1500" if platform.system().lower() == "windows" else "2"
            cmd = ["ping", param, "1", timeout_param, timeout_val, ip]
            try:
                creation_flags = (
                    subprocess.CREATE_NO_WINDOW
                    if platform.system().lower() == "windows"
                    else 0
                )
                res = subprocess.run(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    creationflags=creation_flags,
                )
                ms = round((time.time() - start_t) * 1000)
                return (res.returncode == 0), (
                    f"{ms} ms" if res.returncode == 0 else "No Reply"
                )
            except Exception:
                return False, "Error"

    def toggle_auto_scan(self):
        if not self.auto_scanning:
            self.auto_scanning = True
            self.auto_btn.config(text="⏹️ Stop Auto", bg="#dc2626")
            self.run_auto_loop()
        else:
            self.auto_scanning = False
            if self.timer_id:
                self.root.after_cancel(self.timer_id)
            self.auto_btn.config(text="▶️ Auto-Scan", bg="#16a34a")

    def run_auto_loop(self):
        if not self.auto_scanning:
            return
        delay = self.intervals.get(self.interval_combo.get(), 30000)
        self.start_scan_thread()
        self.timer_id = self.root.after(delay, self.run_auto_loop)

    def start_scan_thread(self):
        threading.Thread(target=self.scan_all_devices, daemon=True).start()

    def scan_all_devices(self):
        conn = sqlite3.connect(DB_FILE)
        devices = conn.execute(
            "SELECT id, name, dev_type, ip_address, port FROM devices"
        ).fetchall()
        conn.close()

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        results_ui = []
        online_cnt = 0
        offline_cnt = 0

        for did, name, dtype, ip, port in devices:
            is_up, latency = self.check_single_device(ip, port)
            method = "ICMP Ping" if port == 0 else f"TCP Port {port}"

            if is_up:
                online_cnt += 1
                status_txt = "✅ Online (ይሰራል)"
                tag = "online"
                if did in self.alerted_devices:
                    self.alerted_devices.remove(did)
                    self.broadcast_alert(
                        f"✅ RESTORED (ONLINE): {name}",
                        f"መሳሪያ: {name} ({dtype})\nIP አድራሻ: {ip}\nሁኔታ: ተመልሶ ሰርቷል (ONLINE)\nሰዓት: {now_str}",
                    )
            else:
                offline_cnt += 1
                status_txt = "❌ Offline (ተቋርጧል)"
                tag = "offline"
                if did not in self.alerted_devices:
                    self.alerted_devices.add(did)
                    self.broadcast_alert(
                        f"🚨 IT ALERT (OFFLINE): {name}",
                        f"ማስጠንቀቂያ: የድርጅቱ መሳሪያ ተቋርጧል!\nመሳሪያ: {name} ({dtype})\nIP አድራሻ: {ip} ({method})\nሰዓት: {now_str}",
                    )

            row_tuple = (did, name, dtype, ip, method, status_txt, latency, now_str)
            results_ui.append((row_tuple, tag))

        self.root.after(
            0,
            lambda: self.update_dashboard(
                results_ui, len(devices), online_cnt, offline_cnt
            ),
        )

    def update_dashboard(self, results_ui, total, online, offline):
        for r in self.tree.get_children():
            self.tree.delete(r)
        self.latest_results = [row for row, _ in results_ui]
        for row, tag in results_ui:
            self.tree.insert("", tk.END, values=row, tags=(tag,))

        self.total_val.config(text=str(total))
        self.online_val.config(text=str(online))
        self.offline_val.config(text=str(offline))

    def export_report(self):
        if not self.latest_results:
            messagebox.showwarning("ባዶ መረጃ", "መጀመሪያ ስካን ያድርጉ!")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("Excel CSV", "*.csv")],
            initialfile=f"it_network_health_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
        )
        if path:
            headers = [
                "ID",
                "የመሳሪያ ስም",
                "ዓይነት",
                "IP አድራሻ",
                "ዘዴ / Port",
                "ሁኔታ",
                "ፍጥነት",
                "የተፈተሸበት ሰዓት",
            ]
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(headers)
                writer.writerows(self.latest_results)
            messagebox.showinfo("ተሳክቷል", "የIT ኔትወርክ ሪፖርት በExcel (CSV) ፋይል ወርዷል!")


if __name__ == "__main__":
    init_db()
    root = tk.Tk()
    app = EnterpriseITMonitorApp(root)
    root.mainloop()
