import time
from motor import create_pca, SHAFT_CHANNEL

# ===== goBILDA CH0（連続回転モード）テスト設定 =====
DIRECTION = "right"  # 逆方向を試す場合は "left"
SPEED = 100           # 0～100。初回は低速から確認すること
RUN_TIME_SEC = 1.0    # 動作時間（秒）

pca = None

try:
    print("PCA9685初期化")
    pca = create_pca()

    print("CH0（goBILDA）を{}方向・速度{}で{}秒動かします".format(
        DIRECTION, SPEED, RUN_TIME_SEC
    ))

    # 連続回転サーボを中立パルスで停止させてからテスト開始
    pca.force_stop(SHAFT_CHANNEL)
    time.sleep_ms(500)

    pca.spin(
        SHAFT_CHANNEL,
        direction=DIRECTION,
        speed=SPEED
    )
    time.sleep_ms(int(RUN_TIME_SEC * 1000))

    print("動作時間終了。CH0を停止します")

finally:
    if pca is not None:
        # goBILDAの停止基準パルスを出力
        pca.force_stop(SHAFT_CHANNEL)
        print("CH0停止指令完了")