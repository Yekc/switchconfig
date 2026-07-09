import tkinter as tk
from tkinter import ttk, filedialog
import threading
import queue
import time
import json
import connection
import sys



# UI Config

WINDOW_TITLE = "Switch Configurator"

LIST_HEIGHT_SMALL = 8
LIST_HEIGHT_BIG = 24

GRID = {
    "padx": 4,
    "pady": 4,
    "sticky": "w"
}

GRID_WE = {
    "padx": 4,
    "pady": 4,
    "sticky": "we"
}

NO_PAD_GRID = {
    "padx": 0,
    "pady": 0,
    "sticky": "w"
}



# Helpers

class TextRedirector:
    """Redirects standard terminal output to a Tkinter text widget."""
    def __init__(self, widget, root):
        self.widget = widget
        self.root = root
        self.log_queue = queue.Queue()
        self.root.after(50, self._flush_queue_to_ui)

    def write(self, str_data):
        self.log_queue.put(str_data)

    def _flush_queue_to_ui(self):
        try:
            while not self.log_queue.empty():
                msg = self.log_queue.get_nowait()
                self.widget.config(state="normal")
                self.widget.insert(tk.END, msg)
                self.widget.see(tk.END)
                self.widget.config(state="disabled")
        except Exception:
            pass
        self.root.after(50, self._flush_queue_to_ui)

    def flush(self):
        pass



# Main Window

