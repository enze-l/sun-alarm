# Runs on every boot: connects to Wi-Fi and starts WebREPL so the board
# can be programmed remotely. Keep this file small and safe: if it fails,
# the board is still reachable over USB.

import time

import network
import webrepl
from machine import Pin

HOSTNAME = "daylight-alarm"  # reachable as daylight-alarm.local
WIFI_TIMEOUT_S = 20

led = Pin(15, Pin.OUT)  # S2 Mini onboard LED


def connect_wifi(ssid, password):
    network.hostname(HOSTNAME)
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if not wlan.isconnected():
        print("Wi-Fi: connecting to", ssid)
        wlan.connect(ssid, password)
        start = time.ticks_ms()
        while not wlan.isconnected():
            if time.ticks_diff(time.ticks_ms(), start) > WIFI_TIMEOUT_S * 1000:
                print("Wi-Fi: timed out, status", wlan.status())
                wlan.active(False)
                return None
            led.value(not led.value())  # blink while connecting
            time.sleep_ms(250)
    led.value(0)
    ip = wlan.ifconfig()[0]
    print("Wi-Fi: connected, IP", ip, "/", HOSTNAME + ".local")
    return ip


try:
    import secrets

    if connect_wifi(secrets.WIFI_SSID, secrets.WIFI_PASSWORD):
        webrepl.start(password=secrets.WEBREPL_PASSWORD)
except ImportError:
    print("boot: no secrets.py on the board, skipping Wi-Fi")
except Exception as e:
    print("boot: Wi-Fi/WebREPL setup failed:", repr(e))
