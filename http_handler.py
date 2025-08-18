try:
    import urequests as requests
except ImportError:
    import requests
import ujson as json
import device_config as cfg
import time


class HTTPHandler:
    def __init__(self):
        self.base_url = cfg.API_BASE_URL
        self.controller_id = cfg.CONTROLLER_ID
        self.timeout = cfg.API_TIMEOUT
        
    def _make_request(self, method, endpoint, data=None):
        """Make HTTP request with CONTROLLER_ID included"""
        try:
            url = f"{self.base_url}/{endpoint.lstrip('/')}"
            
            if data is None:
                data = {}
            data['controller_id'] = self.controller_id
            
            headers = {'Content-Type': 'application/json'}
            
            print(f"🌐 Making {method} request to: {url}")
            print(f"🔍 Request data: {data}")  # DEBUG: Show what data we're sending
            
            if method.upper() == 'GET':
                # For GET requests, add CONTROLLER_ID as query parameter
                url += f"?controller_id={self.controller_id}"
                response = requests.get(url, timeout=self.timeout)
            elif method.upper() == 'POST':
                # FIXED: Add error handling and debug logging for JSON serialization
                try:
                    json_data = json.dumps(data)
                    print(f"🔍 JSON payload: {json_data}")  # DEBUG: Show actual JSON
                    print(f"🔍 JSON length: {len(json_data)} chars")  # DEBUG: Show length
                    
                    response = requests.post(url, data=json_data, headers=headers, timeout=self.timeout)
                except Exception as json_error:
                    print(f"❌ JSON serialization error: {json_error}")
                    print(f"❌ Problematic data: {data}")
                    return None
            else:
                print(f"❌ Unsupported HTTP method: {method}")
                return None
            
            print(f"🌐 Response status: {response.status_code}")
            
            # DEBUG: Show response content if there's an error
            if response.status_code != 200:
                try:
                    print(f"❌ Error response: {response.text}")
                except:
                    print("❌ Could not read error response")
            
            return response
        
        except Exception as e:
            print(f"❌ HTTP request failed: {e}")
            import sys
            sys.print_exception(e)  # Show full traceback on ESP32
            return None
        
    def register_controller(self):
        """Register this controller with the backend"""
        data = {
            'controller_id': self.controller_id,
            'device_count': 5,
            'device_types': ['light1', 'light2', 'kitchen', 'living', 'fan']
        }
        
        print(f"🔗 Registering controller: {self.controller_id}")
        print(f"🔗 URL: {self.base_url}/devices/controller/register")
        print(f"🔗 Data: {data}")
        
        response = self._make_request('POST', 'devices/controller/register/', data)
        if response and response.status_code == 200:
            print(f"✅ Controller {self.controller_id} registered successfully")
            return True
        else:
            if response:
                print(f"❌ Controller registration failed - Status: {response.status_code}")
                try:
                    error_text = response.text
                    print(f"❌ Response: {error_text}")
                except:
                    print("❌ Could not read response text")
            else:
                print(f"❌ Controller registration failed - No response")
            return False
        
    def get_device_commands(self):
        """Check for pending commands from the backend"""
        response = self._make_request('GET', 'devices/commands/')
        
        if response and response.status_code == 200:
            try:
                commands = response.json().get('commands', [])
                return commands
            except:
                print("❌ Failed to parse commands response")
                return []
        return []
    
    def send_device_status(self, device_status):
        """Send current device status to backend"""
        data = {
            'device_status': device_status,
            'timestamp': time.time()
        }
        
        response = self._make_request('POST', 'devices/status/', data)
        if response and response.status_code == 200:
            print("✅ Device status sent successfully")
            return True
        else:
            print("❌ Failed to send device status")
            return False
        
    def send_alert(self, device_name, alert_type, message):
        """Send alert to backend - FIXED with proper message handling"""
        # FIXED: Clean the message to prevent JSON issues
        clean_message = self._clean_message(message)
        
        data = {
            'device_name': device_name,
            'alert_type': alert_type, 
            'message': clean_message,
            'timestamp': time.time()
        }
        
        print(f"🚨 Sending alert: {alert_type} for {device_name}")
        print(f"🔍 Original message: '{message}'")
        print(f"🔍 Cleaned message: '{clean_message}'")
        
        response = self._make_request('POST', 'devices/alerts/', data)
        if response and response.status_code == 200:
            print("✅ Alert sent successfully")
            return True
        else:
            print("❌ Failed to send alert")
            if response:
                print(f"❌ Status: {response.status_code}")
            return False
    
    def _clean_message(self, message):
        """Clean message content to prevent JSON parsing issues"""
        if not message:
            return ""
        
        # Convert to string if not already
        clean_msg = str(message)
        
        # FIXED: Remove emoji and special characters that cause JSON issues
        # Replace common emoji with text equivalents
        replacements = {
            '❌': '[ERROR]',
            '⚠️': '[WARNING]',
            '✅': '[OK]',
            '🔒': '[LOCKED]',
            '🚨': '[ALERT]',
            '📱': '[SMS]',
            '🌐': '[HTTP]',
            '🔓': '[UNLOCKED]',
            '\n': ' ',
            '\r': ' ',
            '\t': ' ',
            '"': "'",  # Replace double quotes with single quotes
        }
        
        for old, new in replacements.items():
            clean_msg = clean_msg.replace(old, new)
        
        # Remove any remaining non-ASCII characters
        clean_msg = ''.join(char if ord(char) < 128 else '?' for char in clean_msg)
        
        # Limit message length to prevent buffer issues
        if len(clean_msg) > 150:
            clean_msg = clean_msg[:147] + "..."
        
        # Remove multiple spaces
        while '  ' in clean_msg:
            clean_msg = clean_msg.replace('  ', ' ')
        
        return clean_msg.strip()
        
    def confirm_command_execution(self, command_id):
        """Confirm command was executed"""
        try:
            data = {
                'command_id': command_id
            }
            # Fixed endpoint - removed trailing slash to match Django view
            response = self._make_request('POST', '/devices/commands/executed/', data)
            if response and response.status_code == 200:
                print("✅ Command execution confirmed")
                return True
            else:
                print(f"❌ Failed to confirm command execution - Status: {response.status_code if response else 'No response'}")
                return False
        except Exception as e:
            print(f"❌ Error confirming command execution: {e}")
            return False