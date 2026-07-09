import paramiko
import serial
import time

########## CONNECTION MANAGEMENT ##########

def connect_ssh(host: str, port: int, username: str, password: str):
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    
    try:
        client.connect(
            hostname=host, port=port, username=username, password=password, 
            look_for_keys=False, allow_agent=False, timeout=10
        )
        shell = client.invoke_shell()
        print(f">>> SSH connection succeeded! (host: {host})")
        return shell
        
    except paramiko.AuthenticationException:
        print(">>> WARNING: SSH Authentication failed: Invalid username or password.")
        return None
    except Exception as e:
        print(f">>> WARNING: SSH Connection failed: {e}")
        return None

def connect_serial(port: str, baud: int, data_bits: str = "8", stop_bits: str = "1", parity: str = "None", flow_control: str = "None"):
    parity_map = {"None": serial.PARITY_NONE, "Even": serial.PARITY_EVEN, "Odd": serial.PARITY_ODD, "Mark": serial.PARITY_MARK, "Space": serial.PARITY_SPACE}
    stop_map = {"1": serial.STOPBITS_ONE, "1.5": serial.STOPBITS_ONE_POINT_FIVE, "2": serial.STOPBITS_TWO}
    data_map = {"5": serial.FIVEBITS, "6": serial.SIXBITS, "7": serial.SEVENBITS, "8": serial.EIGHTBITS}

    try:
        ser = serial.Serial(
            port=port, baudrate=baud, bytesize=data_map.get(data_bits, serial.EIGHTBITS),
            parity=parity_map.get(parity, serial.PARITY_NONE), stopbits=stop_map.get(stop_bits, serial.STOPBITS_ONE),
            xonxoff=(flow_control == "XON/XOFF"), rtscts=(flow_control == "RTS/CTS"), dsrdtr=(flow_control == "DSR/DTR"), timeout=2
        )
        
        if ser.is_open:
            print(f">>> Serial connection succeeded! (port:{port})")
            return ser
            
    except serial.SerialException as e:
        print(f">>> WARNING: Serial Connection failed to open port {port}: {e}")
        return None
    except Exception as e:
        print(f">>> WARNING: An unexpected error occurred: {e}")
        return None

def disconnect(conn):
    """Safely closes either a Serial or SSH connection."""
    if not conn:
        return
    if isinstance(conn, serial.Serial) and conn.is_open:
        conn.close()
        print(">>> Serial connection closed.")
    elif hasattr(conn, 'close'):
        conn.close()
        print(">>> SSH connection closed.")


########## UNIFIED I/O HELPERS ##########

def write_data(conn, data: bytes):
    """Writes data to either Serial or SSH connection."""
    if isinstance(conn, serial.Serial):
        conn.write(data)
    else:
        conn.send(data)

def read_data_chunk(conn):
    """Reads available data from either Serial or SSH connection."""
    if isinstance(conn, serial.Serial):
        if conn.in_waiting > 0:
            return conn.read(conn.in_waiting).decode('utf-8', errors='ignore')
    else:
        if conn.recv_ready():
            return conn.recv(65535).decode('utf-8', errors='ignore')
    return ""

def send_command(conn, command, wait_time=0.5):
    """Sends a command to the switch via SSH or Serial and reads the response."""
    write_data(conn, (command + '\r\n').encode('utf-8'))
    time.sleep(wait_time) 
    
    output = ""
    retry_count = 0
    # Keep reading until data stops flowing for a short duration to handle network latency
    while retry_count < 3:
        chunk = read_data_chunk(conn)
        if chunk:
            output += chunk
            retry_count = 0  # Reset timer if we got data
            time.sleep(0.1)  # Brief pause to let more streaming data arrive
        else:
            time.sleep(0.1)
            retry_count += 1
        
    if output:
        # Normalize carriage returns so the Tkinter Text widget renders lines cleanly
        output = output.replace('\r\r\n', '\n').replace('\r\n', '\n').replace('\r', '\n')
        print(output, end="") # Send directly to redirected stdout log
    
    if "% Invalid input" in output or "% Incomplete command" in output:
        print(f"\n>>> WARNING: Switch rejected command: '{command}'")
        
    return output


########## CONFIGURATION LOGIC ##########

