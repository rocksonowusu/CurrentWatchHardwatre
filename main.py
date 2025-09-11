import time
from relay_control import RelayController
from current_sensor import CurrentSensor
import device_config as cfg
from gsm_handler import GSMHandler
from indicator import Indicator
from http_handler import HTTPHandler
from wifi_handler import WiFiHandler

# Initialize components
relay = RelayController()
sensor_kitchen = CurrentSensor(cfg.Current_Sensor_Kitchen_Pin)
sensor_living = CurrentSensor(cfg.Current_Sensor_Living_Pin)
gsm = GSMHandler()
indicator = Indicator()
http_handler = HTTPHandler()
wifi = WiFiHandler()

wifi.relay = relay
gsm.relay = relay

COMMAND_CHECK_INTERVAL = 1  # Check for commands every 1 second
STATUS_UPDATE_INTERVAL = 1  # Send status every 1 second
MONITORING_INTERVAL = 0.5   # Monitor sensors every 500ms for faster response

user_phone_numbers = set()
# Add this global variable
live_sms_buffer = []

# Fallback phone number for emergency alerts (when no user phone is available)
FALLBACK_PHONE_NUMBER = "+2335575333568"

print(f"Controller ID: {cfg.CONTROLLER_ID}")
print("Zero offset test voltage (should be ~2.5V if powered from 5V):", sensor_kitchen.read_voltage())

KITCHEN_OVR = 3.5
KITCHEN_SHORT = 6.0
LIVING_OVR = 3.5
LIVING_SHORT = 6.0

relay_locked = {
    "kitchen": False,
    "living": False
}

# Add user intent and safety state tracking - MODIFIED for auto-start
device_states = {
    "kitchen": {
        "user_intended_state": True,   # Start with user wanting it ON
        "fault_detected": False,       # Is there currently a fault?
        "last_user_command": "ON",     # Set initial command to ON
        "safe_to_operate": True        # Overall safety status
    },
    "living": {
        "user_intended_state": True,   # Start with user wanting it ON
        "fault_detected": False, 
        "last_user_command": "ON",     # Set initial command to ON
        "safe_to_operate": True
    }
}

previous_fault_states = {
    "kitchen": {
        "short_circuit": False,
        "overload": False
    },
    "living": {
        "short_circuit": False,  
        "overload": False
    }
}

# Enhanced lockout system for both short circuit and overload
lockout_system = {
    "kitchen": {
        "short_circuit": {"active": False, "start_time": None},
        "overload": {"active": False, "start_time": None}
    },
    "living": {
        "short_circuit": {"active": False, "start_time": None},
        "overload": {"active": False, "start_time": None}
    }
}

SHORT_CIRCUIT_LOCKOUT_DURATION = 300  # Locked 5 minutes for short circuit
OVERLOAD_LOCKOUT_DURATION = 120       # Locked 2 minutes for overload

DEVICE_MAP = {
    'kitchen': 'kitchen',
    'living': 'living',
    'light1': 'light1',
    'light2': 'light2',
    'fan': 'fan'
}

# Track failed commands to avoid infinite retries
failed_commands = set()

# Add system state tracking for indicator control
system_has_faults = False  # Global flag to track if any faults exist

def send_dual_alert(device, alert_type, message):
    """Fixed dual alert sending"""
    try:
        # Get phone numbers to alert
        phones_to_alert = list(user_phone_numbers) if user_phone_numbers else [FALLBACK_PHONE_NUMBER]
        
        print(f"Sending alerts to {len(phones_to_alert)} phone(s)")
        
        # Send SMS alerts
        for phone_number in phones_to_alert:
            success = send_reliable_sms(phone_number, message, max_retries=2)
            if success:
                print(f"Alert SMS sent to {phone_number}")
            else:
                print(f"FAILED to send alert SMS to {phone_number}")
        
        # Send HTTP alert if WiFi connected
        if wifi.is_connected():
            http_handler.send_alert(device, alert_type, message)
            print(f"HTTP Alert sent: {alert_type} for {device}")
            
    except Exception as e:
        print(f"Error sending dual alert: {e}")

def activate_lockout(device, lockout_type):
    """Activate lockout for specific device and type"""
    if device in lockout_system and lockout_type in lockout_system[device]:
        lockout_system[device][lockout_type]["active"] = True
        lockout_system[device][lockout_type]["start_time"] = time.time()
        
        duration = SHORT_CIRCUIT_LOCKOUT_DURATION if lockout_type == "short_circuit" else OVERLOAD_LOCKOUT_DURATION
        print(f"{device.upper()} LOCKED for {duration}s due to {lockout_type.replace('_', ' ')}")

def clear_expired_lockout(device, lockout_type):
    """Clear expired lockout for specific device and type"""
    if device in lockout_system and lockout_type in lockout_system[device]:
        lockout_info = lockout_system[device][lockout_type]
        if lockout_info["active"] and lockout_info["start_time"]:
            duration = SHORT_CIRCUIT_LOCKOUT_DURATION if lockout_type == "short_circuit" else OVERLOAD_LOCKOUT_DURATION
            elapsed = time.time() - lockout_info["start_time"]
            if elapsed >= duration:
                lockout_info["active"] = False
                lockout_info["start_time"] = None
                print(f"{device.upper()} {lockout_type.replace('_', ' ')} lockout expired and cleared!")
                return True
    return False

