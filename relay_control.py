from machine import Pin
import device_config as cfg

class RelayController:
    def __init__(self):
        # Device relays
        self.relays = {
            'kitchen': Pin(cfg.Kitchen_Socket_Pin, Pin.OUT),
            'living': Pin(cfg.LivingRoom_Socket_Pin, Pin.OUT),
            'light1': Pin(cfg.Light_Pin1, Pin.OUT),
            'light2': Pin(cfg.Light_Pin2, Pin.OUT),
            'fan': Pin(cfg.Fan_Pin, Pin.OUT),
        }
        
        # Indicator relays (active-low: 0 = ON, 1 = OFF)
        self.indicators = {
            'blue': Pin(cfg.Blue_light_pin, Pin.OUT),
            'red': Pin(cfg.Red_light_pin, Pin.OUT)
        }
        
        # Set all to OFF initially
        for pin in self.relays.values():
            pin.value(1)  # OFF
        for pin in self.indicators.values():
            pin.value(1)  # OFF
    
    # Device relay control
    def turn_on(self, device):
        if device in self.relays:
            self.relays[device].value(0)  # Active-low
    
    def turn_off(self, device):
        if device in self.relays:
            self.relays[device].value(1)
    
    def toggle(self, device):
        if device in self.relays:
            current = self.relays[device].value()
            self.relays[device].value(0 if current else 1)
            return self.relays[device].value() == 0  # Return True if now ON
    
    def is_on(self, device):
        """Check if a device is currently on"""
        if device in self.relays:
            return self.relays[device].value() == 0  # Active-low logic
        return False
    
    # Indicator relay control
    def indicator_on(self, color):
        if color in self.indicators:
            self.indicators[color].value(0)
    
    def indicator_off(self, color):
        if color in self.indicators:
            self.indicators[color].value(1)
    
    def indicator_toggle(self, color):
        if color in self.indicators:
            current = self.indicators[color].value()
            self.indicators[color].value(0 if current else 1)
            
    def blink_indicator(self, color, times=3, delay=0.3):
        """Blink indicator a specified number of times"""
        if color in self.indicators:
            import time
            for _ in range(times):
                self.indicators[color].value(0)  # ON
                time.sleep(delay)
                self.indicators[color].value(1)  # OFF
                time.sleep(delay)
