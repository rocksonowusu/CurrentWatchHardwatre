from machine import Pin
import device_config as cfg
import time

class Indicator:
    def __init__(self):
        self.blue = Pin(cfg.Blue_light_pin, Pin.OUT)
        self.red = Pin(cfg.Red_light_pin, Pin.OUT)

    def show_normal(self):
        self.blue.value(0)  # ON if active-low
        self.red.value(1)   # OFF

    def show_alert(self):
        self.red.value(0)   # ON
        self.blue.value(1)  # OFF

    def show_off(self):
        self.red.value(1)   # OFF
        self.blue.value(1)  # OFF or ON depending on design

    def blink_alert(self, times=5, delay=0.3):
        for _ in range(times):
            self.red.value(0)   # ON
            self.blue.value(1)  # OFF
            time.sleep(delay)
            self.red.value(1)   # OFF
            time.sleep(delay)
    def blink(self, pin, times=3, delay=0.3):
        for _ in range(times):
            pin.value(0)
            time.sleep(delay)
            pin.value(1)
            time.sleep(delay)

    def blink_red(self, times=3, delay=0.3):
        self.blink(self.red, times, delay)

    def blink_blue(self, times=3, delay=0.3):
        self.blink(self.blue, times, delay)
        
    def turn_on_blue(self):
        self.blue.value(0)  # ON

    def turn_off_blue(self):
        self.blue.value(1)  # OFF
