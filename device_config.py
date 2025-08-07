from machine import Pin, ADC, UART

# Relay Pins
Kitchen_Socket_Pin = 18
LivingRoom_Socket_Pin = 19
Light_Pin1 = 12
Light_Pin2 = 27  # Fixed: was Light_Pin2-27
Fan_Pin = 13

# Indicator Light Pins
Blue_light_pin = 25
Red_light_pin = 26

# Current Sensor Pin
Current_Sensor_Kitchen_Pin = 33
Current_Sensor_Living_Pin = 34

# === SIM800L UART (GSM module) ===
SIM800L_TX = 17  # ESP32 TX → SIM800L RX
SIM800L_RX = 16  # ESP32 RX ← SIM800L TX
SIM800L_BAUDRATE = 9600