import network
import time
import device_config as cfg

class WiFiHandler:
    def __init__(self):
        self.wlan = network.WLAN(network.STA_IF)
        self.connected = False
        
    def connect(self, ssid=None, password=None):
        """Connect to WiFi with robust error handling"""
        if ssid is None:
            ssid = cfg.WIFI_SSID
        if password is None:
            password = cfg.WIFI_PASSWORD
        
        try:
            # Reset WiFi interface to clear any errors
            self.wlan.active(False)
            time.sleep(1)
            self.wlan.active(True)
            time.sleep(1)
            
            if not self.wlan.isconnected():
                print('📶 Connecting to WiFi...')
                
                # Disconnect from any existing connection first
                if self.wlan.status() != network.STAT_IDLE:
                    self.wlan.disconnect()
                    time.sleep(2)
                
                self.wlan.connect(ssid, password)
                
                # Wait for connection with better status checking
                timeout = 15  # Increased timeout
                start_time = time.time()
                
                while timeout > 0:
                    status = self.wlan.status()
                    
                    if self.wlan.isconnected():
                        print(f'\n✅ WiFi Connected! IP: {self.wlan.ifconfig()[0]}')
                        self.connected = True
                        if hasattr(self, 'relay') and self.relay:
                            self.relay.blink_indicator('blue', 3)
                        return True
                    elif status == network.STAT_WRONG_PASSWORD:
                        print('\n❌ WiFi: Wrong password')
                        self.connected = False
                        if hasattr(self, 'relay') and self.relay:
                            self.relay.blink_indicator('red', 3)
                        return False
                    elif status == network.STAT_NO_AP_FOUND:
                        print('\n❌ WiFi: Network not found')
                        self.connected = False
                        if hasattr(self, 'relay') and self.relay:
                            self.relay.blink_indicator('red', 3)
                        return False
                    elif status == network.STAT_CONNECT_FAIL:
                        print('\n❌ WiFi: Connection failed')
                        self.connected = False
                        if hasattr(self, 'relay') and self.relay:
                            self.relay.blink_indicator('red', 3)
                        return False
                    
                    time.sleep(1)
                    timeout -= 1
                    print('.', end='')
                    
                print('\n❌ WiFi connection timeout')
                self.connected = False
                if hasattr(self, 'relay') and self.relay:
                    self.relay.blink_indicator('red', 3)
                return False
            else:
                print('✅ Already connected to WiFi')
                self.connected = True
                return True
                
        except OSError as e:
            print(f'\n❌ WiFi OSError: {e}')
            # Try to recover from WiFi internal error
            try:
                self.wlan.active(False)
                time.sleep(2)
                self.wlan.active(True)
                time.sleep(2)
            except:
                pass
            self.connected = False
            return False
        except Exception as e:
            print(f'\n❌ WiFi Error: {e}')
            self.connected = False
            if hasattr(self, 'relay') and self.relay:
                self.relay.blink_indicator('blue', 3)
            return False
            
    def is_connected(self):
        """Check if WiFi is connected"""
        try:
            self.connected = self.wlan.isconnected()
            return self.connected
        except:
            self.connected = False
            return False
    
    def disconnect(self):
        """Disconnect from WiFi"""
        try:
            if self.wlan.isconnected():
                self.wlan.disconnect()
                self.connected = False
                print('📶 WiFi disconnected')
        except Exception as e:
            print(f'❌ Error disconnecting WiFi: {e}')
            
    def get_status(self):
        """Get detailed WiFi status"""
        try:
            status_codes = {
                network.STAT_IDLE: "IDLE",
                network.STAT_CONNECTING: "CONNECTING", 
                network.STAT_WRONG_PASSWORD: "WRONG_PASSWORD",
                network.STAT_NO_AP_FOUND: "NO_AP_FOUND",
                network.STAT_CONNECT_FAIL: "CONNECT_FAIL",
                network.STAT_GOT_IP: "GOT_IP"
            }
            
            status_code = self.wlan.status()
            status_text = status_codes.get(status_code, f"UNKNOWN({status_code})")
            
            return {
                'status_code': status_code,
                'status_text': status_text,
                'is_connected': self.wlan.isconnected(),
                'ip': self.wlan.ifconfig()[0] if self.wlan.isconnected() else None
            }
        except Exception as e:
            return {'error': str(e)}