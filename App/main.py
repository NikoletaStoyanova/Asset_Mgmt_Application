import sqlite3
import csv
import smtplib
from email.mime.text import MIMEText
from datetime import datetime

from kivy.core.window import Window
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.scrollview import ScrollView

from kivymd.app import MDApp
from kivymd.uix.screenmanager import MDScreenManager
from kivymd.uix.screen import MDScreen
from kivymd.uix.card import MDCard
from kivymd.uix.label import MDLabel
from kivymd.uix.textfield import MDTextField
from kivymd.uix.button import MDRaisedButton, MDFlatButton, MDRectangleFlatButton, MDIconButton, MDFloatingActionButton
from kivymd.uix.dialog import MDDialog
from kivymd.uix.menu import MDDropdownMenu
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.gridlayout import MDGridLayout
from kivymd.uix.relativelayout import MDRelativeLayout
from kivymd.uix.toolbar import MDTopAppBar
from kivymd.uix.list import MDList, TwoLineListItem
from kivymd.toast import toast

Window.size = (400, 750)
Window.softinput_mode = 'below_target'

DB = 'warehouse.db'
STATUSES = ('At warehouse', 'At employee', 'In delivery', 'Under assessment')

COLORS = {
    'At warehouse': [0.3, 0.7, 0.3, 1],
    'At employee': [0.13, 0.59, 0.95, 1],
    'In delivery': [1.0, 0.6, 0.0, 1],
    'Under assessment': [0.96, 0.26, 0.21, 1]
}

def query_db(query, args=(), fetchall=False, fetchone=False, commit=False):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute(query, args)
    res = None
    if fetchall: res = c.fetchall()
    elif fetchone: res = c.fetchone()
    if commit: conn.commit()
    conn.close()
    return res

def send_email(recipient, sn, item_type):
    sender = "warehouse@company.com"
    msg = MIMEText(f"Hello,\n\n{item_type} (S/N: {sn}) is now assigned to you.\nKeep this for your records.")
    msg['Subject'] = f"Asset Assignment: {item_type} ({sn})"
    msg['From'] = sender
    msg['To'] = recipient

    try:
        with smtplib.SMTP("smtp.example.com", 587) as server:
            server.starttls()
            server.login(sender, "password")
            server.sendmail(sender, recipient, msg.as_string())
    except:
        pass 

def init_db():
    query_db('''CREATE TABLE IF NOT EXISTS assets (id INTEGER PRIMARY KEY, sn TEXT, type TEXT, status TEXT, employee TEXT)''', commit=True)
    query_db('''CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, password TEXT, role TEXT)''', commit=True)
    query_db('''CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, asset_id INTEGER, timestamp TEXT, details TEXT)''', commit=True)
    
    if query_db("SELECT COUNT(*) FROM users", fetchone=True)[0] == 0:
        query_db("INSERT INTO users VALUES ('admin', 'admin', 'Admin')", commit=True)
        query_db("INSERT INTO users VALUES ('user', 'user', 'Standard')", commit=True)
    
    if query_db("SELECT COUNT(*) FROM assets", fetchone=True)[0] == 0:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M")
        
        for i in range(1, 36):
            sn = f"SN-{1000+i}"
            typ = "Desk" if i <= 12 else "Monitor" if i <= 24 else "Chair"
            
            if i >= 31 and i <= 32:
                stat = 'In delivery'
                emp = ""
            elif i >= 33:
                stat = 'Under assessment'
                emp = ""
            else:
                stat = 'At employee' if i % 2 == 0 else 'At warehouse'
                emp = f"user{i}@company.com" if stat == 'At employee' else ""
                
            query_db("INSERT INTO assets (sn, type, status, employee) VALUES (?, ?, ?, ?)", (sn, typ, stat, emp), commit=True)
            query_db("INSERT INTO history (asset_id, timestamp, details) VALUES (?, ?, ?)", (i, ts, "System generated"), commit=True)

def add_log(asset_id, details):
    app = MDApp.get_running_app()
    user = getattr(app, 'username', 'System')
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    query_db("INSERT INTO history (asset_id, timestamp, details) VALUES (?, ?, ?)", 
             (asset_id, ts, f"{details} (by {user})"), commit=True)