def is_any_lockout_active(device):
    """Check if device has any active lockout (short circuit or overload)"""
    if device not in lockout_system:
        return False, 0, None
    
    # Check short circuit lockout first (higher priority)
    short_info = lockout_system[device]["short_circuit"]
    if short_info["active"] and short_info["start_time"]:
        elapsed = time.time() - short_info["start_time"]
        if elapsed < SHORT_CIRCUIT_LOCKOUT_DURATION:
            return True, SHORT_CIRCUIT_LOCKOUT_DURATION - elapsed, "short_circuit"
    
    # Check overload lockout
    overload_info = lockout_system[device]["overload"]
    if overload_info["active"] and overload_info["start_time"]:
        elapsed = time.time() - overload_info["start_time"]
        if elapsed < OVERLOAD_LOCKOUT_DURATION:
            return True, OVERLOAD_LOCKOUT_DURATION - elapsed, "overload"
    
    return False, 0, None

def handle_fault_state_change(device, fault_type, current_fault_state):
    """Only send alerts when fault state CHANGES"""
    previous_state = previous_fault_states[device][fault_type]
    
    # Only send alert if fault state changed from False to True
    if current_fault_state and not previous_state:
        print(f"NEW FAULT: {device} - {fault_type}")
        
        # Manual capitalization for MicroPython compatibility
        device_str = str(device) if device else "unknown"
        device_name = device_str[0].upper() + device_str[1:] if len(device_str) > 0 else "Unknown"
        
        # Send the dual alert for NEW faults only
        if fault_type == "short_circuit":
            send_dual_alert(device, "short_circuit", 
                          f"Short Circuit in {device_name} Socket - Locked for {SHORT_CIRCUIT_LOCKOUT_DURATION} seconds")
        elif fault_type == "overload":
            send_dual_alert(device, "overload", 
                          f"Overload in {device_name} Socket - Locked for {OVERLOAD_LOCKOUT_DURATION} seconds")
    
    # Update the previous state
    previous_fault_states[device][fault_type] = current_fault_state

def set_fault_state(device, fault_detected, fault_type=None):
    """Properly manage fault states and update system fault flag"""
    global system_has_faults
    
    if device in device_states:
        device_states[device]["fault_detected"] = fault_detected
        
        if fault_detected:
            print(f"FAULT DETECTED: {device} - {fault_type}")
            device_states[device]["safe_to_operate"] = False
            # Force relay OFF immediately for safety
            relay.turn_off(device)
            relay_locked[device] = True
            system_has_faults = True
        else:
            print(f"FAULT CLEARED: {device}")
            # Don't automatically turn back on - wait for user command
            device_states[device]["safe_to_operate"] = True
    
    # Update global system fault flag
    system_has_faults = (device_states["kitchen"]["fault_detected"] or 
                        device_states["living"]["fault_detected"])

def should_relay_be_on(device):
    """Determine if relay should be on based on user intent and safety"""
    if device not in device_states:
        return False
    
    state = device_states[device]
    
    # Relay should be ON only if:
    # 1. User wants it ON
    # 2. No active fault
    # 3. Safe to operate
    # 4. Not locked out
    is_locked, _, _ = is_any_lockout_active(device)
    
    return (state["user_intended_state"] and 
            not state["fault_detected"] and 
            state["safe_to_operate"] and
            not is_locked and
            not relay_locked[device])

def update_indicators():
    """Blue stays on unless there are faults or lockouts"""
    global system_has_faults
    
    # Check if any device has active lockouts
    kitchen_locked, _, kitchen_type = is_any_lockout_active("kitchen")
    living_locked, _, living_type = is_any_lockout_active("living")
    
    # Check for active faults
    kitchen_fault = device_states["kitchen"]["fault_detected"]
    living_fault = device_states["living"]["fault_detected"]
    
    # Update system fault flag
    system_has_faults = kitchen_fault or living_fault
    
    if kitchen_locked or living_locked or system_has_faults:
        # Turn on red light and turn off blue light during faults/lockouts
        indicator.show_alert()  # Red on, blue off
        print("Indicator: RED (fault/lockout active)")
    else:
        # Normal state: Blue on, red off
        indicator.show_normal()  # Blue on, red off
        print("Indicator: BLUE (system normal)")

def turn_on_indicator(color):
    """Handle alert indicators (overload/short circuit)"""
    if color == "red":
        indicator.show_alert()  # Red on, blue off
    elif color == "blue":
        indicator.show_normal()  # Blue on, red off
    else:
        indicator.show_off()  # Both off

