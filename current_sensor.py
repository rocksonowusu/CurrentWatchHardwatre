from machine import ADC, Pin
import time

class CurrentSensor:
    def __init__(self, pin, possible_sensitivities=[0.066, 0.1, 0.185]):
        self.adc = ADC(Pin(pin))
        self.adc.atten(ADC.ATTN_11DB)  # Accept up to 3.6V input
        self.adc.width(ADC.WIDTH_12BIT)  # 0 - 4095
        self.zero_offset = None
        self.sensitivity = None
        self.sensitivities = possible_sensitivities  # List of sensitivity values

    def read_raw(self):
        return self.adc.read()

    def read_voltage(self):
        raw = self.read_raw()
        voltage = raw * (3.3 / 4095)  # Assuming sensor is powered from 5V
        return round(voltage, 4)

    def calibrate_zero(self, samples=100):
        print("📏 Calibrating zero offset... (Ensure NO load)")
        voltages = []
        for _ in range(samples):
            voltages.append(self.read_voltage())
            time.sleep(0.01)
        self.zero_offset = round(sum(voltages) / len(voltages), 4)
        print(f"✅ Zero offset: {self.zero_offset}V")

        # Auto-detect best sensitivity (smallest noise fluctuation)
        min_noise = float("inf")
        best_sensitivity = None

        for sensitivity in self.sensitivities:
            diffs = []
            for v in voltages:
                diff = abs(v - self.zero_offset)
                current = diff / sensitivity
                diffs.append(current)

            avg_noise = sum(diffs) / len(diffs)
            print(f"  🔍 Sensitivity {sensitivity} → avg noise: {round(avg_noise, 4)} A")

            if avg_noise < min_noise:
                min_noise = avg_noise
                best_sensitivity = sensitivity

        self.sensitivity = best_sensitivity
        print(f"🎯 Using sensitivity: {self.sensitivity} V/A")

    def read_current(self, samples=100):
        if self.zero_offset is None or self.sensitivity is None:
            print("⚠️ Sensor not calibrated!")
            return 0.0

        squared_diffs = []
        for _ in range(samples):
            voltage = self.read_voltage()
            diff = voltage - self.zero_offset
            squared_diffs.append(diff * diff)
            time.sleep(0.002)  # Capture waveform variance

        rms_voltage = (sum(squared_diffs) / len(squared_diffs)) ** 0.5

        # Ignore noise
        if rms_voltage < 0.05:
            return 0.0

        current = rms_voltage / self.sensitivity
        return round(current, 2)
