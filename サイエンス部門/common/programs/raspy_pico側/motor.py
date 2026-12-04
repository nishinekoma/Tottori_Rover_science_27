import time
from machine import I2C, Pin

# ===== PCA9685設定 =====
I2C_ID = 0
I2C_SDA = 0
I2C_SCL = 1
I2C_FREQ = 100000
PCA_ADDRESS = 0x40
PWM_FREQ = 50
OSC_CLOCK = 25000000

# ===== チャンネル =====
SHAFT_CHANNEL = 0
SAND_CHANNEL = 4
GATE_CHANNEL = 8

# ===== シャフト設定（CH0：goBILDA連続回転モード） =====
SPEED_CM_PER_SEC = 5.25  # 実機で移動距離を測定後に更新する
SHAFT_STOP_PULSE_US = 1500  # 停止位置の初期値。実機で微調整する
SHAFT_MIN_PULSE_US = 900
SHAFT_MAX_PULSE_US = 2100
CONTROL_INTERVAL_MS = 20

# ===== SG90設定 =====
GATE_OPEN_PULSE_US = 2500
GATE_CLOSED_PULSE_US = 500

# ===== MG996R設定 =====
SAND_0_DEG_PULSE_US = 571
SAND_180_DEG_PULSE_US = 2411


class StopRequested(Exception):
    pass


class PCA9685:
    def __init__(self, i2c_bus, address=PCA_ADDRESS):
        self.i2c = i2c_bus
        self.address = address

    def read8(self, reg):
        return self.i2c.readfrom_mem(
            self.address, reg, 1
        )[0]

    def write8(self, reg, value):
        self.i2c.writeto_mem(
            self.address,
            reg,
            bytes([value & 0xFF])
        )

    def set_freq(self, freq_hz):
        """内部クロックを使用してPCA9685を初期化する。"""

        prescale = int(
            OSC_CLOCK / (4096 * freq_hz) - 1 + 0.5
        )

        # AI=1、SLEEP=1、EXTCLK=0
        self.write8(0x00, 0x30)
        time.sleep_ms(5)

        # 周波数設定
        self.write8(0xFE, prescale)

        # スリープ解除
        self.write8(0x00, 0x20)
        time.sleep_ms(5)

        # RESTART + AI
        self.write8(0x00, 0xA0)
        time.sleep_ms(5)

        # 設定確認
        mode1 = self.read8(0x00)
        actual_prescale = self.read8(0xFE)

        if mode1 & 0x50:
            raise OSError(
                "PCA9685のSLEEPまたはEXTCLKが有効です: 0x{:02X}".format(
                    mode1
                )
            )

        if actual_prescale != prescale:
            raise OSError(
                "PCA9685のPRESCALE不一致: {}".format(
                    actual_prescale
                )
            )

        print(
            "[PCA9685] 初期化完了 MODE1=0x{:02X} PRESCALE={}".format(
                mode1, actual_prescale
            )
        )

    def set_pwm(self, channel, on_time, off_time):
        data = bytes((
            on_time & 0xFF,
            (on_time >> 8) & 0x0F,
            off_time & 0xFF,
            (off_time >> 8) & 0x1F,
        ))

        self.i2c.writeto_mem(
            self.address,
            0x06 + 4 * channel,
            data
        )

    def set_pulse_us(self, channel, pulse_us):
        count = int(
            pulse_us * 4096.0 / 20000.0 + 0.5
        )

        self.set_pwm(channel, 0, count)
        return count

    def spin(self, channel, direction="right", speed=100):
        """CH0の連続回転サーボを方向・速度指定で動かす。"""
        if channel != SHAFT_CHANNEL:
            raise ValueError("spin()はシャフト用CH0専用です")

        if direction not in ("left", "right"):
            raise ValueError("directionは'left'または'right'を指定してください")

        speed = max(0, min(100, speed))

        # 0%は停止基準、100%はメーカー指定範囲の端まで指令する。
        pulse_range = min(
            SHAFT_STOP_PULSE_US - SHAFT_MIN_PULSE_US,
            SHAFT_MAX_PULSE_US - SHAFT_STOP_PULSE_US
        )
        offset_us = int(pulse_range * (speed / 100.0) + 0.5)

        pulse_us = (
            SHAFT_STOP_PULSE_US + offset_us
            if direction == "left"
            else SHAFT_STOP_PULSE_US - offset_us
        )

        self.set_pulse_us(channel, pulse_us)

    def force_stop(self, channel):
        if channel == SHAFT_CHANNEL:
            # 連続回転サーボは信号を切らず、中立パルスを出して停止させる。
            self.set_pulse_us(
                SHAFT_CHANNEL,
                SHAFT_STOP_PULSE_US
            )
        else:
            # CH4・CH8は従来どおりFULL_OFFにする。
            self.i2c.writeto_mem(
                self.address,
                0x06 + 4 * channel,
                bytes([0, 0, 0, 0x10])
            )

    def disable_all_motors(self):
        self.force_stop(SHAFT_CHANNEL)
        self.force_stop(SAND_CHANNEL)
        self.force_stop(GATE_CHANNEL)


