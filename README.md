# CurrentWatch — Hardware / Firmware

Firmware for the CurrentWatch IoT system: an ESP32-based device that measures
⟨electrical current / power usage⟩ and streams readings to the CurrentWatch dashboard.

> 🔗 Frontend dashboard: [CurrentWatchFrontend](https://github.com/rocksonowusu/CurrentWatchFrontend)

## What it does
- Reads ⟨current via an ACS712 / SCT-013 sensor⟩ on the ESP32
- ⟨Processes / averages⟩ the readings on-device
- Sends data to ⟨the backend / dashboard⟩ over ⟨Wi-Fi via HTTP / MQTT⟩

## Hardware
- ESP32 ⟨dev board model⟩
- ⟨Current sensor — e.g. ACS712 20A⟩
- ⟨Any other components: resistors, display, etc.⟩

## Tech
- MicroPython
- ⟨Libraries used⟩

## Getting started
1. Flash MicroPython onto the ESP32
2. Set your Wi-Fi and endpoint config in ⟨config.py⟩
3. Upload the files with ⟨Thonny / ampy / mpremote⟩
4. ⟨Reset the board — it begins sending readings⟩

## Status
⟨Working prototype / in development⟩