def factory_reset(conn, enable_secret=""):
    """
    Erases the startup configuration, deletes the VLAN database, 
    reloads the switch, and waits for it to come back online.
    """
    print("\n>>> TASK: Starting factory reset...")
    
    # Enter Privileged EXEC mode
    send_command(conn, "enable", wait_time=1)
    if enable_secret:
        send_command(conn, enable_secret, wait_time=1)
        
    # 1. Erase startup config
    print(">>> Erasing startup-config...")
    write_data(conn, b"write erase\r\n")
    time.sleep(1)
    write_data(conn, b"\r\n") # Confirm prompt
    time.sleep(2)
    
    # 2. Delete VLAN database (standard for a full wipe)
    print(">>> Deleting vlan.dat...")
    write_data(conn, b"delete flash:vlan.dat\r\n")
    time.sleep(1)
    write_data(conn, b"\r\n") # Confirm filename
    time.sleep(1)
    write_data(conn, b"\r\n") # Confirm deletion
    time.sleep(2)
    
    # 3. Reload the switch
    print(">>> Issuing reload command...")
    write_data(conn, b"reload\r\n")
    time.sleep(2)
    
    # Read the buffer to intercept the "save config?" prompt if it appears
    chunk = read_data_chunk(conn)
    if "System configuration has been modified" in chunk or "Save?" in chunk:
        print(">>> Bypassing save prompt...")
        write_data(conn, b"no\r\n")
        time.sleep(1)
        chunk += read_data_chunk(conn)
        
    # Confirm the actual reload
    if "Proceed with reload" in chunk:
        write_data(conn, b"\r\n")
    else:
        # Send confirmation just in case the buffer chunk missed it
        write_data(conn, b"\r\n")
        
    print(">>> Switch is reloading. This usually takes 3 to 5 minutes...")
    
    # 4. Wait for the switch to finish rebooting
    start_time = time.time()
    timeout_seconds = 420  # 7-minute maximum timeout
    
    while time.time() - start_time < timeout_seconds:
        chunk = read_data_chunk(conn)
        if chunk:
            print(chunk, end="")
            chunk_lower = chunk.lower()
            
            # Look for standard indicators that the switch OS has loaded
            if ("initial configuration dialog" in chunk_lower or 
                "press return to get started" in chunk_lower or 
                "terminate autoinstall" in chunk_lower):
                
                print("\n>>> Switch has finished reloading!")
                return True
                
        time.sleep(1)
        
    print("\n>>> WARNING: Timed out waiting for switch to reload. It may still be booting.")
    return False

def factory_reset_and_wait(conn, enable_secret="", is_serial=True):
    """
    Erases startup config, clears vlan database, executes reload,
    and watches console/timeout streams without blocking.
    """
    print("\n>>> TASK: Initiating factory reset sequence...")
    
    # 1. Access privileged EXEC mode
    write_data(conn, b"enable\r\n")
    time.sleep(1)
    if enable_secret:
        write_data(conn, f"{enable_secret}\r\n".encode('utf-8'))
        time.sleep(1)
        
    # Clear any residual buffer data
    read_data_chunk(conn)

    # 2. Erase Startup Config
    print(">>> Erasing Startup Config...")
    write_data(conn, b"write erase\r\n")
    time.sleep(1.5)
    write_data(conn, b"\r\n")  # Confirm step
    time.sleep(2)
    print(read_data_chunk(conn))

    # 3. Delete VLAN Database
    print(">>> Deleting vlan.dat...")
    write_data(conn, b"delete flash:vlan.dat\r\n")
    time.sleep(1.5)
    write_data(conn, b"\r\n")  # Confirm filename
    time.sleep(1.5)
    write_data(conn, b"\r\n")  # Confirm deletion
    time.sleep(2)
    print(read_data_chunk(conn))

    # 4. Trigger Reload
    print(">>> Reloading switch...")
    write_data(conn, b"reload\r\n")
    time.sleep(2)
    
    # Intercept potential "System configuration has been modified. Save?" prompt
    reload_prompt_buffer = read_data_chunk(conn)
    print(reload_prompt_buffer)
    if "save?" in reload_prompt_buffer.lower() or "modified" in reload_prompt_buffer.lower():
        print(">>> Bypassing save prompt...")
        write_data(conn, b"no\r\n")
        time.sleep(1.5)
        reload_prompt_buffer = read_data_chunk(conn)
        print(reload_prompt_buffer)

    # Confirm the actual reload step
    write_data(conn, b"\r\n")
    print("\n>>> Reload confirmed. Device is now rebooting...")

    # 5. Wait for reload to complete
    if not is_serial:
        # SSH session terminates automatically upon reload
        print(">>> SSH Connection disconnected as expected. Monitoring reboot via timer (~3 minutes)...")
        for remaining in range(18, 0, -1):
            print(f">>> Reloading... approximately {remaining * 10} seconds remaining.")
            time.sleep(10)
        print(">>> Reload window finished. Try reconnecting now.")
        return

    # If using Serial connection, dynamically stream boot messages directly to the logs
    print(">>> Monitoring serial boot sequence live...")
    boot_log_accumulator = ""
    start_time = time.time()
    timeout_limit = 360  # 6-minute maximum safeguard timeout

    while time.time() - start_time < timeout_limit:
        chunk = read_data_chunk(conn)
        if chunk:
            print(chunk, end="")
            boot_log_accumulator += chunk
            
            # Detect common post-boot indicators
            if ("press return to get started" in boot_log_accumulator.lower() or 
                    "initial configuration dialog" in boot_log_accumulator.lower()):
                print("\n\n>>> Switch has finished reloading completely and is ready for use!")
                break
        time.sleep(1)

