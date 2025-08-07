from machine import UART
import time

class GSMHandler:
    def __init__(self, tx_pin=17, rx_pin=16, baudrate=9600):
        self.uart = UART(2, baudrate=baudrate, tx=tx_pin, rx=rx_pin)
        self.uart.init(baudrate=baudrate, bits=8, parity=None, stop=1)
        time.sleep(1)

    def send_at(self, command, delay=1):
        self.uart.write((command + '\r\n').encode())
        time.sleep(delay)
        return self.uart.read()

    def send_sms(self, phone_number, message):
        try:
            print("📨 Sending message...")
            self.send_at("AT")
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
                print("📥 Raw SMS response:\n", decoded)  # Debug output

                messages = decoded.split("+CMGL:")
                command_pairs = []

                for msg in messages[1:]:
                    parts = msg.split("\r\n")
                    if len(parts) > 1:
                        header = parts[0]  # ✅ FIXED: now we define header
                        sms_text = parts[1].strip().upper()

                        # Extract phone number from header
                        if '"' in header:
                            fields = header.split(',')
                            sender = fields[2].strip().strip('"')

                            command_pairs.append((sms_text, sender))

                self.send_at("AT+CMGD=1,4")  # Delete all messages
                return command_pairs

            except Exception as e:
                print(f"⚠️ Error decoding SMS content: {e}")
        else:
            print("⚠️ No SMS response received or response was None")
        return []