class MainWindow:
    def __init__(self, root):
        self.root = root
        self.root.title(WINDOW_TITLE)
        
        # Window dimensions depending on what tab is open
        self.tab_dimensions = {
            "System": (360, 120),
            "Users": (360, 200),
            "Management": (360, 230), 
            "VLANs": (360, 200),
            "Interfaces": (360, 456),
            "DHCP": (370, 200),
            "Deploy": (900, 690)
        }
        initial_w, initial_h = self.tab_dimensions["System"]
        self.root.geometry(f"{initial_w}x{initial_h}")
        self.root.resizable(False, False)

        # List inputs
        self.users = []
        self.vlans = []
        self.interfaces = []
        self.dhcp_pools = []
        
        # Connection
        self.active_connection = None
        self.abort_flag = False

        self.create_widgets()

        # Redirect print() to the deploy log
        sys.stdout = TextRedirector(self.ui_deploy_log, self.root)
        sys.stderr = TextRedirector(self.ui_deploy_log, self.root)



    ##### UI Methods #####

    def on_tab_change(self, event):
        current_tab_id = self.notebook.select()
        tab_title = self.notebook.tab(current_tab_id, "text")
        width, height = self.tab_dimensions.get(tab_title, (400, 400))
        self.root.geometry(f"{width}x{height}")


    # Config JSON
    
    def get_current_config_dict(self):
        """Constructs a consolidated dictionary of all configurations currently in the fields."""
        return {
            "system": {
                "hostname": self.ui_hostname_value.get(),
                "enable_secret": self.ui_enable_secret_value.get()
            },
            "management": {
                "vlan": self.ui_m_vlan_value.get(),
                "ip": self.ui_m_ip_value.get(),
                "subnet_mask": self.ui_subnet_mask_value.get(),
                "default_gateway": self.ui_default_gateway_value.get(),
                "dns_server": self.ui_dns_server_value.get(),
                "exclude_ip": self.ui_exclude_ip_var.get(),
                "enable_ssh": self.ui_enable_ssh_var.get()
            },
            "users": self.users,
            "vlans": self.vlans,
            "interfaces": self.interfaces,
            "dhcp_pools": self.dhcp_pools
        }

    def export_config(self):
        fn=filedialog.asksaveasfilename(defaultextension=".json",filetypes=[("JSON Files","*.json")])
        if not fn:return
        cfg = self.get_current_config_dict()
        json.dump(cfg,open(fn,"w"),indent=4)

    def import_config(self):
        fn=filedialog.askopenfilename(filetypes=[("JSON Files","*.json")])
        if not fn:return
        cfg=json.load(open(fn))
        s=cfg.get("system",{})
        self.ui_hostname_value.set(s.get("hostname",""))
        self.ui_enable_secret_value.set(s.get("enable_secret",""))
        m=cfg.get("management",{})
        self.ui_m_vlan_value.set(m.get("vlan","1"))
        self.ui_m_ip_value.set(m.get("ip",""))
        self.ui_subnet_mask_value.set(m.get("subnet_mask","255.255.255.0"))
        self.ui_default_gateway_value.set(m.get("default_gateway",""))
        self.ui_dns_server_value.set(m.get("dns_server",""))
        self.ui_exclude_ip_var.set(m.get("exclude_ip", True))
        self.ui_enable_ssh_var.set(m.get("enable_ssh", False))
        self.users=cfg.get("users",[])
        self.vlans=cfg.get("vlans",[])
        self.interfaces=cfg.get("interfaces",[])
        self.dhcp_pools=cfg.get("dhcp_pools",[])
        self.refresh_users();self.refresh_vlans();self.refresh_interfaces();self.refresh_dhcp()


    # List refreshing

    def refresh_users(self):
        self.ui_users.delete(0, tk.END)
        for user in self.users:
            self.ui_users.insert(tk.END, f"{user['username']} (Level {user['privilege']})")
    
    def refresh_vlans(self):
        self.ui_vlans.delete(0, tk.END)
        for vlan in self.vlans:
            self.ui_vlans.insert(tk.END, f"{vlan['id']} ({vlan['name']})")

    def refresh_interfaces(self):
        self.ui_interfaces.delete(0, tk.END)
        for interface in self.interfaces:
            state = "Up" if interface['enabled'] else "Down"
            self.ui_interfaces.insert(tk.END, f"{interface['port']} ({state})")
            
    def refresh_dhcp(self):
        self.ui_dhcp.delete(0, tk.END)
        for pool in self.dhcp_pools:
            self.ui_dhcp.insert(tk.END, pool['name'])
    

    # Users tab functions

    def ui_users_add(self):
        username = self.ui_username_value.get().strip()
        if username == "": return
        self.users.append({
            "username": username,
            "password": self.ui_password_value.get(),
            "privilege": int(self.ui_privilege_value.get())
        })
        self.refresh_users()
        self.ui_username_value.set(""); self.ui_password_value.set(""); self.ui_privilege_value.set("15")
        self.ui_users.selection_clear(0, tk.END)

    def ui_users_update(self):
        selection = self.ui_users.curselection()
        if not selection: return
        username = self.ui_username_value.get().strip()
        if username == "": return
        index = selection[0]
        self.users[index] = {
            "username": username,
            "password": self.ui_password_value.get(),
            "privilege": int(self.ui_privilege_value.get())
        }
        self.refresh_users()
        self.ui_users.selection_set(index)

    def ui_users_delete(self):
        selection = self.ui_users.curselection()
        if not selection: return
        del self.users[selection[0]]
        self.refresh_users()
        self.ui_username_value.set(""); self.ui_password_value.set(""); self.ui_privilege_value.set("15")

    def ui_users_selected(self, event):
        selection = self.ui_users.curselection()
        if not selection: return
        user = self.users[selection[0]]
        self.ui_username_value.set(user["username"])
        self.ui_password_value.set(user["password"])
        self.ui_privilege_value.set(str(user["privilege"]))


    # VLANs tab functions

    def ui_vlans_add(self):
        name = self.ui_vlan_name_value.get().strip()
        vlan_id = self.ui_vlan_id_value.get().strip()
        if not vlan_id.isdigit(): return
        self.vlans.append({"id": int(vlan_id), "name": name})
        self.refresh_vlans()
        self.ui_vlan_id_value.set("1"); self.ui_vlan_name_value.set("")
        self.ui_vlans.selection_clear(0, tk.END)

    def ui_vlans_update(self):
        selection = self.ui_vlans.curselection()
        if not selection: return
        name = self.ui_vlan_name_value.get().strip()
        vlan_id = self.ui_vlan_id_value.get().strip()
        if not vlan_id.isdigit(): return
        index = selection[0]
        self.vlans[index] = {"id": int(vlan_id), "name": name}
        self.refresh_vlans()
        self.ui_vlans.selection_set(index)

    def ui_vlans_delete(self):
        selection = self.ui_vlans.curselection()
        if not selection: return
        del self.vlans[selection[0]]
        self.refresh_vlans()
        self.ui_vlan_id_value.set("1"); self.ui_vlan_name_value.set("")

    def ui_vlans_selected(self, event):
        selection = self.ui_vlans.curselection()
        if not selection: return
        vlan = self.vlans[selection[0]]
        self.ui_vlan_id_value.set(str(vlan["id"]))
        self.ui_vlan_name_value.set(vlan["name"])


    # Interfaces tab functions

    def ui_interface_mode_toggle(self, event=None):
        mode = self.ui_int_mode_value.get()
        if mode == "Access":
            self.ui_int_access_vlan.config(state="normal")
            self.ui_int_native_vlan.config(state="disabled")
            self.ui_int_allowed_vlans.config(state="disabled")
        elif mode == "Trunk":
            self.ui_int_access_vlan.config(state="disabled")
            self.ui_int_native_vlan.config(state="normal")
            self.ui_int_allowed_vlans.config(state="normal")

    def ui_interfaces_add(self):
        port = self.ui_int_port_value.get().strip()
        if port == "": return
        self.interfaces.append({
            "port": port,
            "description": self.ui_int_desc_value.get().strip(),
            "enabled": self.ui_int_enabled_value.get(),
            "speed": self.ui_int_speed_value.get(),
            "duplex": self.ui_int_duplex_value.get(),
            "mode": self.ui_int_mode_value.get(),
            "access_vlan": self.ui_int_access_vlan_value.get(),
            "native_vlan": self.ui_int_native_vlan_value.get(),
            "allowed_vlans": self.ui_int_allowed_vlans_value.get().strip(),
        })
        self.refresh_interfaces()
        self.ui_interfaces.selection_clear(0, tk.END)

    def ui_interfaces_update(self):
        selection = self.ui_interfaces.curselection()
        if not selection: return
        port = self.ui_int_port_value.get().strip()
        if port == "": return
        index = selection[0]
        self.interfaces[index] = {
            "port": port,
            "description": self.ui_int_desc_value.get().strip(),
            "enabled": self.ui_int_enabled_value.get(),
            "speed": self.ui_int_speed_value.get(),
            "duplex": self.ui_int_duplex_value.get(),
            "mode": self.ui_int_mode_value.get(),
            "access_vlan": self.ui_int_access_vlan_value.get(),
            "native_vlan": self.ui_int_native_vlan_value.get(),
            "allowed_vlans": self.ui_int_allowed_vlans_value.get().strip(),
        }
        self.refresh_interfaces()
        self.ui_interfaces.selection_set(index)

    def ui_interfaces_delete(self):
        selection = self.ui_interfaces.curselection()
        if not selection: return
        del self.interfaces[selection[0]]
        self.refresh_interfaces()

    def ui_interfaces_selected(self, event):
        selection = self.ui_interfaces.curselection()
        if not selection: return
        interface = self.interfaces[selection[0]]
        self.ui_int_port_value.set(interface["port"])
        self.ui_int_desc_value.set(interface["description"])
        self.ui_int_enabled_value.set(interface["enabled"])
        self.ui_int_speed_value.set(interface["speed"])
        self.ui_int_duplex_value.set(interface["duplex"])
        self.ui_int_mode_value.set(interface["mode"])
        self.ui_int_access_vlan_value.set(interface["access_vlan"])
        self.ui_int_native_vlan_value.set(interface["native_vlan"])
        self.ui_int_allowed_vlans_value.set(interface["allowed_vlans"])
        self.ui_interface_mode_toggle()


    # DHCP tab functions

    def ui_dhcp_add(self):
        name = self.ui_dhcp_name_value.get().strip()
        if not name: return
        self.dhcp_pools.append({
            "name": name,
            "network": self.ui_dhcp_network_value.get().strip(),
            "mask": self.ui_dhcp_mask_value.get().strip(),
            "gateway": self.ui_dhcp_gateway_value.get().strip(),
            "dns": self.ui_dhcp_dns_value.get().strip()
        })
        self.refresh_dhcp()
        self.ui_dhcp_name_value.set(""); self.ui_dhcp_network_value.set(""); self.ui_dhcp_mask_value.set("")
        self.ui_dhcp_gateway_value.set(""); self.ui_dhcp_dns_value.set("")
        self.ui_dhcp.selection_clear(0, tk.END)

    def ui_dhcp_update(self):
        selection = self.ui_dhcp.curselection()
        if not selection: return
        name = self.ui_dhcp_name_value.get().strip()
        if not name: return
        index = selection[0]
        self.dhcp_pools[index] = {
            "name": name,
            "network": self.ui_dhcp_network_value.get().strip(),
            "mask": self.ui_dhcp_mask_value.get().strip(),
            "gateway": self.ui_dhcp_gateway_value.get().strip(),
            "dns": self.ui_dhcp_dns_value.get().strip()
        }
        self.refresh_dhcp()
        self.ui_dhcp.selection_set(index)

    def ui_dhcp_delete(self):
        selection = self.ui_dhcp.curselection()
        if not selection: return
        del self.dhcp_pools[selection[0]]
        self.refresh_dhcp()

    def ui_dhcp_selected(self, event):
        selection = self.ui_dhcp.curselection()
        if not selection: return
        pool = self.dhcp_pools[selection[0]]
        self.ui_dhcp_name_value.set(pool["name"])
        self.ui_dhcp_network_value.set(pool["network"])
        self.ui_dhcp_mask_value.set(pool["mask"])
        self.ui_dhcp_gateway_value.set(pool["gateway"])
        self.ui_dhcp_dns_value.set(pool["dns"])


    # Deploy tab functions

    def ui_deploy_method_toggle(self, event=None):
        method = self.ui_deploy_method_value.get()
        if method == "SSH":
            self.ui_deploy_host.config(state="normal")
            self.ui_deploy_ssh_port.config(state="normal")
            self.ui_deploy_creds_chk.config(state="normal")
            
            target_state = "normal" if self.ui_deploy_use_creds_var.get() else "disabled"
            self.ui_deploy_user.config(state=target_state)
            self.ui_deploy_pass.config(state=target_state)
            
            self.ui_deploy_com.config(state="disabled")
            self.ui_deploy_baud.config(state="disabled")
            self.ui_deploy_databits.config(state="disabled")
            self.ui_deploy_stopbits.config(state="disabled")
            self.ui_deploy_parity.config(state="disabled")
            self.ui_deploy_flow.config(state="disabled")
            
        elif method == "Serial":
            self.ui_deploy_host.config(state="disabled")
            self.ui_deploy_ssh_port.config(state="disabled")
            self.ui_deploy_creds_chk.config(state="disabled")
            self.ui_deploy_user.config(state="disabled")
            self.ui_deploy_pass.config(state="disabled")
            
            self.ui_deploy_com.config(state="normal")
            self.ui_deploy_baud.config(state="readonly")
            self.ui_deploy_databits.config(state="readonly")
            self.ui_deploy_stopbits.config(state="readonly")
            self.ui_deploy_parity.config(state="readonly")
            self.ui_deploy_flow.config(state="readonly")

    def ui_deploy_abort_action(self):
        """Forcefully triggers termination of the active background deployment/reset execution."""
        self.abort_flag = True
        if self.active_connection:
            print("\n>>> Abort signal received, terminating connection and canceling background operation...")
            try:
                connection.disconnect(self.active_connection)
            except Exception:
                pass # Connection might already be closed, ignore.
            self.active_connection = None
        else:
            print("\n>>> WARNING: Abort ignored, no active connection found.")

    def ui_deploy_generate(self):
        cfg = self.get_current_config_dict()
        print("\n=== GENERATED IOS CONFIGURATION SCRIPT ===")
        print("configure terminal")
        
        if cfg['system']['hostname']:
            print(f"hostname {cfg['system']['hostname']}")
        if cfg['system']['enable_secret']:
            print(f"enable secret {cfg['system']['enable_secret']}")
            
        for u in cfg['users']:
            print(f"username {u['username']} privilege {u['privilege']} secret {u['password']}")
            
        m = cfg['management']
        if m['vlan'] and m['ip'] and m['subnet_mask']:
            print(f"interface vlan {m['vlan']}\n ip address {m['ip']} {m['subnet_mask']}\n no shutdown\n exit")
        if m['default_gateway']:
            print(f"ip default-gateway {m['default_gateway']}")
        if m['dns_server']:
            print(f"ip name-server {m['dns_server']}")
        
        if m['ip'] and m.get('exclude_ip', True):
            print(f"ip dhcp excluded-address {m['ip']}")

        if m.get('enable_ssh', False):
            print("ip domain name local.lan")
            print("crypto key generate rsa modulus 2048")
            print("line vty 0 15\n login local\n transport input ssh\n exit")
            
        for v in cfg['vlans']:
            print(f"vlan {v['id']}\n name {v['name']}\n exit")
            
        for i in cfg['interfaces']:
            print(f"interface {i['port']}")
            if not i['enabled']:
                print(" shutdown\n exit")
                continue
            print(" no shutdown")
            if i['description']: print(f" description {i['description']}")
            if i['speed'] != "Auto": print(f" speed {i['speed']}")
            if i['duplex'] != "Auto": print(f" duplex {i['duplex'].lower()}")
            if i['mode'] == "Access":
                print(f" switchport mode access\n switchport access vlan {i['access_vlan']}")
            else:
                print(" switchport mode trunk")
                if i['native_vlan']: print(f" switchport trunk native vlan {i['native_vlan']}")
                if i['allowed_vlans']: print(f" switchport trunk allowed vlan {i['allowed_vlans']}")
            print(" exit")
            
        for p in cfg['dhcp_pools']:
            print(f"ip dhcp pool {p['name']}\n network {p['network']} {p['mask']}")
            if p['gateway']: print(f" default-router {p['gateway']}")
            if p['dns']: print(f" dns-server {p['dns']}")
            print(" exit")
            
        print("end\nwrite memory")
        print("================================================\n")
    
    def ui_deploy_creds_toggle(self):
        """Toggles entry accessibility for the target device admin account."""
        method = self.ui_deploy_method_value.get()
        if method == "SSH":
            target_state = "normal" if self.ui_deploy_use_creds_var.get() else "disabled"
            self.ui_deploy_user.config(state=target_state)
            self.ui_deploy_pass.config(state=target_state)

    def ui_deploy_push(self):
        """Gathers parameters and hands deployment operations off to an independent worker thread."""
        method = self.ui_deploy_method_value.get()
        cfg = self.get_current_config_dict()
        
        use_creds = self.ui_deploy_use_creds_var.get()
        username = self.ui_deploy_user_value.get() if (use_creds and method == "SSH") else ""
        password = self.ui_deploy_pass_value.get() if (use_creds and method == "SSH") else ""
        
        execution_parameters = {
            "method": method,
            "cfg": cfg,
            "host": self.ui_deploy_host_value.get(),
            "port": self.ui_deploy_ssh_port_value.get(),
            "username": username,
            "password": password,
            "com_port": self.ui_deploy_com_value.get(),
            "baud": int(self.ui_deploy_baud_value.get()),
            "data_bits": self.ui_deploy_databits_value.get(),
            "stop_bits": self.ui_deploy_stopbits_value.get(),
            "parity": self.ui_deploy_parity_value.get(),
            "flow_control": self.ui_deploy_flow_value.get()
        }
        
        worker = threading.Thread(target=self._bg_deploy_execution, args=(execution_parameters,), daemon=True)
        worker.start()

    def _bg_deploy_execution(self, params):
        """Asynchronous deployment task running directly within a background thread context."""
        self.abort_flag = False
        method = params["method"]
        cfg = params["cfg"]
        
        if method == "SSH":
            print(f">>> Connecting via SSH to {params['host']}:{params['port']}...")
            client = connection.connect_ssh(
                host=params["host"], port=params["port"], 
                username=params["username"], password=params["password"]
            )
        else:
            print(f">>> Connecting via Serial to {params['com_port']} at {params['baud']} baud...")
            client = connection.connect_serial(
                port=params["com_port"], baud=params["baud"], data_bits=params["data_bits"], 
                stop_bits=params["stop_bits"], parity=params["parity"], flow_control=params["flow_control"]
            )
            
        self.active_connection = client
        if client:
            try:
                print(f">>> {method} Connection established successfully.")
                connection.bypass_initial_prompts(client, cfg['system']['enable_secret'])
                connection.apply_configuration(client, cfg)
                print(">>> Deployment configuration applied successfully.")
            except Exception as err:
                if self.abort_flag:
                    print(">>> User Abort acknowledged: Process killed.")
                else:
                    print(f"\n>>> WARNING: Exception occurring inside deployment script execution: {err}")
            finally:
                connection.disconnect(client)
                self.active_connection = None
        else:
            print(f"\n>>> WARNING: {method} Connection failed. Deployment routine aborted.")



    ##### UI Elements #####

    def create_widgets(self):
        # Tab widget
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True)
        self.notebook.bind("<<NotebookTabChanged>>", self.on_tab_change)

        # Tabs
        self.create_system_tab()
        self.create_users_tab()
        self.create_management_tab()
        self.create_vlans_tab()
        self.create_interfaces_tab()
        self.create_dhcp_tab()
        self.create_deploy_tab()

        # Menu strip
        self.create_menu()


    # Menu strip

    def create_menu(self):
        menubar=tk.Menu(self.root)
        file_menu=tk.Menu(menubar,tearoff=False)
        file_menu.add_command(label="Import Configuration...",command=self.import_config)
        file_menu.add_command(label="Export Configuration...",command=self.export_config)
        file_menu.add_separator()
        file_menu.add_command(label="Exit",command=self.root.destroy)
        menubar.add_cascade(label="File",menu=file_menu)
        self.root.config(menu=menubar)
    

    # Tabs

    def new_tab(self, title):
        frame = ttk.Frame(self.notebook)
        self.notebook.add(frame, text=title)
        return frame

    def create_system_tab(self):
        frame = self.new_tab("System")
        ttk.Label(frame, text="Hostname").grid(row=0, column=0, **GRID)
        self.ui_hostname_value = tk.StringVar()
        ttk.Entry(frame, textvariable=self.ui_hostname_value).grid(row=0, column=1, **GRID)
        ttk.Label(frame, text="Enable Secret").grid(row=1, column=0, **GRID)
        self.ui_enable_secret_value = tk.StringVar()
        ttk.Entry(frame, textvariable=self.ui_enable_secret_value).grid(row=1, column=1, **GRID)

    def create_users_tab(self):
        frame = self.new_tab("Users")
        top = ttk.Frame(frame); bottom = ttk.Frame(frame); left = ttk.Frame(top); right = ttk.Frame(top)
        top.grid(row=0, column=0, **NO_PAD_GRID); bottom.grid(row=1, column=0, **NO_PAD_GRID)
        left.grid(row=0, column=0, **NO_PAD_GRID); right.grid(row=0, column=1, **NO_PAD_GRID)
        self.ui_users = tk.Listbox(left, height=LIST_HEIGHT_SMALL)
        self.ui_users.grid(row=0, column=0, **GRID)
        self.ui_users.bind("<<ListboxSelect>>", self.ui_users_selected)
        ttk.Label(right, text="Username").grid(row=0, column=0, **GRID)
        self.ui_username_value = tk.StringVar(); ttk.Entry(right, textvariable=self.ui_username_value).grid(row=0, column=1, **GRID)
        ttk.Label(right, text="Password").grid(row=1, column=0, **GRID)
        self.ui_password_value = tk.StringVar(); ttk.Entry(right, textvariable=self.ui_password_value).grid(row=1, column=1, **GRID)
        ttk.Label(right, text="Privilege").grid(row=2, column=0, **GRID)
        self.ui_privilege_value = tk.StringVar(value="15")
        ttk.Spinbox(right, from_=0, to=15, width=4, textvariable=self.ui_privilege_value).grid(row=2, column=1, **GRID)
        ttk.Button(bottom, text="Add", command=self.ui_users_add).grid(row=0, column=0, **GRID)
        ttk.Button(bottom, text="Update", command=self.ui_users_update).grid(row=0, column=1, **GRID)
        ttk.Button(bottom, text="Delete", command=self.ui_users_delete).grid(row=0, column=2, **GRID)

    def create_management_tab(self):
        frame = self.new_tab("Management")
        ttk.Label(frame, text="Management VLAN").grid(row=0, column=0, **GRID)
        self.ui_m_vlan_value = tk.StringVar(value="1")
        ttk.Spinbox(frame, from_=1, to=4094, width=4, textvariable=self.ui_m_vlan_value).grid(row=0, column=1, **GRID)
        ttk.Label(frame, text="Management IP").grid(row=1, column=0, **GRID)
        self.ui_m_ip_value = tk.StringVar(); ttk.Entry(frame, textvariable=self.ui_m_ip_value).grid(row=1, column=1, **GRID)
        ttk.Label(frame, text="Subnet Mask").grid(row=2, column=0, **GRID)
        self.ui_subnet_mask_value = tk.StringVar(value="255.255.255.0"); ttk.Entry(frame, textvariable=self.ui_subnet_mask_value).grid(row=2, column=1, **GRID)
        ttk.Label(frame, text="Default Gateway").grid(row=3, column=0, **GRID)
        self.ui_default_gateway_value = tk.StringVar(); ttk.Entry(frame, textvariable=self.ui_default_gateway_value).grid(row=3, column=1, **GRID)
        ttk.Label(frame, text="DNS Server").grid(row=4, column=0, **GRID)
        self.ui_dns_server_value = tk.StringVar(); ttk.Entry(frame, textvariable=self.ui_dns_server_value).grid(row=4, column=1, **GRID)
        
        self.ui_exclude_ip_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(frame, text="Exclude Management IP from DHCP Pools", variable=self.ui_exclude_ip_var).grid(row=5, column=0, columnspan=2, **GRID)
        
        self.ui_enable_ssh_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(frame, text="Enable SSH Configuration", variable=self.ui_enable_ssh_var).grid(row=6, column=0, columnspan=2, **GRID)

    def create_vlans_tab(self):
        frame = self.new_tab("VLANs")
        top = ttk.Frame(frame); bottom = ttk.Frame(frame); left = ttk.Frame(top); right = ttk.Frame(top)
        top.grid(row=0, column=0, **NO_PAD_GRID); bottom.grid(row=1, column=0, **NO_PAD_GRID)
        left.grid(row=0, column=0, **NO_PAD_GRID); right.grid(row=0, column=1, **NO_PAD_GRID)
        self.ui_vlans = tk.Listbox(left, height=LIST_HEIGHT_SMALL)
        self.ui_vlans.grid(row=0, column=0, **GRID)
        self.ui_vlans.bind("<<ListboxSelect>>", self.ui_vlans_selected)
        ttk.Label(right, text="VLAN ID").grid(row=0, column=0, **GRID)
        self.ui_vlan_id_value = tk.StringVar(value="1")
        ttk.Spinbox(right, from_=1, to=4094, width=4, textvariable=self.ui_vlan_id_value).grid(row=0, column=1, **GRID)
        ttk.Label(right, text="Name").grid(row=1, column=0, **GRID)
        self.ui_vlan_name_value = tk.StringVar(); ttk.Entry(right, textvariable=self.ui_vlan_name_value).grid(row=1, column=1, **GRID)
        ttk.Button(bottom, text="Add", command=self.ui_vlans_add).grid(row=0, column=0, **GRID)
        ttk.Button(bottom, text="Update", command=self.ui_vlans_update).grid(row=0, column=1, **GRID)
        ttk.Button(bottom, text="Delete", command=self.ui_vlans_delete).grid(row=0, column=2, **GRID)

    def create_interfaces_tab(self):
        frame = self.new_tab("Interfaces")
        top = ttk.Frame(frame); bottom = ttk.Frame(frame); left = ttk.Frame(top); right = ttk.Frame(top)
        top.grid(row=0, column=0, **NO_PAD_GRID); bottom.grid(row=1, column=0, **NO_PAD_GRID)
        left.grid(row=0, column=0, **NO_PAD_GRID); right.grid(row=0, column=1, **NO_PAD_GRID)
        self.ui_interfaces = tk.Listbox(left, height=LIST_HEIGHT_BIG)
        self.ui_interfaces.grid(row=0, column=0, **GRID)
        self.ui_interfaces.bind("<<ListboxSelect>>", self.ui_interfaces_selected)
        ttk.Label(right, text="Port (e.g. Fa0/1)").grid(row=0, column=0, **GRID)
        self.ui_int_port_value = tk.StringVar(); ttk.Entry(right, textvariable=self.ui_int_port_value, width=15).grid(row=0, column=1, **GRID)
        ttk.Label(right, text="Description").grid(row=1, column=0, **GRID)
        self.ui_int_desc_value = tk.StringVar(); ttk.Entry(right, textvariable=self.ui_int_desc_value, width=15).grid(row=1, column=1, **GRID)
        self.ui_int_enabled_value = tk.BooleanVar(value=True); ttk.Checkbutton(right, text="Enabled", variable=self.ui_int_enabled_value).grid(row=2, column=0, columnspan=2, **GRID)
        ttk.Label(right, text="Speed").grid(row=3, column=0, **GRID)
        self.ui_int_speed_value = tk.StringVar(value="Auto"); ttk.Combobox(right, textvariable=self.ui_int_speed_value, values=["Auto", "10", "100", "1000"], width=12, state="readonly").grid(row=3, column=1, **GRID)
        ttk.Label(right, text="Duplex").grid(row=4, column=0, **GRID)
        self.ui_int_duplex_value = tk.StringVar(value="Auto"); ttk.Combobox(right, textvariable=self.ui_int_duplex_value, values=["Auto", "Half", "Full"], width=12, state="readonly").grid(row=4, column=1, **GRID)
        ttk.Label(right, text="Mode").grid(row=5, column=0, **GRID)
        self.ui_int_mode_value = tk.StringVar(value="Access"); self.ui_int_mode = ttk.Combobox(right, textvariable=self.ui_int_mode_value, values=["Access", "Trunk"], width=12, state="readonly")
        self.ui_int_mode.grid(row=5, column=1, **GRID); self.ui_int_mode.bind("<<ComboboxSelected>>", self.ui_interface_mode_toggle)
        ttk.Label(right, text="Access VLAN").grid(row=6, column=0, **GRID)
        self.ui_int_access_vlan_value = tk.StringVar(value="1"); self.ui_int_access_vlan = ttk.Spinbox(right, from_=1, to=4094, width=4, textvariable=self.ui_int_access_vlan_value); self.ui_int_access_vlan.grid(row=6, column=1, **GRID)
        ttk.Label(right, text="Native VLAN").grid(row=7, column=0, **GRID)
        self.ui_int_native_vlan_value = tk.StringVar(value="1"); self.ui_int_native_vlan = ttk.Spinbox(right, from_=1, to=4094, width=4, textvariable=self.ui_int_native_vlan_value, state="disabled"); self.ui_int_native_vlan.grid(row=7, column=1, **GRID)
        ttk.Label(right, text="Allowed VLANs").grid(row=8, column=0, **GRID)
        self.ui_int_allowed_vlans_value = tk.StringVar(value="All"); self.ui_int_allowed_vlans = ttk.Entry(right, textvariable=self.ui_int_allowed_vlans_value, width=15, state="disabled"); self.ui_int_allowed_vlans.grid(row=8, column=1, **GRID)
        ttk.Button(bottom, text="Add", command=self.ui_interfaces_add).grid(row=0, column=0, **GRID); ttk.Button(bottom, text="Update", command=self.ui_interfaces_update).grid(row=0, column=1, **GRID); ttk.Button(bottom, text="Delete", command=self.ui_interfaces_delete).grid(row=0, column=2, **GRID)

    def create_dhcp_tab(self):
        frame = self.new_tab("DHCP")
        top = ttk.Frame(frame); bottom = ttk.Frame(frame); left = ttk.Frame(top); right = ttk.Frame(top)
        top.grid(row=0, column=0, **NO_PAD_GRID); bottom.grid(row=1, column=0, **NO_PAD_GRID)
        left.grid(row=0, column=0, **NO_PAD_GRID); right.grid(row=0, column=1, **NO_PAD_GRID)
        self.ui_dhcp = tk.Listbox(left, height=LIST_HEIGHT_SMALL)
        self.ui_dhcp.grid(row=0, column=0, **GRID); self.ui_dhcp.bind("<<ListboxSelect>>", self.ui_dhcp_selected)
        ttk.Label(right, text="Pool Name").grid(row=0, column=0, **GRID); self.ui_dhcp_name_value = tk.StringVar(); ttk.Entry(right, textvariable=self.ui_dhcp_name_value).grid(row=0, column=1, **GRID)
        ttk.Label(right, text="Network IP").grid(row=1, column=0, **GRID); self.ui_dhcp_network_value = tk.StringVar(); ttk.Entry(right, textvariable=self.ui_dhcp_network_value).grid(row=1, column=1, **GRID)
        ttk.Label(right, text="Subnet Mask").grid(row=2, column=0, **GRID); self.ui_dhcp_mask_value = tk.StringVar(value="255.255.255.0"); ttk.Entry(right, textvariable=self.ui_dhcp_mask_value).grid(row=2, column=1, **GRID)
        ttk.Label(right, text="Default Gateway").grid(row=3, column=0, **GRID); self.ui_dhcp_gateway_value = tk.StringVar(); ttk.Entry(right, textvariable=self.ui_dhcp_gateway_value).grid(row=3, column=1, **GRID)
        ttk.Label(right, text="DNS Server").grid(row=4, column=0, **GRID); self.ui_dhcp_dns_value = tk.StringVar(); ttk.Entry(right, textvariable=self.ui_dhcp_dns_value).grid(row=4, column=1, **GRID)
        ttk.Button(bottom, text="Add", command=self.ui_dhcp_add).grid(row=0, column=0, **GRID); ttk.Button(bottom, text="Update", command=self.ui_dhcp_update).grid(row=0, column=1, **GRID); ttk.Button(bottom, text="Delete", command=self.ui_dhcp_delete).grid(row=0, column=2, **GRID)

    def create_deploy_tab(self):
        frame = self.new_tab("Deploy")
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(0, weight=1)
        left_panel = ttk.Frame(frame)
        left_panel.grid(row=0, column=0, sticky="nwe", padx=4, pady=4)
        right_panel = ttk.Frame(frame)
        right_panel.grid(row=0, column=1, sticky="nsew", padx=4, pady=4)
        right_panel.columnconfigure(0, weight=1)
        right_panel.rowconfigure(1, weight=1)
        
        method_frame = ttk.LabelFrame(left_panel, text="Connection Method")
        method_frame.grid(row=0, column=0, **GRID_WE)
        self.ui_deploy_method_value = tk.StringVar(value="SSH")
        ttk.Radiobutton(method_frame, text="SSH", variable=self.ui_deploy_method_value, value="SSH", command=self.ui_deploy_method_toggle).grid(row=0, column=0, **GRID)
        ttk.Radiobutton(method_frame, text="Serial", variable=self.ui_deploy_method_value, value="Serial", command=self.ui_deploy_method_toggle).grid(row=0, column=1, **GRID)
        
        conn_frame = ttk.LabelFrame(left_panel, text="Target Device Details")
        conn_frame.grid(row=1, column=0, **GRID_WE)
        
        ttk.Label(conn_frame, text="Host/IP").grid(row=0, column=0, **GRID)
        self.ui_deploy_host_value = tk.StringVar()
        self.ui_deploy_host = ttk.Entry(conn_frame, textvariable=self.ui_deploy_host_value)
        self.ui_deploy_host.grid(row=0, column=1, **GRID)
        
        self.ui_deploy_use_creds_var = tk.BooleanVar(value=False)
        self.ui_deploy_creds_chk = ttk.Checkbutton(conn_frame, text="Use Credentials", variable=self.ui_deploy_use_creds_var, command=self.ui_deploy_creds_toggle)
        self.ui_deploy_creds_chk.grid(row=1, column=0, columnspan=2, **GRID)
        
        ttk.Label(conn_frame, text="Username").grid(row=2, column=0, **GRID)
        self.ui_deploy_user_value = tk.StringVar()
        self.ui_deploy_user = ttk.Entry(conn_frame, textvariable=self.ui_deploy_user_value)
        self.ui_deploy_user.grid(row=2, column=1, **GRID)
        
        ttk.Label(conn_frame, text="Password").grid(row=3, column=0, **GRID)
        self.ui_deploy_pass_value = tk.StringVar()
        self.ui_deploy_pass = ttk.Entry(conn_frame, textvariable=self.ui_deploy_pass_value)
        self.ui_deploy_pass.grid(row=3, column=1, **GRID)
        
        ttk.Label(conn_frame, text="SSH Port").grid(row=4, column=0, **GRID)
        self.ui_deploy_ssh_port_value = tk.IntVar(value=22)
        self.ui_deploy_ssh_port = ttk.Spinbox(conn_frame, from_=1, to=65535, textvariable=self.ui_deploy_ssh_port_value, width=18)
        self.ui_deploy_ssh_port.grid(row=4, column=1, **GRID)
        
        ttk.Label(conn_frame, text="COM Port").grid(row=5, column=0, **GRID)
        self.ui_deploy_com_value = tk.StringVar(value="COM1")
        self.ui_deploy_com = ttk.Entry(conn_frame, textvariable=self.ui_deploy_com_value)
        self.ui_deploy_com.grid(row=5, column=1, **GRID)
        
        ttk.Label(conn_frame, text="Baud Rate").grid(row=6, column=0, **GRID)
        self.ui_deploy_baud_value = tk.StringVar(value="9600")
        self.ui_deploy_baud = ttk.Spinbox(conn_frame, from_=1, to=921600, textvariable=self.ui_deploy_baud_value, width=17, state="readonly")
        self.ui_deploy_baud.grid(row=6, column=1, **GRID)
        
        ttk.Label(conn_frame, text="Data Bits").grid(row=7, column=0, **GRID)
        self.ui_deploy_databits_value = tk.StringVar(value="8")
        self.ui_deploy_databits = ttk.Spinbox(conn_frame, from_=0, to=9, textvariable=self.ui_deploy_databits_value, width=17, state="readonly")
        self.ui_deploy_databits.grid(row=7, column=1, **GRID)
        
        ttk.Label(conn_frame, text="Stop Bits").grid(row=8, column=0, **GRID)
        self.ui_deploy_stopbits_value = tk.StringVar(value="1")
        self.ui_deploy_stopbits = ttk.Spinbox(conn_frame, textvariable=self.ui_deploy_stopbits_value, values=["1", "1.5", "2"], width=17, state="readonly")
        self.ui_deploy_stopbits.grid(row=8, column=1, **GRID)
        
        ttk.Label(conn_frame, text="Parity").grid(row=9, column=0, **GRID)
        self.ui_deploy_parity_value = tk.StringVar(value="None")
        self.ui_deploy_parity = ttk.Combobox(conn_frame, textvariable=self.ui_deploy_parity_value, values=["None", "Even", "Odd", "Mark", "Space"], width=17, state="readonly")
        self.ui_deploy_parity.grid(row=9, column=1, **GRID)
        
        ttk.Label(conn_frame, text="Flow Control").grid(row=10, column=0, **GRID)
        self.ui_deploy_flow_value = tk.StringVar(value="None")
        self.ui_deploy_flow = ttk.Combobox(conn_frame, textvariable=self.ui_deploy_flow_value, values=["None", "XON/XOFF", "RTS/CTS", "DSR/DTR"], width=17, state="readonly")
        self.ui_deploy_flow.grid(row=10, column=1, **GRID)
        
        btn_frame = ttk.Frame(left_panel)
        btn_frame.grid(row=2, column=0, pady=(10, 0), sticky="we")
        btn_frame.columnconfigure(0, weight=1); btn_frame.columnconfigure(1, weight=1)
        ttk.Button(btn_frame, text="Generate Config", command=self.ui_deploy_generate).grid(row=0, column=0, padx=(0, 2), sticky="we")
        ttk.Button(btn_frame, text="Deploy Configuration", command=self.ui_deploy_push).grid(row=0, column=1, padx=(2, 0), sticky="we")
        
        reset_frame = ttk.LabelFrame(left_panel, text="Reset Switch")
        reset_frame.grid(row=3, column=0, pady=(10, 0), sticky="we")
        reset_frame.columnconfigure(0, weight=1); reset_frame.columnconfigure(1, weight=1)
        
        ttk.Label(reset_frame, text="Enable Secret").grid(row=0, column=0, **GRID)
        self.ui_reset_secret_value = tk.StringVar()
        self.ui_reset_secret = ttk.Entry(reset_frame, textvariable=self.ui_reset_secret_value)
        self.ui_reset_secret.grid(row=0, column=1, **GRID)
        
        self.ui_reset_custom_admin_var = tk.BooleanVar(value=False)
        self.ui_reset_admin_chk = ttk.Checkbutton(reset_frame, text="Use Credentials", variable=self.ui_reset_custom_admin_var, command=self.ui_reset_admin_toggle)
        self.ui_reset_admin_chk.grid(row=1, column=0, columnspan=2, **GRID)
        
        ttk.Label(reset_frame, text="Admin User").grid(row=2, column=0, **GRID)
        self.ui_reset_user_value = tk.StringVar()
        self.ui_reset_user = ttk.Entry(reset_frame, textvariable=self.ui_reset_user_value, state="disabled")
        self.ui_reset_user.grid(row=2, column=1, **GRID)
        
        ttk.Label(reset_frame, text="Admin Pass").grid(row=3, column=0, **GRID)
        self.ui_reset_pass_value = tk.StringVar()
        self.ui_reset_pass = ttk.Entry(reset_frame, textvariable=self.ui_reset_pass_value, state="disabled")
        self.ui_reset_pass.grid(row=3, column=1, **GRID)
        
        ttk.Button(reset_frame, text="Factory Reset Switch", command=self.ui_deploy_reset_action).grid(row=4, column=0, columnspan=2, pady=(5, 2), sticky="we")

        tk.Button(left_panel, text="Abort Connection", command=self.ui_deploy_abort_action, fg="#ff2222").grid(row=4, column=0, pady=(15, 0), sticky="we")
        
        ttk.Label(right_panel, text="Deployment Log:").grid(row=0, column=0, sticky="w", pady=(0, 4))
        self.ui_deploy_log = tk.Text(right_panel, state="disabled", background="#000000", foreground="#00ff00", wrap="word")
        self.ui_deploy_log.grid(row=1, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(right_panel, orient="vertical", command=self.ui_deploy_log.yview)
        scrollbar.grid(row=1, column=1, sticky="ns")
        self.ui_deploy_log.config(yscrollcommand=scrollbar.set)
        
        self.ui_deploy_method_toggle()

    def ui_reset_admin_toggle(self):
        """Toggles entry accessibility for admin accounts during clear logic."""
        target_state = "normal" if self.ui_reset_custom_admin_var.get() else "disabled"
        self.ui_reset_user.config(state=target_state)
        self.ui_reset_pass.config(state=target_state)

    def ui_deploy_reset_action(self):
        """Gathers parameters and hands reset operations off to an independent worker thread."""
        method = self.ui_deploy_method_value.get()
        enable_secret = self.ui_reset_secret_value.get()
        
        if self.ui_reset_custom_admin_var.get():
            user = self.ui_reset_user_value.get()
            password = self.ui_reset_pass_value.get()
        else:
            user = self.ui_deploy_user_value.get()
            password = self.ui_deploy_pass_value.get()
            
        execution_parameters = {
            "method": method,
            "enable_secret": enable_secret,
            "username": user,
            "password": password,
            "host": self.ui_deploy_host_value.get(),
            "port": self.ui_deploy_ssh_port_value.get(),
            "com_port": self.ui_deploy_com_value.get(),
            "baud": int(self.ui_deploy_baud_value.get()),
            "data_bits": self.ui_deploy_databits_value.get(),
            "stop_bits": self.ui_deploy_stopbits_value.get(),
            "parity": self.ui_deploy_parity_value.get(),
            "flow_control": self.ui_deploy_flow_value.get()
        }
        
        worker = threading.Thread(target=self._bg_reset_execution, args=(execution_parameters,), daemon=True)
        worker.start()

    def _bg_reset_execution(self, params):
        """Asynchronous execution task running directly within a background thread context."""
        self.abort_flag = False
        if params["method"] == "SSH":
            print(f">>> Establishing SSH access connection to {params['host']}:{params['port']}...")
            client = connection.connect_ssh(
                host=params["host"], port=params["port"], 
                username=params["username"], password=params["password"]
            )
            is_serial = False
        else:
            print(f">>> Launching Serial line link on {params['com_port']} at {params['baud']}...")
            client = connection.connect_serial(
                port=params["com_port"], baud=params["baud"], data_bits=params["data_bits"],
                stop_bits=params["stop_bits"], parity=params["parity"], flow_control=params["flow_control"]
            )
            is_serial = True

        self.active_connection = client
        if client:
            try:
                connection.factory_reset_and_wait(client, params["enable_secret"], is_serial=is_serial)
            except Exception as err:
                if self.abort_flag:
                    print(">>> User Abort acknowledged: Process killed.")
                else:
                    print(f"\n>>> WARNING: Exception occurring inside reset script execution: {err}")
            finally:
                connection.disconnect(client)
                self.active_connection = None
        else:
            print("\n>>> WARNING: Target link could not be opened. Reset routine aborted.")


if __name__ == "__main__":
    root = tk.Tk()
    app = MainWindow(root)
    root.mainloop()