def create_pca():
    i2c = I2C(
        I2C_ID,
        sda=Pin(I2C_SDA),
        scl=Pin(I2C_SCL),
        freq=I2C_FREQ
    )

    if PCA_ADDRESS not in i2c.scan():
        raise OSError(
            "PCA9685 (0x40) が見つかりません"
        )

    pca = PCA9685(i2c, PCA_ADDRESS)
    pca.set_freq(PWM_FREQ)

    return pca


def _check_stop(stop_check):
    if stop_check is not None and stop_check():
        raise StopRequested("STOP requested")


# ===== ゲート制御 =====
def set_gate_open(pca):
    pca.set_pulse_us(
        GATE_CHANNEL,
        GATE_OPEN_PULSE_US
    )


def set_gate_closed(pca):
    pca.set_pulse_us(
        GATE_CHANNEL,
        GATE_CLOSED_PULSE_US
    )


# ===== 砂採取機構 =====
def set_sand_pulse(pca, pulse_us):
    """MG996Rに指定したパルス幅を出力する。"""

    if not (
        SAND_0_DEG_PULSE_US
        <= pulse_us
        <= SAND_180_DEG_PULSE_US
    ):
        raise ValueError(
            "砂採取サーボのパルス幅が範囲外です"
        )

    count = pca.set_pulse_us(
        SAND_CHANNEL,
        pulse_us
    )

    print(
        "[Sand] CH{}: {} us / count={}".format(
            SAND_CHANNEL,
            pulse_us,
            count
        )
    )

    return count


def set_sand_angle(pca, angle):
    """MG996Rを0～180度の範囲で指定角度へ動かす。"""

    if not 0 <= angle <= 180:
        raise ValueError(
            "砂採取サーボの角度は0～180度で指定してください"
        )

    pulse_us = SAND_0_DEG_PULSE_US + (
        (SAND_180_DEG_PULSE_US - SAND_0_DEG_PULSE_US)
        * angle / 180.0
    )

    pulse_us = int(pulse_us + 0.5)

    return set_sand_pulse(pca, pulse_us)


def move_sand_to_180(pca, hold_seconds=1.0, stop_check=None):
    """MG996Rを180度へ動かし、指定秒数保持する。"""

    _check_stop(stop_check)

    set_sand_pulse(
        pca,
        SAND_180_DEG_PULSE_US
    )

    end_ms = time.ticks_add(
        time.ticks_ms(),
        int(hold_seconds * 1000)
    )

    while time.ticks_diff(
        end_ms, time.ticks_ms()
    ) > 0:

        _check_stop(stop_check)

        remaining = time.ticks_diff(
            end_ms, time.ticks_ms()
        )

        time.sleep_ms(
            min(CONTROL_INTERVAL_MS, max(1, remaining))
        )

    _check_stop(stop_check)


# ===== 全出力停止 =====
def stop_all_outputs(pca=None):
    if pca is None:
        pca = create_pca()

    pca.disable_all_motors()


