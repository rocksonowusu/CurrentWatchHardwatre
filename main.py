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

# Fallback phone number for emergency alerts (when no user phone is available)
FALLBACK_PHONE_NUMBER = "+2335575333568"

print(f"🆔 Controller ID: {cfg.CONTROLLER_ID}")
print("Zero offset test voltage (should be ~2.5V if powered from 5V):", sensor_kitchen.read_voltage())

KITCHEN_OVR = 3.0
KITCHEN_SHORT = 5.0
LIVING_OVR = 3.0
LIVING_SHORT = 5.0

relay_locked = {
    "kitchen": False,
    "living": False
}

# FIXED: Add user intent and safety state tracking
device_states = {
    "kitchen": {
        "user_intended_state": False,  # What the user actually wants
        "fault_detected": False,       # Is there currently a fault?
        "last_user_command": None,     # Track last intentional command
        "safe_to_operate": True        # Overall safety status
    },
    "living": {
        "user_intended_state": False,
        "fault_detected": False, 
        "last_user_command": None,
        "safe_to_operate": True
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

SHORT_CIRCUIT_LOCKOUT_DURATION = 300  #Locked half a day for short circuit
OVERLOAD_LOCKOUT_DURATION = 120 # Locked a minute for overload

DEVICE_MAP = {
    'kitchen':'kitchen',
    'living':'living',
    'light1':'light1',
    'light2':'light2',
    'fan':'fan'
}

# Track failed commands to avoid infinite retries
failed_commands = set()

def send_dual_alert(device, alert_type, message):
    """Send alert via both SMS and HTTP"""
    try:
        # Send SMS alert
        gsm.send_sms(FALLBACK_PHONE_NUMBER, message)
        print(f"📱 SMS Alert sent: {message}")
        
        # Send HTTP alert if WiFi is connected
        if wifi.is_connected():
            http_handler.send_alert(device, alert_type, message)
            print(f"🌐 HTTP Alert sent: {alert_type} for {device}")
        else:
            print(f"⚠️ WiFi not connected, HTTP alert not sent")
            
    except Exception as e:
        print(f"❌ Error sending dual alert: {e}")

def activate_lockout(device, lockout_type):
    """Activate lockout for specific device and type"""
    if device in lockout_system and lockout_type in lockout_system[device]:
        lockout_system[device][lockout_type]["active"] = True
        lockout_system[device][lockout_type]["start_time"] = time.time()
        
        duration = SHORT_CIRCUIT_LOCKOUT_DURATION if lockout_type == "short_circuit" else OVERLOAD_LOCKOUT_DURATION
        print(f"🔒 {device.upper()} LOCKED for {duration}s due to {lockout_type.replace('_', ' ')}")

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
                print(f"🔓 {device.upper()} {lockout_type.replace('_', ' ')} lockout expired and cleared!")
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

def set_fault_state(device, fault_detected, fault_type=None):
    """FIXED: Properly manage fault states"""
    if device in device_states:
        device_states[device]["fault_detected"] = fault_detected
        
        if fault_detected:
            print(f"🚨 FAULT DETECTED: {device} - {fault_type}")
            device_states[device]["safe_to_operate"] = False
            # Force relay OFF immediately for safety
            relay.turn_off(device)
            relay_locked[device] = True
        else:
            print(f"✅ FAULT CLEARED: {device}")
            # Don't automatically turn back on - wait for user command
            device_states[device]["safe_to_operate"] = True

def should_relay_be_on(device):
    """FIXED: Determine if relay should be on based on user intent and safety"""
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
    """Update indicator lights based on socket status and lockouts"""
    # Check if any device has active lockouts
    kitchen_locked, _, kitchen_type = is_any_lockout_active("kitchen")
    living_locked, _, living_type = is_any_lockout_active("living")
    
    # Also check for active faults
    kitchen_fault = device_states["kitchen"]["fault_detected"]
    living_fault = device_states["living"]["fault_detected"]
    
    if kitchen_locked or living_locked or kitchen_fault or living_fault:
        # Keep red light on during any lockout or fault
        indicator.show_alert()  # Red on, blue off
        return
    
    # Normal indicator logic
    kitchen_on = relay.relays["kitchen"].value() == 0
    living_on = relay.relays["living"].value() == 0
    
    if kitchen_on or living_on:
        indicator.turn_on_blue()
        indicator.red.value(1)  # Turn off red
    else:
        indicator.turn_off_blue()

def turn_on_indicator(color):
    """Handle alert indicators (overload/short circuit)"""
    if color == "red":
        indicator.show_alert()  # Red on, blue off
    elif color == "blue":
        indicator.show_normal()  # Blue on, red off
    else:
        indicator.show_off()  # Both off
        
def execute_device_command(device_name, action, source="HTTP"):
    """FIXED: Execute device command with safe relay logic"""
    device_key = DEVICE_MAP.get(device_name.lower())
    if not device_key:
        return f"❌ Unknown device: {device_name}"
    
    # Check for any active lockout (only for kitchen and living)
    if device_key in ["kitchen", "living"] and action.upper() in ["ON", "TOGGLE"]:
        is_locked, remaining_time, lockout_type = is_any_lockout_active(device_key)
        if is_locked:
            lockout_name = lockout_type.replace('_', ' ') if lockout_type else "safety"
            message = f"🚫 {device_name.upper()} is locked due to {lockout_name}. Try again in {remaining_time:.0f} seconds."
            print(f"🔒 Command blocked: {message}")
            
            if source == "HTTP" and wifi.is_connected():
                http_handler.send_alert(device_key, "lockout_violation", message)
            
            return message
    
    try:
        if action.upper() == "ON":
            if device_key in ["kitchen", "living"]:
                # FIXED: Record user intent and check safety
                device_states[device_key]["user_intended_state"] = True
                device_states[device_key]["last_user_command"] = "ON"
                
                # Only turn on if safe
                if device_states[device_key]["safe_to_operate"] and not device_states[device_key]["fault_detected"]:
                    relay_locked[device_key] = False
                    relay.turn_on(device_key)
                    update_indicators()
                    return f"✅ {device_name.upper()} turned ON via {source}"
                else:
                    return f"⚠️ {device_name.upper()} command received but device not safe to operate"
            else:
                relay.turn_on(device_key)
                return f"✅ {device_name.upper()} turned ON via {source}"
                
        elif action.upper() == "OFF":
            if device_key in ["kitchen", "living"]:
                # FIXED: Record user intent
                device_states[device_key]["user_intended_state"] = False
                device_states[device_key]["last_user_command"] = "OFF"
                
            relay.turn_off(device_key)
            if device_key in ["kitchen", "living"]:
                relay_locked[device_key] = True
                update_indicators()
            return f"✅ {device_name.upper()} turned OFF via {source}"
            
        elif action.upper() == "TOGGLE":
            if device_key in ["kitchen", "living"]:
                current_state = relay.is_on(device_key)
                new_intended_state = not current_state
                
                # FIXED: Record user intent
                device_states[device_key]["user_intended_state"] = new_intended_state
                device_states[device_key]["last_user_command"] = "ON" if new_intended_state else "OFF"
                
                if new_intended_state:  # Trying to turn ON
                    is_locked, remaining_time, lockout_type = is_any_lockout_active(device_key)
                    if is_locked:
                        lockout_name = lockout_type.replace('_', ' ') if lockout_type else "safety"
                        message = f"🚫 {device_name.upper()} is locked due to {lockout_name}. Try again in {remaining_time:.0f} seconds."
                        print(f"🔒 Toggle blocked: {message}")
                        if source == "HTTP" and wifi.is_connected():
                            http_handler.send_alert(device_key, "lockout_violation", message)
                        return message
                    
                    # Check safety before turning on
                    if not device_states[device_key]["safe_to_operate"] or device_states[device_key]["fault_detected"]:
                        return f"⚠️ {device_name.upper()} toggle blocked - device not safe to operate"
            
            is_now_on = relay.toggle(device_key)
            status = "ON" if is_now_on else "OFF"
            if device_key in ["kitchen", "living"]:
                update_indicators()
            return f"✅ {device_name.upper()} toggled {status} via {source}"
            
        else:
            return f"❌ Unknown action: {action}"
            
    except Exception as e:
        return f"❌ Error controlling {device_name}: {e}"
    
def execute_system_command(action, source="HTTP"):
    """Execute system-level commands like test alerts"""
    try:
        # Convert action to lowercase for case-insensitive comparison
        action_lower = action.lower()
        
        if action_lower.startswith("test_alert:"):
            phone_number = action.split(":", 1)[1]  # Use original action to preserve phone number format
            print(f"📱 Sending test alert to: {phone_number}")
            gsm.send_sms(phone_number, "🎉 Welcome to CurrentWatch! Your phone is now connected and ready to receive real-time alerts. Enjoy 24/7 protection against electrical hazards - your safety is our priority!")
            return f"✅ Test alert sent to {phone_number}"
        else:
            return f"❌ Unknown system command: {action}"
    except Exception as e:
        return f"❌ Error executing system command: {e}"

def get_all_device_status():
    """Get status of all devices including lockout and fault information"""
    kitchen_locked, kitchen_remaining, kitchen_type = is_any_lockout_active("kitchen")
    living_locked, living_remaining, living_type = is_any_lockout_active("living")
    
    return {
        'kitchen': relay.is_on('kitchen'),
        'living': relay.is_on('living'),
        'light1': relay.is_on('light1'),
        'light2': relay.is_on('light2'),
        'fan': relay.is_on('fan'),
        'kitchen_current': sensor_kitchen.read_current(),
        'living_current': sensor_living.read_current(),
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
    """Check for and process HTTP commands from backend with priority handling"""
    if not wifi.is_connected():
        return
    
    try:
        commands = http_handler.get_device_commands()
        
        # Sort commands by priority (system commands first, then by creation time)
        priority_commands = []
        regular_commands = []
        
        for cmd in commands:
            if cmd.get('action', '').startswith('TEST_ALERT'):
                priority_commands.append(cmd)
            else:
                regular_commands.append(cmd)
                
        all_commands = priority_commands + regular_commands
        
        for cmd in all_commands:
            # Handle None device_name for system commands
            device_name_raw = cmd.get('device_name', '')
            device_name = device_name_raw.lower() if device_name_raw else ''
            
            action = cmd.get('action', '').upper()
            command_id = cmd.get('command_id')
            
            # Skip commands that previously failed to confirm
            if command_id in failed_commands:
                print(f"⏭️ Skipping previously failed command {command_id}")
                continue
            
            print(f"🌐 HTTP Command: {device_name.upper() if device_name else 'SYSTEM'} {action}")
            
            # Handle system commands (when device_name is None/empty)
            if not device_name and action.startswith("TEST_ALERT"):
                result = execute_system_command(action, "HTTP")
            else:
                # Execute regular device command
                result = execute_device_command(device_name, action, "HTTP")
            
            print(result)
            
            # Send command execution confirmation back to backend
            if command_id:
                confirmation_success = http_handler.confirm_command_execution(command_id)
                if not confirmation_success:
                    # Add to failed commands to prevent re-execution
                    failed_commands.add(command_id)
                    print(f"⚠️ Added command {command_id} to failed list")
                else:
                    # Remove from failed commands if it was there
                    failed_commands.discard(command_id)
                    print(f"✅ Successfully confirmed command {command_id}")
                
    except Exception as e:
        print(f"❌ Error processing HTTP commands: {e}")

def send_status_update():
    """Send device status to backend"""
    if not wifi.is_connected():
        return
    
    try:
        status = get_all_device_status()
        print(f"📊 Sending status update: {status}") 
        http_handler.send_device_status(status)
    except Exception as e:
        print(f"❌ Error sending status update: {e}")
        
def process_sms_commands():
    """Process SMS commands with lockout and safety awareness"""
    commands = gsm.read_sms()
    for cmd, sender in commands:
        print(f"📲 Received SMS from {sender}: {cmd}")
        
        # Use the unified command execution function (which handles lockouts and safety)
        if cmd == "KITCHEN OFF":
            result = execute_device_command("kitchen", "OFF", "SMS")
            gsm.send_sms(sender, result)
        elif cmd == "KITCHEN ON":
            result = execute_device_command("kitchen", "ON", "SMS")
            gsm.send_sms(sender, result)
        elif cmd == "LIVING OFF":
            result = execute_device_command("living", "OFF", "SMS")
            gsm.send_sms(sender, result)
        elif cmd == "LIVING ON":
            result = execute_device_command("living", "ON", "SMS")
            gsm.send_sms(sender, result)
        elif cmd == "ALL OFF":
            # FIXED: Use the safe command execution
            kitchen_result = execute_device_command("kitchen", "OFF", "SMS")
            living_result = execute_device_command("living", "OFF", "SMS")
            gsm.send_sms(sender, f"✅ All sockets: Kitchen OFF, Living OFF")
        elif cmd == "ALL ON":
            # FIXED: Use the safe command execution with proper feedback
            kitchen_result = execute_device_command("kitchen", "ON", "SMS")
            living_result = execute_device_command("living", "ON", "SMS")
            
            # Parse results to give meaningful feedback
            kitchen_status = "ON" if "turned ON" in kitchen_result else ("BLOCKED" if "blocked" in kitchen_result else "ERROR")
            living_status = "ON" if "turned ON" in living_result else ("BLOCKED" if "blocked" in living_result else "ERROR")
            
            gsm.send_sms(sender, f"Kitchen: {kitchen_status}, Living: {living_status}")
            
        elif cmd in ["LIGHT1 TOGGLE", "LIGHT1"]:
            result = execute_device_command("light1", "TOGGLE", "SMS")
            gsm.send_sms(sender, result)
        elif cmd in ["LIGHT2 TOGGLE", "LIGHT2"]:
            result = execute_device_command("light2", "TOGGLE", "SMS")
            gsm.send_sms(sender, result)
        elif cmd in ["FAN TOGGLE", "FAN"]:
            result = execute_device_command("fan", "TOGGLE", "SMS")
            gsm.send_sms(sender, result)
        elif cmd == "LIGHT1 ON":
            result = execute_device_command("light1", "ON", "SMS")
            gsm.send_sms(sender, result)
        elif cmd == "LIGHT1 OFF":
            result = execute_device_command("light1", "OFF", "SMS")
            gsm.send_sms(sender, result)
        elif cmd == "LIGHT2 ON":
            result = execute_device_command("light2", "ON", "SMS")
            gsm.send_sms(sender, result)
        elif cmd == "LIGHT2 OFF":
            result = execute_device_command("light2", "OFF", "SMS")
            gsm.send_sms(sender, result)
        elif cmd == "LIGHTS ON":
            relay.turn_on("light1")
            relay.turn_on("light2")
            gsm.send_sms(sender, "✅ Both lights turned ON.")
        elif cmd == "LIGHTS OFF":
            relay.turn_off("light1")
            relay.turn_off("light2")
            gsm.send_sms(sender, "✅ Both lights turned OFF.")
        elif cmd == "FAN ON":
            result = execute_device_command("fan", "ON", "SMS")
            gsm.send_sms(sender, result)
        elif cmd == "FAN OFF":
            result = execute_device_command("fan", "OFF", "SMS")
            gsm.send_sms(sender, result)
        elif cmd == "STATUS":
            status = get_all_device_status()
            
            # Include lockout and fault information in status
            status_parts = []
            status_parts.append(f"Kitchen: {'ON' if status['kitchen'] else 'OFF'}")
            status_parts.append(f"Living: {'ON' if status['living'] else 'OFF'}")
            status_parts.append(f"Light1: {'ON' if status['light1'] else 'OFF'}")
            status_parts.append(f"Light2: {'ON' if status['light2'] else 'OFF'}")
            status_parts.append(f"Fan: {'ON' if status['fan'] else 'OFF'}")
            
            # Add fault information
            fault_info = []
            if status['kitchen_fault_detected']:
                fault_info.append("Kitchen: FAULT")
            if status['living_fault_detected']:
                fault_info.append("Living: FAULT")
                
            # Add lockout information
            lockout_info = []
            if status['kitchen_locked']:
                lockout_name = status['kitchen_lockout_type'].replace('_', ' ') if status['kitchen_lockout_type'] else 'safety'
                lockout_info.append(f"Kitchen: LOCKED ({lockout_name}, {status['kitchen_lockout_remaining']:.0f}s)")
            if status['living_locked']:
                lockout_name = status['living_lockout_type'].replace('_', ' ') if status['living_lockout_type'] else 'safety'
                lockout_info.append(f"Living: LOCKED ({lockout_name}, {status['living_lockout_remaining']:.0f}s)")
                
            status_msg = f"📊 Status:\n{chr(10).join(status_parts)}"
            
            if fault_info:
                status_msg += f"\n🚨 {', '.join(fault_info)}"
            if lockout_info:
                status_msg += f"\n🔒 {', '.join(lockout_info)}"
                
            gsm.send_sms(sender, status_msg)

def monitor():
    """FIXED: Safe monitoring loop with proper fault handling"""
    overload_start_kitchen = None
    overload_start_living = None
    delay_seconds = 5
    
    # Try to establish SIM Network Connection
    print("🚀 Starting controller...")
    gsm.connect()
    
    # Try to connect to WiFi at startup
    print("🚀 Connecting to WiFi...")
    wifi.connect()
    
    # Register controller with backend if WiFi is available
    if wifi.is_connected():
        http_handler.register_controller()
    
    status_update_counter = 0
    http_command_counter = 0

    while True:
        # 📩 1. Check for SMS commands
        process_sms_commands()
        
        # 🌐 2. Check for HTTP commands
        http_command_counter += 1
        if http_command_counter >= int(COMMAND_CHECK_INTERVAL / MONITORING_INTERVAL):
            process_http_commands()
            http_command_counter = 0
        
        # 📊 3. Send status updates periodically
        status_update_counter += 1
        if status_update_counter >= int(STATUS_UPDATE_INTERVAL / MONITORING_INTERVAL):
            send_status_update()
            status_update_counter = 0

        # 🔓 4. Clear expired lockouts
        kitchen_short_cleared = clear_expired_lockout("kitchen", "short_circuit")
        kitchen_overload_cleared = clear_expired_lockout("kitchen", "overload")
        living_short_cleared = clear_expired_lockout("living", "short_circuit")
        living_overload_cleared = clear_expired_lockout("living", "overload")
        
        # If any lockouts were cleared, update indicators
        if kitchen_short_cleared or kitchen_overload_cleared or living_short_cleared or living_overload_cleared:
            update_indicators()

        # 🔌 5. FIXED: Safe voltage and current monitoring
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
            lockout_status = f" | 🔒 LOCKED: {', '.join(lockout_parts)}"

        # Add fault status to debug output
        fault_status = ""
        if device_states["kitchen"]["fault_detected"] or device_states["living"]["fault_detected"]:
            fault_parts = []
            if device_states["kitchen"]["fault_detected"]:
                fault_parts.append("Kitchen: FAULT")
            if device_states["living"]["fault_detected"]:
                fault_parts.append("Living: FAULT")
            fault_status = f" | 🚨 FAULTS: {', '.join(fault_parts)}"

        print(f"Kitchen: {kitchen_voltage:.2f}V ({kitchen_reading:.2f}A) | Living: {living_voltage:.2f}V ({living_reading:.2f}A){lockout_status}{fault_status}")

        # Kitchen monitoring logic - FIXED
        if kitchen_reading >= KITCHEN_SHORT:
            print("❌ SHORT CIRCUIT in Kitchen Socket!")
            set_fault_state("kitchen", True, "short_circuit")
            activate_lockout("kitchen", "short_circuit")
            indicator.show_alert()
            send_dual_alert("kitchen", "short_circuit", 
                          f"❌ Short Circuit in Kitchen Socket - Locked for {SHORT_CIRCUIT_LOCKOUT_DURATION} seconds")
            overload_start_kitchen = None
            
        elif kitchen_reading >= KITCHEN_OVR:
            if overload_start_kitchen is None:
                overload_start_kitchen = time.time()
                print(f"⚠️ Kitchen overload detected, monitoring for {delay_seconds}s...")
            elif time.time() - overload_start_kitchen >= delay_seconds:
                print("⚠️ Persistent Overload in Kitchen – turning off and locking")
                set_fault_state("kitchen", True, "overload")
                activate_lockout("kitchen", "overload")
                update_indicators()
                turn_on_indicator("red")
                send_dual_alert("kitchen", "overload", 
                              f"⚠️ Overload in Kitchen Socket - Locked for {OVERLOAD_LOCKOUT_DURATION} seconds")
                overload_start_kitchen = None
        else:
            # FIXED: Clear fault state when current is normal
            if device_states["kitchen"]["fault_detected"]:
                set_fault_state("kitchen", False)
                print("✅ Kitchen current normal - fault cleared")
            
            overload_start_kitchen = None
            
            # FIXED: Only turn on if user wants it on AND it's safe
            if should_relay_be_on("kitchen"):
                relay.turn_on("kitchen")
                update_indicators()

        # Living room monitoring logic - FIXED (same pattern)
        if living_reading >= LIVING_SHORT:
            print("❌ SHORT CIRCUIT in Living Room!")
            set_fault_state("living", True, "short_circuit")
            activate_lockout("living", "short_circuit")
            indicator.show_alert()
            send_dual_alert("living", "short_circuit", 
                          f"❌ Short Circuit in Living Room Socket - Locked for {SHORT_CIRCUIT_LOCKOUT_DURATION} seconds")
            overload_start_living = None
            
        elif living_reading >= LIVING_OVR:
            if overload_start_living is None:
                overload_start_living = time.time()
                print(f"⚠️ Living room overload detected, monitoring for {delay_seconds}s...")
            elif time.time() - overload_start_living >= delay_seconds:
                print("⚠️ Persistent Overload in Living Room – turning off and locking")
                set_fault_state("living", True, "overload")
                activate_lockout("living", "overload")
                update_indicators()
                turn_on_indicator("red")
                send_dual_alert("living", "overload", 
                              f"⚠️ Overload in Living Room Socket - Locked for {OVERLOAD_LOCKOUT_DURATION} seconds")
                overload_start_living = None
        else:
            # FIXED: Clear fault state when current is normal
            if device_states["living"]["fault_detected"]:
                set_fault_state("living", False)
                print("✅ Living room current normal - fault cleared")
                
            overload_start_living = None
            
            # FIXED: Only turn on if user wants it on AND it's safe
            if should_relay_be_on("living"):
                relay.turn_on("living")
                update_indicators()

        # Update indicators based on socket status (only if no critical alerts)
        if kitchen_reading < KITCHEN_SHORT and living_reading < LIVING_SHORT:
            if kitchen_reading < KITCHEN_OVR and living_reading < LIVING_OVR:
                update_indicators()
        
        # Reconnect WiFi if disconnected
        if not wifi.is_connected():
            print("📶 WiFi disconnected, attempting reconnection...")
            try:
                wifi.connect()
            except Exception as e:
                print(f"❌ WiFi reconnection failed: {e}")
                # Continue monitoring even if WiFi fails

        time.sleep(MONITORING_INTERVAL)

# ✅ Calibrate sensors before monitoring
print("🔧 Calibrating sensors...")
sensor_kitchen.calibrate_zero()
sensor_living.calibrate_zero()
print("✅ Sensor calibration complete!")

# Start monitoring loop
print("🔄 Starting monitoring loop...")
monitor()