def execute_device_command(device_name, action, source="HTTP"):
    """Execute device command with safe relay logic"""
    device_key = DEVICE_MAP.get(device_name.lower())
    if not device_key:
        return f"Unknown device: {device_name}"
    
    # Check for any active lockout (only for kitchen and living)
    if device_key in ["kitchen", "living"] and action.upper() in ["ON", "TOGGLE"]:
        is_locked, remaining_time, lockout_type = is_any_lockout_active(device_key)
        if is_locked:
            lockout_name = lockout_type.replace('_', ' ') if lockout_type else "safety"
            message = f"{device_name.upper()} is locked due to {lockout_name}. Try again in {remaining_time:.0f} seconds."
            print(f"Command blocked: {message}")
            
            if source == "HTTP" and wifi.is_connected():
                http_handler.send_alert(device_key, "lockout_violation", message)
            
            return message
    
    try:
        if action.upper() == "ON":
            if device_key in ["kitchen", "living"]:
                # Record user intent and check safety
                device_states[device_key]["user_intended_state"] = True
                device_states[device_key]["last_user_command"] = "ON"
                
                # Only turn on if safe
                if device_states[device_key]["safe_to_operate"] and not device_states[device_key]["fault_detected"]:
                    relay_locked[device_key] = False
                    relay.turn_on(device_key)
                    update_indicators()
                    return f"{device_name.upper()} turned ON via {source}"
                else:
                    return f"{device_name.upper()} command received but device not safe to operate"
            else:
                relay.turn_on(device_key)
                return f"{device_name.upper()} turned ON via {source}"
                
        elif action.upper() == "OFF":
            if device_key in ["kitchen", "living"]:
                # Record user intent
                device_states[device_key]["user_intended_state"] = False
                device_states[device_key]["last_user_command"] = "OFF"
                
            relay.turn_off(device_key)
            if device_key in ["kitchen", "living"]:
                relay_locked[device_key] = True
                update_indicators()
            return f"{device_name.upper()} turned OFF via {source}"
            
        elif action.upper() == "TOGGLE":
            if device_key in ["kitchen", "living"]:
                current_state = relay.is_on(device_key)
                new_intended_state = not current_state
                
                # Record user intent
                device_states[device_key]["user_intended_state"] = new_intended_state
                device_states[device_key]["last_user_command"] = "ON" if new_intended_state else "OFF"
                
                if new_intended_state:  # Trying to turn ON
                    is_locked, remaining_time, lockout_type = is_any_lockout_active(device_key)
                    if is_locked:
                        lockout_name = lockout_type.replace('_', ' ') if lockout_type else "safety"
                        message = f"{device_name.upper()} is locked due to {lockout_name}. Try again in {remaining_time:.0f} seconds."
                        print(f"Toggle blocked: {message}")
                        if source == "HTTP" and wifi.is_connected():
                            http_handler.send_alert(device_key, "lockout_violation", message)
                        return message
                    
                    # Check safety before turning on
                    if not device_states[device_key]["safe_to_operate"] or device_states[device_key]["fault_detected"]:
                        return f"{device_name.upper()} toggle blocked - device not safe to operate"
            
            is_now_on = relay.toggle(device_key)
            status = "ON" if is_now_on else "OFF"
            if device_key in ["kitchen", "living"]:
                update_indicators()
            return f"{device_name.upper()} toggled {status} via {source}"
            
        else:
            return f"Unknown action: {action}"
            
    except Exception as e:
        return f"Error controlling {device_name}: {e}"

def execute_system_command(action, source="HTTP"):
    """Execute system-level commands - FIXED to store user phone numbers"""
    try:
        print(f"System command received: {action} from {source}")
        
        # Handle both uppercase and lowercase variants
        action_upper = action.upper()
        
        if action_upper.startswith("TEST_ALERT:"):
            # Use original action to preserve phone number format
            phone_number = action.split(":", 1)[1]  
            print(f"Extracted phone number: {phone_number}")
            
            # IMPORTANT: Store the user's phone number for future alerts
            user_phone_numbers.add(phone_number)
            print(f"Added {phone_number} to user phone list. Total registered: {len(user_phone_numbers)}")
            
            print(f"Sending test alert SMS to: {phone_number}")
            
            # Shorter welcome message (under 160 characters)
            test_message = "Welcome to CurrentWatch! Your phone is connected. You'll receive alerts for electrical issues. Stay safe!"
            
            print(f"Message to send: {test_message}")
            print(f"Message length: {len(test_message)} characters")
            
            # Use improved SMS sending
            sms_success = send_reliable_sms(phone_number, test_message, max_retries=3)
            
            if sms_success:
                result = f"Test alert sent successfully to {phone_number}"
                print(f"SUCCESS: {result}")
                return result
            else:
                result = f"Failed to send test alert to {phone_number} - check GSM connection"
                print(f"FAILED: {result}")
                return result
        else:
            result = f"Unknown system command: {action}"
            print(f"UNKNOWN: {result}")
            return result
    except Exception as e:
        error_msg = f"Error executing system command: {e}"
        print(f"ERROR: {error_msg}")
        return error_msg
    
    