# ===== シャフト動作 =====
def _run_shaft_for_time(
    pca,
    run_time,
    direction,
    speed,
    stop_check=None
):
    if run_time <= 0:
        raise ValueError(
            "シャフト動作時間が不正です"
        )

    total_ms = int(run_time * 1000)
    start_ms = time.ticks_ms()

    try:
        _check_stop(stop_check)

        pca.spin(
            SHAFT_CHANNEL,
            direction=direction,
            speed=speed
        )

        while True:
            _check_stop(stop_check)

            remaining_ms = (
                total_ms
                - time.ticks_diff(
                    time.ticks_ms(), start_ms
                )
            )

            if remaining_ms <= 0:
                break

            time.sleep_ms(
                min(CONTROL_INTERVAL_MS, remaining_ms)
            )

        _check_stop(stop_check)

    finally:
        pca.force_stop(SHAFT_CHANNEL)


def move_arm_by_distance(
    distance_cm,
    direction="right",
    speed=100,
    margin_cm=8.0,
    initial_offset_cm=9.0,
    stop_check=None,
    pca=None
):
    """距離から算出した時間だけCH0を伸長方向へ動かす。"""

    actual_move_cm = (
        distance_cm
        + margin_cm
        - initial_offset_cm
    )

    if actual_move_cm <= 0:
        raise ValueError(
            "算出シャフト移動距離が0以下です: {:.2f} cm".format(
                actual_move_cm
            )
        )

    if pca is None:
        pca = create_pca()

    pca.force_stop(SHAFT_CHANNEL)

    _run_shaft_for_time(
        pca,
        actual_move_cm / SPEED_CM_PER_SEC,
        direction,
        speed,
        stop_check
    )

    return actual_move_cm


def retract_arm(
    move_cm,
    extra_seconds=4.0,
    direction="left",
    speed=100,
    stop_check=None,
    pca=None
):
    """移動距離相当時間＋追加時間だけCH0を格納方向へ動かす。"""

    if move_cm <= 0:
        raise ValueError(
            "格納距離は0より大きい値にしてください"
        )

    if extra_seconds < 0:
        raise ValueError(
            "追加時間は0以上にしてください"
        )

    if pca is None:
        pca = create_pca()

    total_run_time = (
        move_cm / SPEED_CM_PER_SEC
        + extra_seconds
    )

    _run_shaft_for_time(
        pca,
        total_run_time,
        direction,
        speed,
        stop_check
    )

    return total_run_time


def retract_arm_with_gate_close(
    move_cm,
    extra_seconds=4.0,
    close_gate_before_end_sec=2.0,
    direction="left",
    speed=100,
    gate_close_callback=None,
    stop_check=None,
    pca=None
):
    """シャフト格納終了の指定秒数前にゲートを閉じる。"""

    if move_cm <= 0:
        raise ValueError(
            "格納距離は0より大きい値にしてください"
        )

    if extra_seconds < 0:
        raise ValueError(
            "追加時間は0以上にしてください"
        )

    if close_gate_before_end_sec < 0:
        raise ValueError(
            "ゲート閉鎖タイミングは0以上にしてください"
        )

    if pca is None:
        pca = create_pca()

    total = (
        move_cm / SPEED_CM_PER_SEC
        + extra_seconds
    )

    total_ms = int(total * 1000)
    close_ms = int(close_gate_before_end_sec * 1000)

    start_ms = time.ticks_ms()
    callback_done = False

    try:
        _check_stop(stop_check)

        pca.spin(
            SHAFT_CHANNEL,
            direction=direction,
            speed=speed
        )

        while True:
            _check_stop(stop_check)

            elapsed_ms = time.ticks_diff(
                time.ticks_ms(), start_ms
            )

            remaining = total_ms - elapsed_ms

            if (
                not callback_done
                and gate_close_callback is not None
                and remaining <= close_ms
            ):
                gate_close_callback()
                callback_done = True

            if remaining <= 0:
                break

            time.sleep_ms(
                min(CONTROL_INTERVAL_MS, remaining)
            )

        _check_stop(stop_check)

    finally:
        pca.force_stop(SHAFT_CHANNEL)

    return total