# HTTP API on port config.HTTP_PORT (http://daylight-alarm.local/). JSON replies.
#
#   GET    /              state: {"on", "brightness", "alarm"}
#   GET    /brightness    current brightness in percent, an int (0 while off)
#   POST   /toggle        on/off; ?on=true / ?on=false (or body {"on": true}) sets it
#   POST   /up            one step brighter, like a short press of the right button
#   POST   /down          one step darker, like a short press of the left button
#   GET    /alarm         the alarm, if one is set
#   POST   /alarm         ?time=07:30 (or body {"time": "07:30"}): sunrise ending then
#   DELETE /alarm         cancel the alarm (POST /alarm/cancel does the same)
#
# Parameters can come in the query string, a JSON body or a form body.

import json
import sys

import asyncio

import clock
import config
from log import log

TIMEOUT_S = 5
REASONS = {200: "OK", 400: "Bad Request", 404: "Not Found", 405: "Method Not Allowed",
           500: "Internal Server Error", 503: "Service Unavailable"}


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _unquote(s):
    s = s.replace("+", " ")
    parts = s.split("%")
    out = bytearray(parts[0].encode())
    for p in parts[1:]:
        try:
            out.append(int(p[:2], 16))
            out.extend(p[2:].encode())
        except ValueError:
            out.extend(("%" + p).encode())
    return out.decode()


def _parse_form(s):
    params = {}
    for pair in s.split("&"):
        if pair:
            k, _, v = pair.partition("=")
            params[_unquote(k)] = _unquote(v)
    return params


def _parse_bool(value):
    if isinstance(value, bool):
        return value
    s = str(value).strip().lower()
    if s in ("1", "true", "on", "yes"):
        return True
    if s in ("0", "false", "off", "no"):
        return False
    raise HttpError(400, "expected true or false, got %r" % value)


def _parse_time(value):
    parts = str(value).strip().split(":")
    try:
        if len(parts) not in (2, 3):
            raise ValueError
        h, m, s = (int(p) for p in parts + ["0"] * (3 - len(parts)))
        if not (0 <= h < 24 and 0 <= m < 60 and 0 <= s < 60):
            raise ValueError
    except ValueError:
        raise HttpError(400, "time must be HH:MM or HH:MM:SS, got %r" % value)
    return h, m, s


class Api:
    def __init__(self, light, alarm):
        self.light = light
        self.alarm = alarm

    async def start(self):
        await asyncio.start_server(self._serve, "0.0.0.0", config.HTTP_PORT)
        log("api: listening on port %d" % config.HTTP_PORT)

    def _state(self):
        return {"on": self.light.on, "brightness": self._brightness(), "alarm": self.alarm.state()}

    def _brightness(self):
        b = self.light.brightness()
        return max(1, round(b)) if b > 0 else 0  # a faint glow still reads as on

    def _route(self, method, path, params):
        path = path.rstrip("/") or "/"

        def allow(*methods):
            if method not in methods:
                raise HttpError(405, "%s needs %s" % (path, " or ".join(methods)))

        if path == "/":
            allow("GET")
            return self._state()
        if path == "/brightness":
            allow("GET")
            return self._brightness()
        if path == "/toggle":
            allow("POST")
            self.alarm.interrupt()
            if params.get("on") is None:
                self.light.toggle()
            else:
                self.light.switch(_parse_bool(params["on"]))
            return self._state()
        if path in ("/up", "/down"):
            allow("POST")
            self.alarm.interrupt()
            self.light.change(config.STEP_PERCENT if path == "/up" else -config.STEP_PERCENT)
            return self._state()
        if path == "/alarm":
            allow("GET", "POST", "PUT", "DELETE")
            if method == "DELETE":
                self.alarm.cancel()
            elif method != "GET":
                if "time" not in params:
                    raise HttpError(400, "give the alarm time, e.g. ?time=07:30")
                hms = _parse_time(params["time"])
                if not clock.synced():
                    raise HttpError(503, "the clock isn't set yet (no NTP), try again shortly")
                self.alarm.set(clock.next_time_of_day(*hms))
            return self.alarm.state()
        if path == "/alarm/cancel":
            allow("POST")
            self.alarm.cancel()
            return self.alarm.state()
        raise HttpError(404, "no such endpoint: %s" % path)

    async def _read_request(self, reader):
        line = await asyncio.wait_for(reader.readline(), TIMEOUT_S)
        try:
            method, target, _ = line.decode().split(" ", 2)
        except ValueError:
            raise HttpError(400, "malformed request line")
        length = 0
        while True:
            h = await asyncio.wait_for(reader.readline(), TIMEOUT_S)
            if h in (b"\r\n", b"\n", b""):
                break
            k, _, v = h.decode().partition(":")
            k = k.strip().lower()
            if k == "content-length":
                length = int(v)
        body = ""
        if length:
            body = (await asyncio.wait_for(reader.readexactly(length), TIMEOUT_S)).decode().strip()

        path, _, query = target.partition("?")
        params = _parse_form(query)
        if body:
            # JSON first, whatever the Content-Type says (curl -d calls JSON a form)
            try:
                data = json.loads(body)
            except ValueError:
                data = _parse_form(body) if "=" in body else body  # form, or a bare value like: true
            if isinstance(data, dict):
                params.update(data)
            elif path.rstrip("/") == "/toggle":
                params["on"] = data
            elif path.rstrip("/") == "/alarm":
                params["time"] = data
        return method.upper(), _unquote(path), params

    async def _serve(self, reader, writer):
        method, path = "?", "?"
        try:
            method, path, params = await self._read_request(reader)
            status, data = 200, self._route(method, path, params)
        except HttpError as e:
            status, data = e.status, {"error": str(e)}
        except asyncio.TimeoutError:
            status, data = 400, {"error": "request timed out"}
        except Exception as e:
            sys.print_exception(e)
            status, data = 500, {"error": repr(e)}
        log("api: %s %s -> %d" % (method, path, status))
        body = json.dumps(data) + "\n"
        head = ("HTTP/1.1 %d %s\r\nContent-Type: application/json\r\n"
                "Content-Length: %d\r\nConnection: close\r\n\r\n") % (status, REASONS.get(status, ""), len(body))
        try:
            writer.write((head + body).encode())
            await writer.drain()
            writer.close()
            await writer.wait_closed()
        except OSError:
            pass  # the client went away