def bypass_initial_prompts(conn, enable_secret, timeout=20):
    """Watches the buffer for initial setup prompts and bypasses them (works for SSH & Serial)."""
    print("\n>>> TASK: Checking for initial setup dialogs")
    start_time = time.time()
    buffer = ""
    
    write_data(conn, b'\r\n')
    time.sleep(1)
    
    while time.time() - start_time < timeout:
        chunk = read_data_chunk(conn)
        if chunk:
            # Normalize carriage returns here too for the live streams
            chunk = chunk.replace('\r\r\n', '\n').replace('\r\n', '\n').replace('\r', '\n')
            buffer += chunk
            print(chunk, end="") 
            
            # 1. Initial config wizard
            if "initial configuration dialog? [yes/no]" in buffer.lower():
                print("\n>>> Bypassing setup dialog...")
                write_data(conn, b'no\r\n')
                buffer = "" 
                time.sleep(2)
                
            # 2. Autoinstall prompt
            elif "terminate autoinstall? [yes/no]" in buffer.lower():
                print("\n>>> Bypassing autoinstall...")
                write_data(conn, b'yes\r\n')
                buffer = ""
                time.sleep(2)
                
            # 3. Mandatory Enable Secret Prompt
            elif "enter enable secret:" in buffer.lower():
                print("\n>>> Sending compliant enable secret...")
                write_data(conn, f"{enable_secret}\r\n".encode('utf-8'))
                buffer = ""
                time.sleep(2)

            # 4. Mandatory Enable Secret Confirmation Prompt
            elif "confirm enable secret:" in buffer.lower():
                print("\n>>> Confirming enable secret...")
                write_data(conn, f"{enable_secret}\r\n".encode('utf-8'))
                buffer = ""
                time.sleep(2)
                
            # 5. Press RETURN to get started
            elif "press return to get started" in buffer.lower():
                write_data(conn, b'\r\n')
                buffer = ""
                time.sleep(1)
                
            # 6. Standard prompt reached (Dynamic Hostname Support)
            elif buffer.strip().endswith(">") or buffer.strip().endswith("#"):
                print("\n>>> Standard prompt reached successfully.")
                return True
                
        time.sleep(0.5)
        
    print("\n>>> WARNING: Timed out waiting for standard prompt.")
    return False