def debug_gsm_status():
    """Add this function to help debug GSM issues"""
    print("=== GSM DEBUG STATUS ===")
    try:
        print(f"GSM Connected: {gsm.is_connected()}")
        print(f"GSM Ready: {gsm.check_gsm_ready()}")
        print(f"Network Registered: {gsm.check_network_registration()}")
        print(f"Signal Strength: {gsm.get_signal_strength()}/31")
        print(f"Registered phones: {list(user_phone_numbers)}")
        print("========================")
    except Exception as e:
        print(f"Error checking GSM status: {e}")
    

def get_all_device_status():
    """Get status of all devices including lockout and fault information"""
    kitchen_locked, kitchen_remaining, kitchen_type = is_any_lockout_active("kitchen")
    living_locked, living_remaining, living_type = is_any_lockout_active("living")
    
    # Read current only if relay is actually ON, otherwise report 0
    kitchen_current = sensor_kitchen.read_current() if relay.is_on('kitchen') else 0.0
    living_current = sensor_living.read_current() if relay.is_on('living') else 0.0
    
    return {
        'kitchen': relay.is_on('kitchen'),
        'living': relay.is_on('living'),
        'light1': relay.is_on('light1'),
        'light2': relay.is_on('light2'),
        'fan': relay.is_on('fan'),
        'kitchen_current': kitchen_current,
        'living_current': living_current,
        'kitchen_locked': kitchen_locked,
        'living_locked': living_locked,
        'kitchen_lockout_type': kitchen_type if kitchen_locked else None,
        'living_lockout_type': living_type if living_locked else None,
        'kitchen_lockout_remaining': kitchen_remaining if kitchen_locked else 0,
        'living_lockout_remaining': living_remaining if living_locked else 0,
        'kitchen_fault_detected': device_states["kitchen"]["fault_detected"],
        'living_fault_detected': device_states["living"]["fault_detected"],
        'kitchen_user_intent': device_states["kitchen"]["user_intended_state"],
        'living_user_intent': device_states["living"]["user_intended_state"],
        'controller_id': cfg.CONTROLLER_ID
    }

def process_http_commands():
    """Check for and process HTTP commands from backend with FIXED system command handling"""
    if not wifi.is_connected():
        return
    
    try:
        commands = http_handler.get_device_commands()
        
        # Sort commands by priority (system commands first, then by creation time)
        priority_commands = []
        regular_commands = []
        
        for cmd in commands:
            action = cmd.get('action', '')
            # Check for test_alert in case-insensitive way
            if action.upper().startswith('TEST_ALERT'):
                priority_commands.append(cmd)
            else:
                regular_commands.append(cmd)
                
        all_commands = priority_commands + regular_commands
        
        for cmd in all_commands:
            # Handle None device_name for system commands
            device_name_raw = cmd.get('device_name', '')
            device_name = device_name_raw.lower() if device_name_raw else ''
            
            action = cmd.get('action', '')
            command_id = cmd.get('command_id')
            
            # Skip commands that previously failed to confirm
            if command_id in failed_commands:
                print(f"Skipping previously failed command {command_id}")
                continue
            
            print(f"HTTP Command: {device_name.upper() if device_name else 'SYSTEM'} {action}")
            
            # FIXED: Handle system commands properly
            # Check if this is a system command (empty/null device_name AND test_alert action)
            if (not device_name or device_name == 'system') and action.upper().startswith("TEST_ALERT"):
                print(f"Processing system command: {action}")
                result = execute_system_command(action, "HTTP")
            else:
                # Execute regular device command
                result = execute_device_command(device_name, action.upper(), "HTTP")
            
            print(f"Command result: {result}")
            
            # Send command execution confirmation back to backend
            if command_id:
                confirmation_success = http_handler.confirm_command_execution(command_id)
                if not confirmation_success:
                    # Add to failed commands to prevent re-execution
                    failed_commands.add(command_id)
                    print(f"Added command {command_id} to failed list")
                else:
                    # Remove from failed commands if it was there
                    failed_commands.discard(command_id)
                    print(f"Successfully confirmed command {command_id}")
                
    except Exception as e:
        print(f"Error processing HTTP commands: {e}")
        
def capture_live_sms():
    """Simplified live SMS capture"""
    global live_sms_buffer
    
    try:
        if gsm.uart.any():
            data = gsm.uart.read()
            if data:
                decoded = data.decode("utf-8", "ignore")
                
                # Look for new message notification
                if "+CMTI:" in decoded:
                    print("New SMS notification received")
                    # Let the regular SMS check handle it
                
                # Look for direct message content
                elif "+CMT:" in decoded:
                    lines = decoded.split('\r\n')
                    for i, line in enumerate(lines):
                        if line.startswith('+CMT:') and i + 1 < len(lines):
                            message_text = lines[i + 1].strip()
                            try:
                                parts = line.split(',')
                                sender = parts[0].split(':')[1].strip().strip('"')
                                command = message_text.upper().strip()
                                
                                print(f"Live SMS: {sender} -> {command}")
                                live_sms_buffer.append((command, sender))
                                
                            except Exception as e:
                                print(f"Error parsing live SMS: {e}")
    except Exception as e:
        print(f"Error in capture_live_sms: {e}")

