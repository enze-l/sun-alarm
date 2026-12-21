# Timestamped log lines, shown by `tools/push.py monitor`.

import time


def log(msg):
    t = time.ticks_ms()
    print("[%7d.%03d] %s" % (t // 1000, t % 1000, msg))