def apply_configuration(conn, config):
    """
    Takes a connection object and an aligned config dictionary layout.
    Processes settings sequentially directly matching UI schemas.
    """
    print("\n>>> TASK: Starting configuration process")
    
    system = config.get('system', {})
    enable_secret = system.get('enable_secret', '')
    hostname = system.get('hostname', '')
    
    send_command(conn, "enable")
    if enable_secret:
        send_command(conn, enable_secret)
        
    send_command(conn, "configure terminal")
    
    # System Config
    if hostname:
        send_command(conn, f"hostname {hostname}")
    if enable_secret:
        send_command(conn, f"enable secret {enable_secret}")
        
    # Users Config
    for user in config.get('users', []):
        username = user.get('username')
        password = user.get('password')
        priv = user.get('privilege', 15)
        if username and password:
            send_command(conn, f"username {username} privilege {priv} secret {password}")
        
    # Management Settings
    mgmt = config.get('management', {})
    mgmt_vlan = mgmt.get('vlan')
    mgmt_ip = mgmt.get('ip')
    mgmt_mask = mgmt.get('subnet_mask')
    dg = mgmt.get('default_gateway')
    dns = mgmt.get('dns_server')
    
    if mgmt_vlan and mgmt_ip and mgmt_mask:
        send_command(conn, f"interface vlan {mgmt_vlan}")
        send_command(conn, f"ip address {mgmt_ip} {mgmt_mask}")
        send_command(conn, "no shutdown")
        send_command(conn, "exit")
        
    if dg:
        send_command(conn, f"ip default-gateway {dg}")
    if dns:
        send_command(conn, f"ip name-server {dns}")

    # Toggle management IP reservation from DHCP
    if mgmt_ip and mgmt.get('exclude_ip', True):
        print(f">>> Excluding switch management IP ({mgmt_ip}) from DHCP pools...")
        send_command(conn, f"ip dhcp excluded-address {mgmt_ip}")

    # Toggle SSH configuration future allowance
    if mgmt.get('enable_ssh', False):
        print(">>> Enabling SSH Service on the device...")
        send_command(conn, "ip domain name local.lan")
        send_command(conn, "crypto key generate rsa modulus 2048")
        send_command(conn, "line vty 0 15")
        send_command(conn, "login local")
        send_command(conn, "transport input ssh")
        send_command(conn, "exit")

    # VLANs Config
    for vlan in config.get('vlans', []):
        vlan_id = vlan.get('id')
        vlan_name = vlan.get('name')
        if vlan_id:
            send_command(conn, f"vlan {vlan_id}")
            if vlan_name:
                send_command(conn, f"name {vlan_name}")
            send_command(conn, "exit")

    # Interfaces Config
    for intf in config.get('interfaces', []):
        port = intf.get('port')
        if not port:
            continue
            
        send_command(conn, f"interface {port}")
        
        if not intf.get('enabled', True):
            send_command(conn, "shutdown")
            send_command(conn, "exit")
            continue 
        else:
            send_command(conn, "no shutdown")
            
        if intf.get('description'):
            send_command(conn, f"description {intf['description']}")
            
        speed = intf.get('speed', 'Auto')
        if speed != 'Auto':
            send_command(conn, f"speed {speed}")
            
        duplex = intf.get('duplex', 'Auto')
        if duplex != 'Auto':
            send_command(conn, f"duplex {duplex.lower()}")
            
        mode = intf.get('mode', 'Access')
        if mode == 'Access':
            send_command(conn, "switchport mode access")
            if intf.get('access_vlan'):
                send_command(conn, f"switchport access vlan {intf['access_vlan']}")
        elif mode == 'Trunk':
            send_command(conn, "switchport mode trunk")
            if intf.get('native_vlan'):
                send_command(conn, f"switchport trunk native vlan {intf['native_vlan']}")
            if intf.get('allowed_vlans'):
                send_command(conn, f"switchport trunk allowed vlan {intf['allowed_vlans']}")

        send_command(conn, "exit")

    # DHCP Pools Config
    for pool in config.get('dhcp_pools', []):
        name = pool.get('name')
        network = pool.get('network')
        mask = pool.get('mask')
        gateway = pool.get('gateway')
        dns_srv = pool.get('dns')
        
        if name and network and mask:
            send_command(conn, f"ip dhcp pool {name}")
            send_command(conn, f"network {network} {mask}")
            if gateway:
                send_command(conn, f"default-router {gateway}")
            if dns_srv:
                send_command(conn, f"dns-server {dns_srv}")
            send_command(conn, "exit")

    print("\n>>> Saving configuration...")
    send_command(conn, "end") 
    send_command(conn, "write memory", wait_time=3) 
    print(">>> Configuration complete!")


########## UTILITIES FOR UI ##########

def is_valid_stratix_password(password):
    """Keep this so your UI can use it to validate text inputs before running the config."""
    if len(password) < 10 or len(password) > 32: return False
    if "cisco" in password.lower(): return False
    if not any(c.isupper() for c in password): return False
    if not any(c.islower() for c in password): return False
    if not any(c.isdigit() for c in password): return False
    return True