def fetch_and_process_message(msg_index):
    """Fetch actual message content from storage and process it"""
    global live_sms_buffer
    
    try:
        # Read the specific message
        response = gsm.send_at(f'AT+CMGR={msg_index}', delay=2)
        
        if response and b'+CMGR:' in response:
            decoded = response.decode("utf-8", "ignore")
            print(f"Message content: {decoded}")
            
            lines = decoded.split('\r\n')
            for i, line in enumerate(lines):
                if line.startswith('+CMGR:'):
                    if i + 1 < len(lines):
                        message_text = lines[i + 1].strip()
                        
                        try:
                            # Parse: +CMGR: "REC READ","+233557533568","","24/09/08,15:30:45+00"
                            parts = line.split(',')
                            sender = parts[1].strip().strip('"')
                            command = message_text.upper().strip()
                            
                            print(f"PROCESSED STORED SMS - From: {sender}, Command: {command}")
                            live_sms_buffer.append((command, sender))
                            
                            # Delete the processed message
                            gsm.send_at(f'AT+CMGD={msg_index}', delay=1)
                            print(f"Deleted message {msg_index}")
                            
                        except Exception as e:
                            print(f"Failed to parse stored message: {e}")
        
    except Exception as e:
        print(f"Error fetching message {msg_index}: {e}")
        
def manual_sms_check():
    """Manually check for SMS messages (for debugging)"""
    print("=== MANUAL SMS CHECK ===")
    
    # Check stored SMS
    check_stored_sms()
    
    # Also check phone memory
    phone_messages = check_phone_memory_sms()
    for cmd, sender in phone_messages:
        live_sms_buffer.append((cmd, sender))
    
    # Process any found messages
    process_sms_commands()
    
    print(f"Live SMS buffer: {live_sms_buffer}")
    print("=== MANUAL CHECK COMPLETE ===")
        
def debug_sms_check():
    """Debug SMS checking"""
    print("=== SMS DEBUG CHECK ===")
    
    # Check if GSM is connected
    if not gsm.is_connected():
        print("GSM not connected")
        return
    
    # Check for new messages manually
    response = gsm.send_at('AT+CMGL="ALL"', delay=2)  # Get ALL messages for debug
    if response:
        print(f"All SMS messages: {response}")
    else:
        print("No SMS response")
    
    # Check message storage
    storage_resp = gsm.send_at('AT+CPMS?', delay=1)
    if storage_resp:
        print(f"Message storage: {storage_resp}")
        

def send_status_update():
    """Send device status to backend"""
    if not wifi.is_connected():
        return
    
    try:
        status = get_all_device_status()
        print(f"Sending status update: {status}") 
        http_handler.send_device_status(status)
    except Exception as e:
        print(f"Error sending status update: {e}")
     
def send_reliable_sms(phone_number, message, max_retries=2):
    """Simplified reliable SMS sending with better connection handling"""
    print(f"Sending SMS to {phone_number}: {message[:50]}...")
    
    for attempt in range(max_retries):
        try:
            print(f"SMS attempt {attempt + 1}/{max_retries}")
            
            # Quick connection check - but don't be too aggressive
            if not gsm.check_gsm_ready():  # Just check basic AT response
                print("GSM not responding, trying quick reconnect...")
                gsm.send_at("ATZ", delay=1)  # Soft reset
                time.sleep(2)
            
            # Send SMS
            sms_result = gsm.send_sms(phone_number, message)
            
            if sms_result:
                print(f"SMS SUCCESS to {phone_number}")
                return True
            else:
                print(f"SMS attempt {attempt + 1} failed")
                
        except Exception as e:
            print(f"SMS error on attempt {attempt + 1}: {e}")
        
        # Wait before retry
        if attempt < max_retries - 1:
            time.sleep(2)  # Reduced wait time
    
    print(f"SMS FAILED to {phone_number} after {max_retries} attempts")
    return False

def check_stored_sms():
    """Check for stored SMS messages in SIM memory"""
    global live_sms_buffer
    
    try:
        # Check for unread messages first
        response = gsm.send_at('AT+CMGL="REC UNREAD"', delay=2)
        if response and b'+CMGL:' in response:
            decoded = response.decode("utf-8", "ignore")
            print(f"Unread SMS found: {decoded}")
            
            # Parse stored messages
            lines = decoded.split('\r\n')
            for i, line in enumerate(lines):
                if line.startswith('+CMGL:'):
                    if i + 1 < len(lines):
                        message_text = lines[i + 1].strip()
                        try:
                            # Extract message index and sender
                            parts = line.split(',')
                            msg_index = parts[0].split(':')[1].strip()
                            sender = parts[2].strip().strip('"')
                            command = message_text.upper().strip()
                            
                            print(f"STORED SMS - Index: {msg_index}, From: {sender}, Command: {command}")
                            live_sms_buffer.append((command, sender))
                            
                            # Delete the processed message
                            gsm.send_at(f'AT+CMGD={msg_index}', delay=1)
                            
                        except Exception as e:
                            print(f"Failed to parse stored SMS: {e}")
        
    except Exception as e:
        print(f"Error checking stored SMS: {e}")
  
