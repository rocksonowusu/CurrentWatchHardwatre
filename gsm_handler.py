from machine import UART
import time

class GSMHandler:
    def __init__(self, tx_pin=17, rx_pin=16, baudrate=9600):
        self.uart = UART(2, baudrate=baudrate, tx=tx_pin, rx=rx_pin)
        self.uart.init(baudrate=baudrate, bits=8, parity=None, stop=1)
        self.connected = False  # Track GSM network status
        self.relay = None  # Will be set from main.py
        time.sleep(1)

    def send_at(self, command, delay=1):
        self.uart.write((command + '\r\n').encode())
        time.sleep(delay)
        return self.uart.read()

    def connect(self):
        """
        Try to register with GSM network and blink indicators like WiFiHandler.
        """
        try:
            print("📡 Initializing GSM module...")
            self.send_at("AT")
            self.send_at("ATE0")  # Disable echo
            self.send_at("AT+CMGF=1")  # Set SMS text mode

            print("📶 Checking network registration...")
            for _ in range(10):  # Try for ~10 seconds
                resp = self.send_at("AT+CREG?", delay=1)
                if resp and b",1" in resp:  # Registered to home network
                    self.connected = True
                    print("✅ GSM Connected to network!")
                    if self.relay:
                        self.relay.blink_indicator('blue', 2)
                    return True
                elif resp and b",5" in resp:  # Registered, roaming
                    self.connected = True
                    print("✅ GSM Connected (roaming)!")
                    if self.relay:
                        self.relay.blink_indicator('blue', 2)
                    return True
                time.sleep(1)

            print("❌ GSM network registration failed.")
            self.connected = False
            if self.relay:
                self.relay.blink_indicator('red', 2)
            return False

        except Exception as e:
            print(f"❌ GSM connection error: {e}")
            self.connected = False
            if self.relay:
                self.relay.blink_indicator('red', 2)
            return False

    def is_connected(self):
        """
        Check if still connected to GSM network.
        """
        try:
            resp = self.send_at("AT+CREG?", delay=1)
            if resp and (b",1" in resp or b",5" in resp):
                self.connected = True
            else:
                self.connected = False
            return self.connected
        except:
            self.connected = False
            return False

    def send_sms(self, phone_number, message):
        try:
            if not self.is_connected():
                print("⚠️ GSM not connected, cannot send SMS.")
                return

            print(f"📨 Sending SMS to {phone_number}...")
            self.send_at("AT+CMGF=1")  # Set text mode
            self.send_at(f'AT+CMGS="{phone_number}"')
            self.uart.write(message.encode() + b"\x1A")  # CTRL+Z to send
            time.sleep(5)
            print("✅ SMS sent.")
        except Exception as e:
            print(f"❌ SMS failed: {e}")

    def read_sms(self):
        self.send_at("AT+CMGF=1")  # Set to text mode
        self.send_at('AT+CPMS="SM","SM","SM"')  # Use SIM memory
        response = self.send_at('AT+CMGL="REC UNREAD"', delay=2)

        if response:
            try:
                decoded = response.decode("utf-8", "ignore")
                messages = decoded.split("+CMGL:")
                command_pairs = []

                for msg in messages[1:]:
                    parts = msg.split("\r\n")
                    if len(parts) > 1:
                        header = parts[0]
                        sms_text = parts[1].strip().upper()
                        if '"' in header:
                            fields = header.split(',')
                            sender = fields[2].strip().strip('"')
                            command_pairs.append((sms_text, sender))

                self.send_at("AT+CMGD=1,4")  # Delete all messages
                return command_pairs
            except Exception as e:
                print(f"❌ Error parsing SMS: {e}")
                return []
        return []
