# HTTP API on port config.HTTP_PORT (http://daylight-alarm.local/). JSON replies.
# Served by Microdot (microdot.py, v2.8.0, https://github.com/miguelgrinberg/microdot).
#
#   GET    /              state: {"on", "brightness", "alarm"}
#   GET    /brightness    current brightness in percent, an int (0 while off)
#   POST   /brightness    ?percent=40 (or body {"percent": 40}, or -d 40): fade there
#                         at the toggle button's speed; 0 fades off
#   POST   /toggle        on/off; ?on=true / ?on=false (or body {"on": true}) sets it
#   POST   /up            one step brighter, like a short press of the right button
#   POST   /down          one step darker, like a short press of the left button
#   GET    /alarm         the alarm, if one is set
#   GET    /alarm/time    just its local time, "07:30" ("07:30:15" with seconds), or null
#   POST   /alarm         ?time=07:30 (or body {"time": "07:30"}): sunrise ending then
#   DELETE /alarm         cancel the alarm (POST /alarm/cancel does the same)
#
# Parameters can come in the query string, a JSON body, a form body or a bare
# body value (curl -d true).

import json
import time

import asyncio
from microdot import Microdot, urldecode

import clock
import config
from log import log

TIMEOUT_S = 5  # a client gets this long to send its request and read the reply


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class _App(Microdot):
    async def handle_request(self, reader, writer):
        # Microdot has no timeout of its own: a stalled client would hold its task forever
        try:
            await asyncio.wait_for(Microdot.handle_request(self, reader, writer), TIMEOUT_S)
        except asyncio.TimeoutError:
            log("api: request timed out")
            try:
                writer.close()
                await writer.wait_closed()
            except OSError:
                pass


def _endpoint(f):
    """Turns an HttpError raised by the handler into a JSON error reply."""
    def handler(request):
        try:
            return f(request)
        except HttpError as e:
            return {"error": str(e)}, e.status
    return handler


def _params(request, bare_key):
    """Query string plus body. The body is tried as JSON whatever its
    Content-Type (curl -d calls JSON a form), then as a form, then as a bare
    value for bare_key."""
    params = {k: request.args[k] for k in request.args}  # a MultiDict: first values
    body = request.body.decode().strip()
    if body:
        try:
            data = json.loads(body)
        except ValueError:
            if "=" in body:
                data = {}
                for pair in body.split("&"):
                    k, _, v = pair.partition("=")
                    try:
                        data[urldecode(k)] = urldecode(v)
                    except ValueError:
                        raise HttpError(400, "bad %-escape in the form body")
            else:
                data = body
        if isinstance(data, dict):
            params.update(data)
        else:
            params[bare_key] = data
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


def _parse_percent(value):
    try:
        p = float(value)
    except (TypeError, ValueError):
        p = -1
    if not 0 <= p <= 100:
        raise HttpError(400, "percent must be a number from 0 to 100, got %r" % value)
    return p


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
        self.app = app = _App()

        @app.get("/")
        def state(request):
            return self._state()

        @app.get("/brightness")
        def brightness(request):
            return str(self._brightness()), {"Content-Type": "application/json"}

        @app.post("/brightness")
        @_endpoint
        def set_brightness(request):
            params = _params(request, "percent")
            if "percent" not in params:
                raise HttpError(400, "give the brightness, e.g. ?percent=40")
            percent = _parse_percent(params["percent"])
            self.alarm.interrupt()
            if percent > 0:
                self.light.set_level(percent)
                self.light.report("set to %g %%" % percent)
            else:
                self.light.switch(False)
            return self._state()

        @app.post("/toggle")
        @_endpoint
        def toggle(request):
            on = _params(request, "on").get("on")
            self.alarm.interrupt()
            if on is None:
                self.light.toggle()
            else:
                self.light.switch(_parse_bool(on))
            return self._state()

        @app.post("/up")
        def up(request):
            return self._step(config.STEP_PERCENT)

        @app.post("/down")
        def down(request):
            return self._step(-config.STEP_PERCENT)

        @app.get("/alarm")
        def get_alarm(request):
            return self.alarm.state()

        @app.get("/alarm/time")
        def alarm_time(request):
            return json.dumps(self._alarm_time()), {"Content-Type": "application/json"}

        @app.route("/alarm", methods=["POST", "PUT"])
        @_endpoint
        def set_alarm(request):
            params = _params(request, "time")
            if "time" not in params:
                raise HttpError(400, "give the alarm time, e.g. ?time=07:30")
            hms = _parse_time(params["time"])
            if not clock.synced():
                raise HttpError(503, "the clock isn't set yet (no NTP), try again shortly")
            self.alarm.set(clock.next_time_of_day(*hms))
            return self.alarm.state()

        @app.delete("/alarm")
        @app.post("/alarm/cancel")
        def cancel_alarm(request):
            self.alarm.cancel()
            return self.alarm.state()

        @app.errorhandler(400)
        def bad_request(request):
            return {"error": "malformed request"}, 400

        @app.errorhandler(404)
        def not_found(request):
            return {"error": "no such endpoint: %s" % request.path}, 404

        @app.errorhandler(405)
        def wrong_method(request):
            return {"error": "%s doesn't take %s" % (request.path, request.method)}, 405

        @app.errorhandler(413)
        def too_large(request):
            return {"error": "request body too large"}, 413

        @app.errorhandler(Exception)
        def crashed(request, e):  # Microdot has already printed the traceback
            return {"error": repr(e)}, 500

        @app.after_request
        @app.after_error_request
        def finish(request, response):
            if isinstance(response.body, bytes):
                response.body += b"\n"  # so curl output ends with a newline
            if request:
                log("api: %s %s -> %d" % (request.method, request.path, response.status_code))

    def start(self):
        asyncio.create_task(self._serve())

    async def _serve(self):
        log("api: listening on port %d" % config.HTTP_PORT)
        try:
            await self.app.start_server(port=config.HTTP_PORT)
        except Exception as e:
            log("api: server stopped: %r" % e)

    def _state(self):
        return {"on": self.light.on, "brightness": self._brightness(), "alarm": self.alarm.state()}

    def _alarm_time(self):
        if self.alarm.at is None:
            return None
        h, m, s = time.gmtime(clock.local(self.alarm.at))[3:6]
        return "%02d:%02d:%02d" % (h, m, s) if s else "%02d:%02d" % (h, m)

    def _brightness(self):
        b = self.light.brightness()
        return max(1, round(b)) if b > 0 else 0  # a faint glow still reads as on

    def _step(self, percent):
        self.alarm.interrupt()
        self.light.change(percent)
        return self._state()