def manual_balance_check():
    print("=== MANUAL BALANCE CHECK ===")
    gsm.debug_balance_check()
    print("=== CHECK COMPLETE ===")


def process_sms_commands():
    """Simplified SMS command processing"""
    global live_sms_buffer
    
    # First check for stored SMS
    try:
        stored_messages = gsm.read_sms()
        for cmd, sender in stored_messages:
            live_sms_buffer.append((cmd, sender))
    except Exception as e:
        print(f"Error reading stored SMS: {e}")
    
    # Process all messages in buffer
    if not live_sms_buffer:
        return
    
    print(f"Processing {len(live_sms_buffer)} SMS commands")
    commands = live_sms_buffer.copy()
    live_sms_buffer.clear()
    
    for cmd, sender in commands:
        print(f"Processing SMS: {sender} -> {cmd}")
        
        # Process commands and send replies
        if cmd == "KITCHEN OFF":
            result = execute_device_command("kitchen", "OFF", "SMS")
            send_reliable_sms(sender, result)
            
        elif cmd == "KITCHEN ON":
            result = execute_device_command("kitchen", "ON", "SMS")
            send_reliable_sms(sender, result)
            
        elif cmd == "LIVING OFF":
            result = execute_device_command("living", "OFF", "SMS")
            send_reliable_sms(sender, result)
            
        elif cmd == "LIVING ON":
            result = execute_device_command("living", "ON", "SMS")
            send_reliable_sms(sender, result)
            
        elif cmd == "ALL OFF":
            execute_device_command("kitchen", "OFF", "SMS")
            execute_device_command("living", "OFF", "SMS")
            send_reliable_sms(sender, "All sockets turned OFF")
            
        elif cmd == "ALL ON":
            kitchen_result = execute_device_command("kitchen", "ON", "SMS")
            living_result = execute_device_command("living", "ON", "SMS")
            
            kitchen_status = "ON" if "turned ON" in kitchen_result else "BLOCKED"
            living_status = "ON" if "turned ON" in living_result else "BLOCKED"
            
            send_reliable_sms(sender, f"Kitchen: {kitchen_status}, Living: {living_status}")
            
        elif cmd in ["LIGHT1", "LIGHT1 TOGGLE"]:
            result = execute_device_command("light1", "TOGGLE", "SMS")
            send_reliable_sms(sender, result)
            
        elif cmd in ["LIGHT2", "LIGHT2 TOGGLE"]:
            result = execute_device_command("light2", "TOGGLE", "SMS")
            send_reliable_sms(sender, result)
            
        elif cmd in ["FAN", "FAN TOGGLE"]:
            result = execute_device_command("fan", "TOGGLE", "SMS")
            send_reliable_sms(sender, result)
            
        elif cmd == "STATUS":
            status = get_all_device_status()
            status_msg = f"Kitchen: {'ON' if status['kitchen'] else 'OFF'}, Living: {'ON' if status['living'] else 'OFF'}, Light1: {'ON' if status['light1'] else 'OFF'}, Light2: {'ON' if status['light2'] else 'OFF'}, Fan: {'ON' if status['fan'] else 'OFF'}"
            
            # Add fault/lockout info if present
            if status['kitchen_fault_detected'] or status['living_fault_detected']:
                status_msg += " [FAULTS DETECTED]"
            if status['kitchen_locked'] or status['living_locked']:
                status_msg += " [LOCKOUTS ACTIVE]"
                
            send_reliable_sms(sender, status_msg)
            
        else:
            send_reliable_sms(sender, f"Unknown: {cmd}. Try: STATUS, KITCHEN ON/OFF, LIVING ON/OFF, ALL ON/OFF")
            
            
def test_sms_manually():
    """Manual SMS test function"""
    print("=== MANUAL SMS TEST ===")
    # Simulate receiving an SMS command
    live_sms_buffer.append(("STATUS", "+233557533568"))
    process_sms_commands()
    print("=== TEST COMPLETE ===")

def auto_start_sockets():
    """Automatically turn on kitchen and living sockets at startup if safe"""
    print("Auto-starting Kitchen and Living sockets...")
    
    # Turn on kitchen socket if safe
    if should_relay_be_on("kitchen"):
        relay.turn_on("kitchen")
        relay_locked["kitchen"] = False
        print("Kitchen socket auto-started: ON")
    else:
        print("Kitchen socket not auto-started (safety check failed)")
    
    # Turn on living socket if safe
    if should_relay_be_on("living"):
        relay.turn_on("living")
        relay_locked["living"] = False
        print("Living socket auto-started: ON")
    else:
        print("Living socket not auto-started (safety check failed)")
        
def simple_sms_test():
    """Simple SMS test without the comprehensive testing"""
    print("=== SIMPLE SMS TEST ===")
    
    if not gsm.is_connected():
        print("GSM not connected!")
        return
    
    # Just try to send one SMS
    success = gsm.send_sms("+233557533568", "Simple test message")
    print(f"SMS result: {'SUCCESS' if success else 'FAILED'}")
    
    print("=== SIMPLE TEST COMPLETE ===")
    
