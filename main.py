import time
from relay_control import RelayController
from current_sensor import CurrentSensor
import device_config as cfg
from gsm_handler import GSMHandler
from indicator import Indicator

relay = RelayController()
sensor_kitchen = CurrentSensor(cfg.Current_Sensor_Kitchen_Pin)
sensor_living = CurrentSensor(cfg.Current_Sensor_Living_Pin)
gsm = GSMHandler()
indicator = Indicator()
PHONE_NUMBER = "+2335575333568"

print("Zero offset test voltage (should be ~2.5V if powered from 5V):", sensor_kitchen.read_voltage())

KITCHEN_OVR = 3.5
KITCHEN_SHORT = 5.0
LIVING_OVR = 2.0
LIVING_SHORT = 5.0

relay_locked = {
    "kitchen": False,
    "living": False
}

def update_indicators():
    """Update indicator lights based on socket status"""
    # Check if any socket is on
    kitchen_on = relay.relays["kitchen"].value() == 0  # Active-low logic
    living_on = relay.relays["living"].value() == 0    # Active-low logic
    
    if kitchen_on or living_on:
        # At least one socket is on - show blue, turn off red
        indicator.turn_on_blue()
        indicator.red.value(1)  # Turn off red
    else:
        # Both sockets are off - turn off blue
        indicator.turn_off_blue()

def turn_on_indicator(color):
    """Handle alert indicators (overload/short circuit)"""
    if color == "red":
        indicator.show_alert()  # Red on, blue off
    elif color == "blue":
        indicator.show_normal()  # Blue on, red off
    else:
        indicator.show_off()  # Both off

