from machine import UART
import time

class GSMHandler:
    def __init__(self, tx_pin=17, rx_pin=16, baudrate=9600):
        self.uart = UART(2, baudrate=baudrate, tx=tx_pin, rx=rx_pin)
        self.uart.init(baudrate=baudrate, bits=8, parity=None, stop=1)
        self.connected = False
        self.relay = None
        self.incoming_sms_buffer = ""
        time.sleep(2)
        print("GSM UART initialized")

    def send_at(self, command, delay=1, timeout=10):
        """Send AT command and return response with better error handling"""
        try:
            # Clear buffer first
            while self.uart.any():
                self.uart.read()
            
            # Send command
            full_command = command + '\r\n'
            self.uart.write(full_command.encode())
            print(f"AT Command sent: {command}")
            
            # Wait for response
            time.sleep(delay)
            start_time = time.time()
            response = b''
            
            while time.time() - start_time < timeout:
                if self.uart.any():
                    response += self.uart.read()
                    # Check for complete response
                    if b'OK' in response or b'ERROR' in response or b'>' in response:
                        break
                time.sleep(0.1)
            
            if response:
                decoded_resp = response.decode('utf-8', 'ignore')
                print(f"AT Response: {decoded_resp[:100]}")  # Limit output
            return response
            
        except Exception as e:
            print(f"Error sending AT command '{command}': {e}")
            return None

    def check_gsm_ready(self):
        """Quick GSM readiness check"""
        try:
            response = self.send_at("AT", delay=1, timeout=3)
            return response and b'OK' in response
        except:
            return False

    def check_network_registration(self):
        """Check if registered to network"""
        try:
            response = self.send_at("AT+CREG?", delay=1, timeout=3)
            if response:
                response_str = response.decode('utf-8', 'ignore')
                return ",1" in response_str or ",5" in response_str
            return False
        except:
            return False

    def get_signal_strength(self):
        """Get signal strength 0-31"""
        try:
            response = self.send_at("AT+CSQ", delay=1, timeout=3)
            if response:
                response_str = response.decode('utf-8', 'ignore')
                if "+CSQ:" in response_str:
                    parts = response_str.split("+CSQ:")[1].strip().split(",")
                    if parts[0].isdigit():
                        return int(parts[0])
            return 0
        except:
            return 0

    def connect(self):
        """Simplified GSM initialization - faster startup"""
        try:
            print("Initializing GSM module...")
            
            # Step 1: Basic AT test (shorter timeout)
            print("Testing GSM response...")
            if not self.check_gsm_ready():
                print("GSM module not responding")
                return False
            
            # Step 2: Set SMS text mode
            print("Setting SMS text mode...")
            response = self.send_at("AT+CMGF=1", delay=1, timeout=3)
            if not response or b'OK' not in response:
                print("Failed to set SMS text mode")
                return False
            
            # Step 3: Configure SMS notifications (simplified)
            print("Configuring SMS notifications...")
            self.send_at("AT+CNMI=2,1,0,1,0", delay=1, timeout=3)
            
            # Step 4: Clear existing messages quickly
            print("Clearing SMS buffer...")
            self.send_at('AT+CMGD=1,4', delay=1, timeout=3)  # Delete all messages
            
            # Step 5: Quick network check
            print("Checking network...")
            for attempt in range(10):  # Reduced from 20
                if self.check_network_registration():
                    signal = self.get_signal_strength()
                    print(f"Network OK! Signal: {signal}/31")
                    self.connected = True
                    return True
                time.sleep(1)
            
            print("Network registration timeout")
            return False
            
        except Exception as e:
            print(f"GSM connection error: {e}")
            return False

    def is_connected(self):
        """Quick connection check"""
        if not self.connected:
            return False
        
        try:
            response = self.send_at("AT", delay=0.5, timeout=2)
            return response and b'OK' in response
        except:
            self.connected = False
            return False

    def send_sms(self, phone_number, message):
        """Improved SMS sending with better timeout handling"""
        if not self.is_connected():
            print("GSM not connected for SMS")
            return False
        
        try:
            print(f"Sending SMS to {phone_number}: {message[:30]}...")
            
            # Step 1: Clear any leftover data
            while self.uart.any():
                discarded = self.uart.read()
                print(f"Cleared buffer: {len(discarded)} bytes")
            
            # Step 2: Send SMS command
            sms_command = f'AT+CMGS="{phone_number}"'
            self.uart.write(f'{sms_command}\r\n'.encode())
            print(f"Sent: {sms_command}")
            
            # Step 3: Wait for prompt with timeout
            prompt_received = False
            start_time = time.time()
            response = b''
            
            while time.time() - start_time < 5:  # 5 second timeout
                if self.uart.any():
                    new_data = self.uart.read()
                    response += new_data
                    
                    if b'>' in response:
                        print("Got SMS prompt '>'")
                        prompt_received = True
                        break
                    
                    if b'ERROR' in response:
                        print(f"SMS command error: {response}")
                        return False
                
                time.sleep(0.1)
            
            if not prompt_received:
                print(f"No SMS prompt received. Got: {response}")
                # Try to cancel any pending SMS
                self.uart.write(b'\x1B')  # ESC to cancel
                time.sleep(0.5)
                return False
            
            # Step 4: Send message content
            self.uart.write(message.encode())
            time.sleep(0.3)  # Increased delay
            
            # Step 5: Send Ctrl+Z to complete
            self.uart.write(b'\x1A')
            print("Sent message + Ctrl+Z")
            
            # Step 6: Wait for final response - IMPROVED
            final_response = b''
            start_time = time.time()
            success_found = False
            
            while time.time() - start_time < 15:  # Increased to 15 seconds
                if self.uart.any():
                    new_data = self.uart.read()
                    final_response += new_data
                    
                    # Check for success indicators - be more flexible
                    response_str = final_response.decode('utf-8', 'ignore').upper()
                    
                    if '+CMGS:' in response_str:
                        print("SMS sent - got CMGS confirmation")
                        success_found = True
                        break
                    
                    if 'OK' in response_str and len(final_response) > 10:
                        print("SMS sent - got OK confirmation")
                        success_found = True
                        break
                    
                    # Check for error
                    if 'ERROR' in response_str:
                        print(f"SMS send failed: {final_response}")
                        return False
                
                time.sleep(0.3)  # Longer polling interval
            
            # If we got some response but no clear success/error, assume success
            if len(final_response) > 5 and not success_found:
                response_str = final_response.decode('utf-8', 'ignore')
                if 'ERROR' not in response_str.upper():
                    print(f"SMS likely sent - partial response: {response_str[:50]}")
                    return True
            
            if success_found:
                print(f"SMS confirmed sent: {final_response[:50]}")
                return True
            else:
                print(f"SMS send uncertain. Response: {final_response}")
                return False  # Changed to False for clearer debugging
            
        except Exception as e:
            print(f"SMS sending error: {e}")
            # Try to clear any stuck state
            try:
                self.uart.write(b'\x1B')  # ESC
                time.sleep(0.5)
            except:
                pass
            return False

    def read_sms(self):
        """Simplified SMS reading"""
        messages = []
        
        try:
            response = self.send_at('AT+CMGL="REC UNREAD"', delay=2, timeout=5)
            
            if response and b'+CMGL:' in response:
                decoded = response.decode('utf-8', 'ignore')
                lines = decoded.split('\r\n')
                
                i = 0
                while i < len(lines):
                    line = lines[i].strip()
                    
                    if line.startswith('+CMGL:'):
                        # Find message content
                        if i + 1 < len(lines):
                            message_text = lines[i + 1].strip()
                            
                            if message_text and not message_text.startswith('+'):
                                try:
                                    parts = line.split(',')
                                    msg_index = parts[0].split(':')[1].strip()
                                    sender = parts[2].strip().strip('"')
                                    command = message_text.upper().strip()
                                    
                                    print(f"SMS: {sender} -> {command}")
                                    messages.append((command, sender))
                                    
                                    # Delete message
                                    self.send_at(f'AT+CMGD={msg_index}', delay=0.5, timeout=3)
                                
                                except Exception as e:
                                    print(f"SMS parse error: {e}")
                    
                    i += 1
                                
        except Exception as e:
            print(f"SMS read error: {e}")
        
        return messages
    
    
    def check_sim_balance(self):
        """Check SIM card balance using USSD codes"""
        try:
            print("Checking SIM balance...")
            
            # Common USSD codes for different networks in Ghana
            # You may need to adjust these for your specific network
            ussd_codes = [
                "*124#",    # MTN Ghana
                "*556#",    # Vodafone Ghana  
                "*127#",    # AirtelTigo
                "*100#"     # Alternative code
            ]
            
            for code in ussd_codes:
                print(f"Trying USSD code: {code}")
                response = self.send_ussd(code)
                if response:
                    print(f"Balance response: {response}")
                    return response
            
            return "No balance information available"
            
        except Exception as e:
            print(f"Error checking balance: {e}")
            return None

    def send_ussd(self, ussd_code):
        """Send USSD command to check balance or bundle"""
        try:
            # Enable USSD result reporting
            self.send_at('AT+CUSD=1', delay=1)
            
            # Send USSD code
            command = f'AT+CUSD=1,"{ussd_code}",15'
            response = self.send_at(command, delay=3, timeout=15)
            
            if response:
                decoded = response.decode('utf-8', 'ignore')
                print(f"USSD raw response: {decoded}")
                
                # Parse USSD response
                if '+CUSD:' in decoded:
                    # Extract the actual message
                    lines = decoded.split('\n')
                    for line in lines:
                        if '+CUSD:' in line:
                            try:
                                # Format: +CUSD: 0,"Your balance is...",15
                                parts = line.split('"')
                                if len(parts) >= 2:
                                    return parts[1]  # The message content
                            except:
                                continue
                return decoded
            
            return None
            
        except Exception as e:
            print(f"Error sending USSD: {e}")
            return None

    def check_network_info(self):
        """Get network operator and registration info"""
        try:
            print("=== NETWORK INFO ===")
            
            # Get operator info
            response = self.send_at("AT+COPS?", delay=2)
            if response:
                decoded = response.decode('utf-8', 'ignore')
                print(f"Operator: {decoded}")
            
            # Get registration status
            response = self.send_at("AT+CREG?", delay=1)
            if response:
                decoded = response.decode('utf-8', 'ignore')
                print(f"Registration: {decoded}")
            
            # Get signal strength
            signal = self.get_signal_strength()
            print(f"Signal Strength: {signal}/31")
            
            print("===================")
            
        except Exception as e:
            print(f"Error checking network info: {e}")

    def debug_balance_check(self):
        """Comprehensive balance checking with multiple methods"""
        try:
            print("=== COMPREHENSIVE BALANCE CHECK ===")
            
            # Method 1: Check network first
            self.check_network_info()
            
            # Method 2: Try common USSD codes
            balance_info = self.check_sim_balance()
            if balance_info:
                print(f"Balance Info: {balance_info}")
            
            # Method 3: Try SMS-specific balance codes
            print("Checking SMS bundle specifically...")
            sms_codes = [
                "*124*1#",   # MTN SMS balance
                "*556*1#",   # Vodafone SMS balance
                "*127*7#"    # AirtelTigo SMS balance
            ]
            
            for code in sms_codes:
                print(f"Trying SMS code: {code}")
                response = self.send_ussd(code)
                if response:
                    print(f"SMS Bundle: {response}")
                    break
            
            print("=== BALANCE CHECK COMPLETE ===")
            
        except Exception as e:
            print(f"Error in debug balance check: {e}")

    # Usage functions to add to your main.py
    def check_balance_command():
        """Function to call from your main loop or manually"""
        try:
            print("Manual balance check initiated...")
            gsm.debug_balance_check()
        except Exception as e:
            print(f"Error in balance command: {e}")

    def test_sms_after_balance():
        """Test SMS sending after checking balance"""
        try:
            # First check balance
            balance = gsm.check_sim_balance()
            print(f"Current balance: {balance}")
            
            # Then try to send a test SMS
            if balance and "0" not in balance.lower():
                print("Balance seems OK, trying SMS...")
                success = gsm.send_sms("+233557533568", "Balance test SMS")
                print(f"SMS test result: {success}")
            else:
                print("Balance appears low - SMS may fail")
                
        except Exception as e:
            print(f"Error in balance test: {e}")