def check_phone_memory_sms():
    """Check SMS in GSM module's phone memory instead of SIM"""
    commands = []
    
    try:
        # First, switch to phone memory
        gsm.send_at('AT+CPMS="ME","ME","ME"', delay=1)
        
        # Check for messages in phone memory
        response = gsm.send_at('AT+CMGL="ALL"', delay=2)
        
        if response and b'+CMGL:' in response:
            decoded = response.decode("utf-8", "ignore")
            print(f"Found SMS in phone memory: {decoded}")
            
            lines = decoded.split('\r\n')
            for i, line in enumerate(lines):
                if line.startswith('+CMGL:'):
                    if i + 1 < len(lines) and lines[i + 1].strip():
                        message_text = lines[i + 1].strip()
                        
                        try:
                            # Extract message details
                            parts = line.split(',')
                            msg_index = parts[0].split(':')[1].strip()
                            sender = parts[2].strip().strip('"')
                            command = message_text.upper().strip()
                            
                            print(f"SMS Found in ME - Index: {msg_index}, From: {sender}, Command: {command}")
                            commands.append((command, sender))
                            
                            # Delete the processed message
                            gsm.send_at(f'AT+CMGD={msg_index}', delay=1)
                            
                        except Exception as e:
                            print(f"Error parsing phone memory SMS: {e}")
        
        # Switch back to SIM for consistency
        gsm.send_at('AT+CPMS="SM","SM","SM"', delay=1)
        
    except Exception as e:
        print(f"Error checking phone memory SMS: {e}")
    
    return commands

def debug_sms_simple():
    """Simple SMS debug test"""
    print("=== SIMPLE SMS DEBUG ===")
    
    # Test basic AT commands
    response = gsm.send_at("AT", delay=1)
    print(f"AT test: {response}")
    
    # Test SMS mode
    response = gsm.send_at("AT+CMGF=1", delay=1)  
    print(f"SMS mode: {response}")
    
    # Test a very short message
    print("Testing short SMS...")
    success = gsm.send_sms("+233557533568", "Test")
    print(f"Short SMS result: {success}")
    
    print("=== SIMPLE DEBUG COMPLETE ===")

