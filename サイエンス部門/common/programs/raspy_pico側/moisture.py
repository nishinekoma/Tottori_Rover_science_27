from machine import ADC, Pin
import time

# Capacitive Soil Moisture Sensor v1.2
# VCC  -> Pico 3V3 OUT (physical pin 36)
# GND  -> Pico GND      (physical pin 38)
# AOUT -> Pico GP26     (physical pin 31 / ADC0)

MOISTURE_ADC_PIN = 26
SAMPLE_INTERVAL_MS = 1000
AVERAGE_COUNT = 10
ADC_MAX = 65535
ADC_REFERENCE_V = 3.3

# Provisional reference values from a blog test of the same v1.2 type.
# Air: dry-side reference. Water: wet-side reference.
# Replace these with values measured from YOUR sensor.
AIR_REFERENCE_V = 2.30
WATER_REFERENCE_V = 0.95

# Relative-index bands. These are operational labels, not scientific
# volumetric water-content thresholds.
DRY_LIMIT_PCT = 33.0
WET_LIMIT_PCT = 66.0

def read_sensor(adc):
    total = 0
    for _ in range(AVERAGE_COUNT):
        total += adc.read_u16()
        time.sleep_ms(10)

    raw = total // AVERAGE_COUNT
    voltage = raw * ADC_REFERENCE_V / ADC_MAX
    return raw, voltage

def classify_moisture(voltage):
    span = AIR_REFERENCE_V - WATER_REFERENCE_V
    if span <= 0:
        return None, "基準値エラー"

    # Output voltage decreases as moisture increases.
    index = (AIR_REFERENCE_V - voltage) / span * 100.0
    index = max(0.0, min(100.0, index))

    if index < DRY_LIMIT_PCT:
        judgement = "乾燥寄り"
    elif index < WET_LIMIT_PCT:
        judgement = "中間"
    else:
        judgement = "湿潤寄り"

    return index, judgement

def main():
    adc = ADC(Pin(MOISTURE_ADC_PIN))
    start_ms = time.ticks_ms()

    print("土壌水分センサー v1.2 測定開始")
    print("基準: 空気中={:.2f}V / 水中={:.2f}V".format(
        AIR_REFERENCE_V, WATER_REFERENCE_V))
    print("注意: 相対指標であり、体積含水率(VWC)や実際の水分率ではありません。")
    print("経過時間_ms,ADC_raw,電圧_V,相対水分指標_%,判定")

    try:
        while True:
            raw, voltage = read_sensor(adc)
            elapsed_ms = time.ticks_diff(time.ticks_ms(), start_ms)
            index, judgement = classify_moisture(voltage)

            if index is None:
                print("{},{},{:.3f},,{}".format(
                    elapsed_ms, raw, voltage, judgement))
            else:
                print("{},{},{:.3f},{:.1f},{}".format(
                    elapsed_ms, raw, voltage, index, judgement))

            time.sleep_ms(SAMPLE_INTERVAL_MS)

    except KeyboardInterrupt:
        print("停止操作を受け付けました。")
    finally:
        print("測定プログラムを終了しました。")

if __name__ == "__main__":
    main()

