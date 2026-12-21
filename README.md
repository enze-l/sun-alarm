# Daylight Alarm

MicroPython v1.29.0 on a Lolin S2 Mini (ESP32-S2), programmed over Wi-Fi.

## Layout

- `device/`: files copied to the board's root
  - `boot.py`: connects to Wi-Fi (hostname `daylight-alarm`) and starts WebREPL
  - `main.py`: wires the buttons to the LED strip (subscribes to button events)
  - `button.py`, `light.py`, `events.py`, `log.py`: interrupt-driven buttons,
    the fading strip, the publish/subscribe helper and the log they share
  - `config.py`: pins and tuning, read directly by the button and light code
  - `secrets.py`: Wi-Fi name and password, WebREPL password (not in git)
- `tools/push.py`: uploads code over Wi-Fi (standard-library Python only)
- `firmware/`: the MicroPython image that was flashed

## Programming over Wi-Fi

```bash
tools/push.py                         # upload everything in device/ and reset
tools/push.py put device/main.py      # upload one file, no reset
tools/push.py exec "print(1+1)"       # run a line on the board
tools/push.py reset                   # reboot the board
```

The board is found as `daylight-alarm.local`. If that name doesn't resolve,
use `--host <ip>` or set `DAYLIGHT_HOST`.

The browser WebREPL client (https://micropython.org/webrepl) also works:
connect to `ws://daylight-alarm.local:8266`.

## Over USB (fallback)

```bash
.venv/bin/mpremote connect /dev/cu.usbmodem* repl
.venv/bin/mpremote connect /dev/cu.usbmodem* cp device/*.py :
```

The USB port name changes after resets (`ls /dev/cu.usb*`). If the board
doesn't respond, enter download mode: hold **0**, tap **RST**, release **0**.

## If Wi-Fi breaks

If a bad `boot.py` or a wrong Wi-Fi password locks you out, reconnect over USB
and copy fixed files with `mpremote`. The ESP32-S2 only supports 2.4 GHz Wi-Fi.
