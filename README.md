# Daylight Alarm

MicroPython v1.29.0 on a Lolin S2 Mini (ESP32-S2), programmed over Wi-Fi.

## Layout

- `device/`: files copied to the board's root
  - `boot.py`: connects to Wi-Fi (hostname `daylight-alarm`) and starts WebREPL
  - `main.py`: wires the buttons to the LED strip (subscribes to button events)
  - `button.py`, `light.py`, `events.py`, `log.py`: interrupt-driven buttons,
    the fading strip, the publish/subscribe helper and the log they share
  - `api.py`: the HTTP API (below), served by `microdot.py` (Microdot 2.8.0,
    vendored from https://github.com/miguelgrinberg/microdot); `alarm.py`: the sunrise alarm;
    `clock.py`: NTP time and the time zone (CET/CEST, set in `config.py`)
  - `config.py`: pins and tuning, read directly by the button and light code
  - `secrets.py`: Wi-Fi name and password, WebREPL password (not in git)
- `tools/push.py`: uploads code over Wi-Fi (standard-library Python only)
- `firmware/`: the MicroPython image that was flashed

## HTTP API

Served on port 80. Replies are JSON. Use `curl -4` with the `.local` name: the
IPv6 lookup otherwise stalls for ~5 s.

```bash
curl -4 daylight-alarm.local/                       # state: on, brightness, alarm
curl -4 daylight-alarm.local/brightness             # brightness in %, an int (0 when off)
curl -4 -X POST daylight-alarm.local/brightness?percent=40  # fade to 40 % (0 fades off); -d 40 works too
curl -4 -X POST daylight-alarm.local/toggle         # flip on/off
curl -4 -X POST daylight-alarm.local/toggle?on=true # or on=false; body {"on": true} works too
curl -4 -X POST daylight-alarm.local/up             # one step brighter, like a button click
curl -4 -X POST daylight-alarm.local/down           # one step darker
curl -4 -X POST daylight-alarm.local/alarm?time=07:30  # full brightness at the next 07:30
curl -4 daylight-alarm.local/alarm                  # the alarm, if set
curl -4 daylight-alarm.local/alarm/time             # just its time, "07:30", or null
curl -4 -X DELETE daylight-alarm.local/alarm        # cancel (or POST /alarm/cancel)
```

The alarm starts a sunrise 30 minutes before the set time (`SUNRISE_MINUTES`)
and reaches 100 % at that time. It rings once and survives a reboot. Any button
press, or `/toggle`, `/up`, `/down`, `/brightness`, during the sunrise stops it.
Every brightness change fades at the speed of the buttons (`RAMP_PERCENT_PER_S`).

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