class AssetCard(MDCard):
    def __init__(self, row, parent_screen, **kwargs):
        super().__init__(**kwargs)
        self.orientation, self.size_hint_y, self.height = 'vertical', None, dp(70)
        self.padding, self.spacing, self.radius = dp(15), dp(10), [dp(12)]
        self.elevation, self.ripple_behavior = 2, True
        
        self.parent_screen = parent_screen
        self.item_id, self.sn, self.type, self.status, self.employee = row
        self.expanded = False
        self.email_dialog = None
        
        self.header = MDBoxLayout(orientation='horizontal', size_hint_y=None, height=dp(40))
        self.header.add_widget(MDLabel(text=str(self.item_id), size_hint_x=0.15, theme_text_color="Hint"))
        self.header.add_widget(MDLabel(text=self.sn, size_hint_x=0.45, bold=True))
        self.header.add_widget(MDLabel(text=self.type, size_hint_x=0.4, theme_text_color="Secondary"))
        
        self.icon_box = MDBoxLayout(orientation='horizontal', size_hint_x=None, width=0, opacity=0)
        self.icon_box.add_widget(MDIconButton(icon="text-box-search-outline", theme_text_color="Custom", text_color=COLORS['At employee'], on_release=self.show_logs))
        
        if MDApp.get_running_app().role == 'Admin':
            self.icon_box.add_widget(MDIconButton(icon="trash-can-outline", theme_text_color="Error", on_release=self.delete_prompt))
            
        self.header.add_widget(self.icon_box)
        self.add_widget(self.header)
        
        self.body = MDGridLayout(cols=2, size_hint_y=None, height=0, opacity=0, spacing=dp(10))
        self.body.add_widget(MDLabel(text='Status:', size_hint_x=0.3))
        
        # Pinned the status box to the right hand side via a relative layout to fix the clipping bug
        stat_wrapper = MDRelativeLayout(size_hint_x=0.7)
        self.stat_btn = MDRectangleFlatButton(
            text=self.status, 
            pos_hint={"right": 1, "center_y": 0.5},
            on_release=lambda x: self.parent_screen.open_menu(self, self.stat_btn)
        )
        stat_wrapper.add_widget(self.stat_btn)
        self.body.add_widget(stat_wrapper)
        
        self.body.add_widget(MDLabel(text='Email:', size_hint_x=0.3))
        self.emp_in = MDTextField(
            text=self.employee, 
            hint_text="Assignee Email", 
            size_hint_x=0.7, 
            mode="rectangle", 
            on_focus=self.handle_email, 
            multiline=False
        )
        self.emp_in.bind(on_text_validate=lambda instance: setattr(instance, 'focus', False))
        
        self.body.add_widget(self.emp_in)
        self.add_widget(self.body)
        self.bind(on_release=self.toggle)

    def toggle(self, *args):
        self.expanded = not self.expanded
        self.elevation = 4 if self.expanded else 2
        
        self.height = dp(160) if self.expanded else dp(70)
        self.body.height = dp(90) if self.expanded else 0
        self.body.opacity = 1 if self.expanded else 0
        
        target_w = dp(96) if MDApp.get_running_app().role == 'Admin' else dp(48)
        self.icon_box.width = target_w if self.expanded else 0
        self.icon_box.opacity = 1 if self.expanded else 0

    def handle_email(self, instance, focused):
        if not focused:
            val = instance.text.strip()
            if val == self.employee:
                return
                
            if not val or ("@" in val and "." in val):
                self.email_dialog = MDDialog(
                    title="Confirm Assignment",
                    text=f"Assign {self.sn} to '{val}'?" if val else f"Unassign {self.sn}?",
                    buttons=[
                        MDFlatButton(text="CANCEL", on_release=lambda x: self.cancel_email()),
                        MDRaisedButton(text="CONFIRM", on_release=lambda x, v=val: self.commit_email(v))
                    ]
                )
                self.email_dialog.open()
            else:
                toast("Invalid email format")
                self.emp_in.text = self.employee

    def cancel_email(self):
        self.emp_in.text = self.employee
        if self.email_dialog:
            self.email_dialog.dismiss()

    def commit_email(self, val):
        add_log(self.item_id, f"Action: Email updated to '{val}'" if val else "Action: Email unassigned")
        self.employee = val
        query_db("UPDATE assets SET employee=? WHERE id=?", (val, self.item_id), commit=True)
        toast("Assignment Updated")
        if val: send_email(val, self.sn, self.type)
        if self.email_dialog:
            self.email_dialog.dismiss()

    def show_logs(self, inst):
        logs = query_db("SELECT timestamp, details FROM history WHERE asset_id=? ORDER BY id DESC", (self.item_id,), fetchall=True)
        scroll = ScrollView(size_hint_y=None, height=dp(300))
        lst = MDList()
        for r in logs:
            ts, raw_details = r[0], r[1]
            if "(by " in raw_details:
                parts = raw_details.rsplit("(by ", 1)
                action = parts[0].strip()
                user = parts[1].replace(")", "").strip()
                primary_text = f"{ts} - User: {user.capitalize()}"
                secondary_text = action
            else:
                primary_text = ts
                secondary_text = raw_details
                
            lst.add_widget(TwoLineListItem(text=primary_text, secondary_text=secondary_text))
            
        scroll.add_widget(lst)
        d = MDDialog(title=f"Logs #{self.item_id}", type="custom", content_cls=scroll, buttons=[MDFlatButton(text="CLOSE", on_release=lambda x: d.dismiss())])
        d.open()

    def delete_prompt(self, inst):
        self.del_dialog = MDDialog(title="Confirm Delete", text=f"Permanently delete {self.sn}?", buttons=[
            MDFlatButton(text="CANCEL", on_release=lambda x: self.del_dialog.dismiss()),
            MDRaisedButton(text="DELETE", md_bg_color=[1, 0, 0, 1], on_release=self.execute_delete)
        ])
        self.del_dialog.open()

    def execute_delete(self, inst):
        self.del_dialog.dismiss()
        query_db("DELETE FROM assets WHERE id=?", (self.item_id,), commit=True)
        query_db("DELETE FROM history WHERE asset_id=?", (self.item_id,), commit=True)
        toast(f"Deleted {self.sn}")
        self.parent_screen.remove_card(self)

class LoginScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        card = MDCard(
            orientation='vertical', padding=dp(20), spacing=dp(20), 
            size_hint=(0.85, None), height=dp(380), 
            pos_hint={"center_x": 0.5, "center_y": 0.5}, radius=[dp(15)]
        )
        
        card.add_widget(MDIconButton(icon="warehouse", pos_hint={"center_x": 0.5}, icon_size="48sp", theme_text_color="Primary"))
        card.add_widget(MDLabel(text='Warehouse\nAsset Manager', font_style="H5", bold=True, halign='center', size_hint_y=None, height=dp(60)))
        
        self.user_in = MDTextField(hint_text='Username', icon_left="account", mode="rectangle", multiline=False)
        card.add_widget(self.user_in)
        
        pass_layout = MDRelativeLayout(size_hint_y=None, height=dp(60))
        self.pass_in = MDTextField(hint_text='Password', icon_left="key", password=True, mode="rectangle", multiline=False, pos_hint={"center_x": 0.5, "center_y": 0.5})
        self.pass_in.bind(on_text_validate=self.auth)
        
        self.eye_btn = MDIconButton(icon="eye-off", pos_hint={"right": 0.98, "center_y": 0.5}, on_release=self.toggle_password, theme_text_color="Hint")
        
        pass_layout.add_widget(self.pass_in)
        pass_layout.add_widget(self.eye_btn)
        card.add_widget(pass_layout)
        
        btn = MDRaisedButton(text='LOGIN', size_hint_x=1, height=dp(50), on_release=self.auth)
        card.add_widget(btn)
        
        self.add_widget(card)

    def toggle_password(self, instance):
        self.pass_in.password = not self.pass_in.password
        self.eye_btn.icon = "eye" if not self.pass_in.password else "eye-off"

    def auth(self, inst):
        u, p = self.user_in.text.strip(), self.pass_in.text.strip()
        res = query_db("SELECT role FROM users WHERE username=? AND password=?", (u, p), fetchone=True)
        if res:
            app = MDApp.get_running_app()
            app.role, app.username = res[0], u
            self.user_in.text = self.pass_in.text = ""
            self.manager.current = 'main'
        else:
            toast("Failed to login")

class MainScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.filter = None
        self.metrics = {}
        self.cache = []
        self.active_card = None
        self.profile_menu = None
        
        self.menu = MDDropdownMenu(
            items=[{"viewclass": "OneLineListItem", "height": dp(48), "text": s, "on_release": lambda x=s: self.change_stat(x)} for s in STATUSES], 
            width_mult=4,
            max_height=dp(180) 
        )
        
        root = MDBoxLayout(orientation='vertical')
        self.toolbar = MDTopAppBar(title="Dashboard", elevation=4)
        root.add_widget(self.toolbar)
        
        content = MDBoxLayout(orientation='vertical', padding=dp(15), spacing=dp(15))
        
        search_box = MDBoxLayout(orientation='horizontal', size_hint_y=None, height=dp(60), spacing=dp(10))
        search_wrapper = MDRelativeLayout(size_hint_x=0.85)
        self.search = MDTextField(
            hint_text='Search by S/N, Type, Email...', 
            icon_left="magnify", 
            mode="rectangle", 
            pos_hint={"center_x": 0.5, "center_y": 0.5}
        )
        self.search.bind(text=lambda i, t: Clock.schedule_once(lambda dt: self.render(), 0.3))
        
        btn_clear = MDIconButton(
            icon="close-circle", 
            theme_text_color="Hint", 
            pos_hint={"right": 0.98, "center_y": 0.5},
            on_release=lambda x: setattr(self.search, 'text', '')
        )
        
        search_wrapper.add_widget(self.search)
        search_wrapper.add_widget(btn_clear)
        
        btn_scan = MDIconButton(icon="barcode-scan", on_release=self.scan, pos_hint={"center_y": 0.5})
        
        search_box.add_widget(search_wrapper)
        search_box.add_widget(btn_scan)
        content.add_widget(search_box)

        grid = MDGridLayout(cols=2, spacing=dp(10), size_hint_y=None, height=dp(140))
        for s in STATUSES:
            c = MDCard(orientation="vertical", padding=dp(10), ripple_behavior=True, radius=[dp(10)], md_bg_color=COLORS[s], on_release=lambda inst, stat=s: self.set_filter(stat))
            lbl = MDLabel(text="0", font_style="H5", bold=True, halign="center", text_color=[1,1,1,1], theme_text_color="Custom")
            c.add_widget(lbl)
            c.add_widget(MDLabel(text=s, font_style="Caption", halign="center", text_color=[1,1,1,1], theme_text_color="Custom"))
            self.metrics[s] = {"card": c, "label": lbl}
            grid.add_widget(c)
        content.add_widget(grid)
        
        self.scroll = ScrollView(size_hint=(1, 1))
        self.list = MDGridLayout(cols=1, spacing=dp(10), size_hint_y=None, padding=[0, 0, 0, dp(80)])
        self.list.bind(minimum_height=self.list.setter('height'))
        self.scroll.add_widget(self.list)
        content.add_widget(self.scroll)
        
        root.add_widget(content)
        self.add_widget(root)
        
        self.fab = MDFloatingActionButton(icon="plus", pos_hint={"right": 0.95, "bottom": 0.05}, md_bg_color=COLORS['At warehouse'], on_release=self.add_dialog)
        self.add_widget(self.fab)

    def on_pre_enter(self, *args):
        app = MDApp.get_running_app()
        self.toolbar.right_action_items = [["account-circle", lambda x: self.open_profile_menu(x)]]
        
        if app.role == 'Admin':
            self.fab.opacity, self.fab.disabled = 1, False
        else:
            self.fab.opacity, self.fab.disabled = 0, True
            
        self.filter, self.search.text = None, ""
        self.load_data()

    def open_profile_menu(self, button):
        app = MDApp.get_running_app()
        menu_items = [{"viewclass": "OneLineIconListItem", "text": f"{app.username.capitalize()} ({app.role})", "divider": None, "theme_text_color": "Hint"}]
        
        if app.role == 'Admin':
            menu_items.append({"viewclass": "OneLineListItem", "text": "Export CSV", "on_release": lambda: self.handle_menu_action('export')})
            
        menu_items.append({"viewclass": "OneLineListItem", "text": "Logout", "on_release": lambda: self.handle_menu_action('logout')})
        self.profile_menu = MDDropdownMenu(caller=button, items=menu_items, width_mult=4, position="bottom")
        self.profile_menu.open()

    def handle_menu_action(self, action):
        if self.profile_menu:
            self.profile_menu.dismiss()
        if action == 'export':
            self.export()
        elif action == 'logout':
            self.logout_dialog = MDDialog(
                title="Logout", 
                text="Are you sure you want to log out?", 
                buttons=[
                    MDFlatButton(text="CANCEL", on_release=lambda x: self.logout_dialog.dismiss()),
                    MDRaisedButton(text="LOGOUT", md_bg_color=[1, 0, 0, 1], on_release=lambda x: self.execute_logout())
                ]
            )
            self.logout_dialog.open()

    def execute_logout(self):
        if hasattr(self, 'logout_dialog'):
            self.logout_dialog.dismiss()
        self.manager.current = 'login'

    def load_data(self):
        # Order by newest first
        rows = query_db("SELECT id, sn, type, status, employee FROM assets ORDER BY id DESC", fetchall=True)
        self.cache = [AssetCard(r, self) for r in rows]
        self.render()
        self.update_stats()

    def render(self):
        self.list.clear_widgets()
        term = self.search.text.strip().lower()
        count = 0
        
        for c in self.cache:
            if self.filter and c.status != self.filter: continue
            
            # Unified Multi-Field Search
            if term and not any(term in text for text in (c.sn.lower(), c.type.lower(), c.employee.lower())): 
                continue
                
            self.list.add_widget(c)
            count += 1
            
        if count == 0:
            self.list.add_widget(MDLabel(text="No assets found.", halign="center", theme_text_color="Hint", size_hint_y=None, height=dp(100)))
        self.scroll.scroll_y = 1.0

    def set_filter(self, status):
        self.filter = None if self.filter == status else status
        for s, d in self.metrics.items(): d["card"].opacity = 1.0 if not self.filter or s == self.filter else 0.4
        self.render()

    def update_stats(self):
        counts = {s: 0 for s in STATUSES}
        for r in query_db("SELECT status, COUNT(*) FROM assets GROUP BY status", fetchall=True): counts[r[0]] = r[1]
        for s in STATUSES: self.metrics[s]["label"].text = str(counts[s])

    def open_menu(self, card, btn):
        self.active_card, self.menu.caller = card, btn
        self.menu.open()

    def change_stat(self, status):
        self.menu.dismiss()
        c = self.active_card
        if c and status != c.status:
            d = MDDialog(title="Update", text=f"Change to {status}?", buttons=[
                MDFlatButton(text="NO", on_release=lambda x: d.dismiss()),
                MDRaisedButton(text="YES", on_release=lambda x: self.commit_stat(d, c, status))
            ])
            d.open()

    def commit_stat(self, d, card, status):
        d.dismiss()
        add_log(card.item_id, f"Action: Status changed -> {status}")
        query_db("UPDATE assets SET status=? WHERE id=?", (status, card.item_id), commit=True)
        card.status, card.stat_btn.text = status, status
        self.update_stats()
        if self.filter and self.filter != status: self.list.remove_widget(card)
        if status == 'At employee' and card.employee: send_email(card.employee, card.sn, card.type)

    def scan(self, inst):
        toast("Simulating scan...")
        Clock.schedule_once(lambda dt: setattr(self.search, 'text', 'SN-1021'), 1.5)

    def export(self):
        try:
            # Timestamped CSV filename
            filename = f"export_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
            with open(filename, 'w', newline='') as f:
                csv.writer(f).writerows(query_db("SELECT * FROM assets", fetchall=True))
            toast(f"Exported to {filename}")
        except: toast("Export failed")

    def add_dialog(self, inst):
        box = MDBoxLayout(orientation="vertical", spacing=dp(10), size_hint_y=None, height=dp(140))
        
        self.sn_in = MDTextField(hint_text="S/N (e.g. S/N-1234)", mode="rectangle")
        self.type_in = MDTextField(hint_text="Asset Type (e.g. Desk, Chair, Monitor)", mode="rectangle")
        
        box.add_widget(self.sn_in)
        box.add_widget(self.type_in)
        
        self.new_asset_dialog = MDDialog(title="New Asset", type="custom", content_cls=box, buttons=[
            MDFlatButton(text="CANCEL", on_release=self.close_add_dialog),
            MDRaisedButton(text="SAVE", on_release=self.save_new)
        ])
        self.new_asset_dialog.open()
        
        # Auto-focus the Serial Number field when the dialog opens
        Clock.schedule_once(lambda dt: setattr(self.sn_in, 'focus', True), 0.2)

    def close_add_dialog(self, inst):
        self.sn_in.text = ""
        self.type_in.text = ""
        self.new_asset_dialog.dismiss()

    def save_new(self, inst):
        sn = self.sn_in.text.strip().upper() 
        typ = self.type_in.text.strip().title()
        
        if sn and typ:
            query_db("INSERT INTO assets (sn, type, status, employee) VALUES (?, ?, ?, ?)", (sn, typ, STATUSES[0], ""), commit=True)
            self.close_add_dialog(None)
            self.load_data()
        else: 
            toast("Fill all fields")

    def remove_card(self, card):
        self.list.remove_widget(card)
        if card in self.cache:
            self.cache.remove(card)
        self.update_stats()

class App(MDApp):
    def build(self):
        init_db()
        self.theme_cls.theme_style, self.theme_cls.primary_palette = "Dark", "BlueGray"
        sm = MDScreenManager()
        sm.add_widget(LoginScreen(name='login'))
        sm.add_widget(MainScreen(name='main'))
        return sm

if __name__ == '__main__':
    App().run()