def monitor():
    overload_start_kitchen = None
    overload_start_living = None
    delay_seconds = 5

    while True:
        # 📩 1. Check for SMS commands
        commands = gsm.read_sms()
        for cmd, sender in commands:
            print(f"📲 Received command from {sender}: {cmd}")
            print(f"📲 Executing command: {cmd} from {sender}")

            if cmd == "KITCHEN OFF":
                relay.turn_off("kitchen")
                update_indicators()  # Update indicators immediately
                relay_locked["kitchen"] = True
                gsm.send_sms(sender, "✅ Kitchen socket turned OFF and locked.")

            elif cmd == "KITCHEN ON":
                relay_locked["kitchen"] = False
                relay.turn_on("kitchen")
                update_indicators()  # Update indicators immediately
                gsm.send_sms(sender, "✅ Kitchen socket turned ON and unlocked.")

            elif cmd == "LIVING OFF":
                relay.turn_off("living")
                update_indicators()  # Update indicators immediately
                relay_locked["living"] = True
                gsm.send_sms(sender, "✅ Living Room socket turned OFF and locked.")

            elif cmd == "LIVING ON":
                relay_locked["living"] = False
                relay.turn_on("living")
                update_indicators()  # Update indicators immediately
                gsm.send_sms(sender, "✅ Living Room socket turned ON and unlocked.")

            elif cmd == "ALL OFF":
                relay.turn_off("kitchen")
                relay.turn_off("living")
                update_indicators()  # Update indicators immediately
                relay_locked["kitchen"] = True
                relay_locked["living"] = True
                gsm.send_sms(sender, "✅ All sockets turned OFF and locked.")

            elif cmd == "ALL ON":
                relay_locked["kitchen"] = False
                relay_locked["living"] = False
                relay.turn_on("kitchen")
                relay.turn_on("living")
                update_indicators()  # Update indicators immediately
                gsm.send_sms(sender, "✅ All sockets turned ON and unlocked.")

            # Light and Fan Toggle Commands
            elif cmd == "LIGHT1 TOGGLE" or cmd == "LIGHT1":
                is_now_on = relay.toggle("light1")
                status = "ON" if is_now_on else "OFF"
                gsm.send_sms(sender, f"✅ Light 1 toggled {status}.")

            elif cmd == "LIGHT2 TOGGLE" or cmd == "LIGHT2":
                is_now_on = relay.toggle("light2")
                status = "ON" if is_now_on else "OFF"
                gsm.send_sms(sender, f"✅ Light 2 toggled {status}.")

            elif cmd == "LIGHTS TOGGLE" or cmd == "LIGHTS":
                # Toggle both lights
                light1_on = relay.toggle("light1")
                light2_on = relay.toggle("light2")
                gsm.send_sms(sender, f"✅ Lights toggled - Light1: {'ON' if light1_on else 'OFF'}, Light2: {'ON' if light2_on else 'OFF'}.")

            elif cmd == "FAN TOGGLE" or cmd == "FAN":
                is_now_on = relay.toggle("fan")
                status = "ON" if is_now_on else "OFF"
                gsm.send_sms(sender, f"✅ Fan toggled {status}.")

            elif cmd == "LIGHT1 ON":
                relay.turn_on("light1")
                gsm.send_sms(sender, "✅ Light 1 turned ON.")

            elif cmd == "LIGHT1 OFF":
                relay.turn_off("light1")
                gsm.send_sms(sender, "✅ Light 1 turned OFF.")

            elif cmd == "LIGHT2 ON":
                relay.turn_on("light2")
                gsm.send_sms(sender, "✅ Light 2 turned ON.")

            elif cmd == "LIGHT2 OFF":
                relay.turn_off("light2")
                gsm.send_sms(sender, "✅ Light 2 turned OFF.")

            elif cmd == "LIGHTS ON":
                relay.turn_on("light1")
                relay.turn_on("light2")
                gsm.send_sms(sender, "✅ Both lights turned ON.")

            elif cmd == "LIGHTS OFF":
                relay.turn_off("light1")
                relay.turn_off("light2")
                gsm.send_sms(sender, "✅ Both lights turned OFF.")

            elif cmd == "FAN ON":
                relay.turn_on("fan")
                gsm.send_sms(sender, "✅ Fan turned ON.")

            elif cmd == "FAN OFF":
                relay.turn_off("fan")
                gsm.send_sms(sender, "✅ Fan turned OFF.")

            elif cmd == "STATUS":
                # Send current status of all devices
                kitchen_status = "ON" if relay.is_on("kitchen") else "OFF"
                living_status = "ON" if relay.is_on("living") else "OFF"
                light1_status = "ON" if relay.is_on("light1") else "OFF"
                light2_status = "ON" if relay.is_on("light2") else "OFF"
                fan_status = "ON" if relay.is_on("fan") else "OFF"
                
                status_msg = f"📊 Status:\nKitchen: {kitchen_status}\nLiving: {living_status}\nLight1: {light1_status}\nLight2: {light2_status}\nFan: {fan_status}"
                gsm.send_sms(sender, status_msg)

        # 🔌 2. Monitor voltages and currents
        kitchen_voltage = sensor_kitchen.read_voltage()
        living_voltage = sensor_living.read_voltage()

        kitchen_reading = sensor_kitchen.read_current()
        living_reading = sensor_living.read_current()

        print(f"Kitchen: {kitchen_voltage}V ({kitchen_reading}A) | Living: {living_voltage}V ({living_reading}A)")

        # Kitchen logic
        if kitchen_reading >= KITCHEN_SHORT:
            print("❌ Short Circuit in Kitchen Socket!")
            relay.turn_off("kitchen")
            update_indicators()  # Update indicators immediately
            turn_on_indicator("red")
            gsm.send_sms(PHONE_NUMBER, "❌ Short Circuit in Kitchen Socket")
            overload_start_kitchen = None
        elif kitchen_reading >= KITCHEN_OVR:
            if overload_start_kitchen is None:
                overload_start_kitchen = time.time()
            elif time.time() - overload_start_kitchen >= delay_seconds:
                print("⚠️ Persistent Overload in Kitchen – turning off")
                relay.turn_off("kitchen")
                update_indicators()  # Update indicators immediately
                turn_on_indicator("red")
                gsm.send_sms(PHONE_NUMBER, "⚠️ Overload in Kitchen Socket!")
        else:
            overload_start_kitchen = None
            if not relay_locked["kitchen"]:
                relay.turn_on("kitchen")
                update_indicators()  # Update indicators immediately

        # Living logic
        if living_reading >= LIVING_SHORT:
            print("❌ Short Circuit in Living Room!")
            relay.turn_off("living")
            update_indicators()  # Update indicators immediately
            turn_on_indicator("red")
            gsm.send_sms(PHONE_NUMBER, "❌ Short Circuit in Living Room Socket!")
            overload_start_living = None
        elif living_reading >= LIVING_OVR:
            if overload_start_living is None:
                overload_start_living = time.time()
            elif time.time() - overload_start_living >= delay_seconds:
                print("⚠️ Persistent Overload in Living Room – turning off")
                relay.turn_off("living")
                update_indicators()  # Update indicators immediately
                turn_on_indicator("red")
                gsm.send_sms(PHONE_NUMBER, "⚠️ Overload in Living Room Socket!")
        else:
            overload_start_living = None
            if not relay_locked["living"]:
                relay.turn_on("living")
                update_indicators()  # Update indicators immediately

        # Update indicators based on socket status (only if no alerts)
        if kitchen_reading < KITCHEN_SHORT and living_reading < LIVING_SHORT:
            if kitchen_reading < KITCHEN_OVR and living_reading < LIVING_OVR:
                # Normal operation - update indicators based on socket status
                update_indicators()

        time.sleep(1)

# ✅ Calibrate before monitoring (no load)
sensor_kitchen.calibrate_zero()
sensor_living.calibrate_zero()

# Start monitoring loop
monitor()