def monitor():
    """Safe monitoring loop with proper fault handling and indicator control"""
    global system_has_faults
    
    overload_start_kitchen = None
    overload_start_living = None
    delay_seconds = 5
    
    # Try to establish SIM Network Connection
    print("Starting GSM...")
    gsm.connect()
    # ADD GSM CONNECTION INDICATOR HERE (2 blinks)
    if gsm.is_connected():
        print("GSM connected - indicating with 2 red blinks")
        relay.blink_indicator('blue', times=2, delay=0.3)
    else:
        print("GSM connection failed")
        
    manual_balance_check()
 
    
    # Try to connect to WiFi at startup
    print("Connecting to WiFi...")
    wifi.connect()    
    
    # Register controller with backend if WiFi is available
    if wifi.is_connected():
        http_handler.register_controller()
    
    # Calibrate sensors before monitoring
    print("Calibrating sensors...")
    sensor_kitchen.calibrate_zero()
    sensor_living.calibrate_zero()
    print("Sensor calibration complete!")
    
    # Auto-start the kitchen and living sockets
    auto_start_sockets()
    
    
        
    # System startup complete - Blue indicator stays on
    print("System startup complete - All checks passed!")
    system_has_faults = False
    indicator.show_normal()  # Blue on, red off - stays this way until faults occur
    print("Startup: Blue indicator ON (system ready)")
    
    
    status_counter = 0
    command_counter = 0
    sms_counter = 0

    while True:
        
        
        
        capture_live_sms()
        
        # Process SMS commands every few cycles
        sms_counter += 1
        if sms_counter >= 4:  # Every 2 seconds
            process_sms_commands()
            sms_counter = 0
        
        # Process HTTP commands
        command_counter += 1
        if command_counter >= 2:  # Every 1 second
            process_http_commands()
            command_counter = 0
        
        
        # Send status updates
        status_counter += 1
        if status_counter >= 2:  # Every 1 second
            send_status_update()
            status_counter = 0


        # 5. Clear expired lockouts and update indicators if needed
        kitchen_short_cleared = clear_expired_lockout("kitchen", "short_circuit")
        kitchen_overload_cleared = clear_expired_lockout("kitchen", "overload")
        living_short_cleared = clear_expired_lockout("living", "short_circuit")
        living_overload_cleared = clear_expired_lockout("living", "overload")
        
        # If any lockouts were cleared, update indicators
        if kitchen_short_cleared or kitchen_overload_cleared or living_short_cleared or living_overload_cleared:
            update_indicators()

        # 6. Safe voltage and current monitoring
        kitchen_voltage = sensor_kitchen.read_voltage()
        living_voltage = sensor_living.read_voltage()
        kitchen_reading = sensor_kitchen.read_current()
        living_reading = sensor_living.read_current()

        # Debug: Show lockout status if any device is locked
        kitchen_locked, kitchen_remaining, kitchen_type = is_any_lockout_active("kitchen")
        living_locked, living_remaining, living_type = is_any_lockout_active("living")
        
        lockout_status = ""
        if kitchen_locked or living_locked:
            lockout_parts = []
            if kitchen_locked:
                lockout_name = kitchen_type.replace('_', ' ') if kitchen_type else 'safety'
                lockout_parts.append(f"Kitchen: {lockout_name} ({kitchen_remaining:.0f}s)")
            if living_locked:
                lockout_name = living_type.replace('_', ' ') if living_type else 'safety'
                lockout_parts.append(f"Living: {lockout_name} ({living_remaining:.0f}s)")
            lockout_status = f" | LOCKED: {', '.join(lockout_parts)}"

        # Add fault status to debug output
        fault_status = ""
        if device_states["kitchen"]["fault_detected"] or device_states["living"]["fault_detected"]:
            fault_parts = []
            if device_states["kitchen"]["fault_detected"]:
                fault_parts.append("Kitchen: FAULT")
            if device_states["living"]["fault_detected"]:
                fault_parts.append("Living: FAULT")
            fault_status = f" | FAULTS: {', '.join(fault_parts)}"

        print(f"Kitchen: {kitchen_voltage:.2f}V ({kitchen_reading:.2f}A) | Living: {living_voltage:.2f}V ({living_reading:.2f}A){lockout_status}{fault_status}")

        # Kitchen monitoring logic
        if kitchen_reading >= KITCHEN_SHORT:
            print("SHORT CIRCUIT in Kitchen Socket!")
            
            # Handle fault state change (only alerts if it's a NEW fault)
            handle_fault_state_change("kitchen", "short_circuit", True)
            
            set_fault_state("kitchen", True, "short_circuit")
            activate_lockout("kitchen", "short_circuit")
            update_indicators()  # This will turn on red light
            overload_start_kitchen = None
            
        elif kitchen_reading >= KITCHEN_OVR:
            if overload_start_kitchen is None:
                overload_start_kitchen = time.time()
                print(f"Kitchen overload detected, monitoring for {delay_seconds}s...")
            elif time.time() - overload_start_kitchen >= delay_seconds:
                print("Persistent Overload in Kitchen – turning off and locking")
                
                # Handle fault state change (only alerts if it's a NEW fault)
                handle_fault_state_change("kitchen", "overload", True)
                
                set_fault_state("kitchen", True, "overload")
                activate_lockout("kitchen", "overload")
                update_indicators()  # This will turn on red light
                overload_start_kitchen = None
        else:
            # Clear fault states when current is normal
            handle_fault_state_change("kitchen", "short_circuit", False)
            handle_fault_state_change("kitchen", "overload", False)

            if device_states["kitchen"]["fault_detected"]:
                set_fault_state("kitchen", False)
                print("Kitchen current normal - fault cleared")
                update_indicators()  # This will restore blue light if no other faults
            
            overload_start_kitchen = None
            
            # Only turn on if user wants it on AND it's safe
            if should_relay_be_on("kitchen"):
                relay.turn_on("kitchen")

        # Living room monitoring logic
        if living_reading >= LIVING_SHORT:
            print("SHORT CIRCUIT in Living Room!")
            
            # Handle fault state change (only alerts if it's a NEW fault)
            handle_fault_state_change("living", "short_circuit", True)
            
            set_fault_state("living", True, "short_circuit")
            activate_lockout("living", "short_circuit")
            update_indicators()  # This will turn on red light
            overload_start_living = None
            
        elif living_reading >= LIVING_OVR:
            if overload_start_living is None:
                overload_start_living = time.time()
                print(f"Living room overload detected, monitoring for {delay_seconds}s...")
            elif time.time() - overload_start_living >= delay_seconds:
                print("Persistent Overload in Living Room – turning off and locking")
                
                # Handle fault state change (only alerts if it's a NEW fault)
                handle_fault_state_change("living", "overload", True)
                
                set_fault_state("living", True, "overload")
                activate_lockout("living", "overload")
                update_indicators()  # This will turn on red light
                overload_start_living = None
        else:
            # Clear fault states when current is normal
            handle_fault_state_change("living", "short_circuit", False)
            handle_fault_state_change("living", "overload", False)
            if device_states["living"]["fault_detected"]:
                set_fault_state("living", False)
                print("Living room current normal - fault cleared")
                update_indicators()  # This will restore blue light if no other faults
                
            overload_start_living = None
            
            # Only turn on if user wants it on AND it's safe
            if should_relay_be_on("living"):
                relay.turn_on("living")
        
        # Reconnect WiFi if disconnected
        if not wifi.is_connected():
            print("WiFi disconnected, attempting reconnection...")
            try:
                wifi.connect()
            except Exception as e:
                print(f"WiFi reconnection failed: {e}")
                # Continue monitoring even if WiFi fails

        time.sleep(MONITORING_INTERVAL)

# Calibrate sensors before monitoring
print("Calibrating sensors...")
sensor_kitchen.calibrate_zero()
sensor_living.calibrate_zero()
print("Sensor calibration complete!")

# Start monitoring loop
print("Starting monitoring loop...")
monitor()