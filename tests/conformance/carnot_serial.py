"""A stand-in for pyserial, for mmct.py (the MMBasic conformance runner) on the carnot lab.

mmct.py drives a board through `serial.Serial`. On the lab the console belongs to carnot's serial service (HTTP on
the target manager, port 8900), so this module answers to `import serial` and passes the bytes through it: a write is
a send_raw, a read is an expect of "any bytes" with the read's timeout as the wait. The service carries bytes as
latin-1 text both ways, so XMODEM's binary blocks go through unchanged.

A port is named "carnot:<alloc_id>" (or "carnot:<host>" for a target manager given directly).
"""
import json
import os
import subprocess
import sys
import time
import types
import urllib.error
import urllib.request
from pathlib import Path

CARNOT = Path(os.environ.get("CARNOT_HOME", Path.home() / "work" / "carnot"))
VERSION = "carnot-shim"


class SerialException(IOError):
    pass


class SerialTimeoutException(SerialException):
    pass


_HOSTS = {}


def _tm_host(name):
    """The target manager's address: an allocation's grant, or the name itself."""
    if name in _HOSTS:
        return _HOSTS[name]
    host = name
    if not any(c == "." for c in name):          # an allocation id, not an address
        out = subprocess.run([sys.executable, str(CARNOT / "lab_manager/src/lab_client.py"), "grant", name],
                             capture_output=True, text=True, check=True).stdout
        host = json.loads(out)["tm_addr"]
    _HOSTS[name] = host
    return host


class Serial:
    def __init__(self, port, baudrate=115200, timeout=None, write_timeout=None, **_):
        if not str(port).startswith("carnot:"):
            raise SerialException("%s: only carnot:<alloc_id> ports are known here" % port)
        self.port, self.baudrate, self.timeout = port, baudrate, timeout
        self.base = "http://%s:8900" % _tm_host(port.split(":", 1)[1])
        self.sid = self._call("POST", "/attach")["session"]     # reads start from now
        self.buf = b""
        self.is_open = True

    def _call(self, method, path, body=None, http_timeout=30):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=http_timeout) as r:
                    return json.loads(r.read() or b"{}")
            except (urllib.error.URLError, OSError) as ex:
                if attempt == 2:
                    raise SerialException("carnot serial service %s: %s" % (path, ex))
                time.sleep(0.5)

    def _fill(self, wait):
        r = self._call("POST", "/expect", {"session": self.sid, "patterns": [r"[\s\S]+"], "timeout": max(wait, 0.0),
                                           "send": None}, http_timeout=wait + 30)
        if r.get("outcome") == "match":
            self.buf += r["match"].encode("latin-1")

    def read(self, size=1):
        if not self.buf:
            self._fill(self.timeout if self.timeout is not None else 3600)
        out, self.buf = self.buf[:size], self.buf[size:]
        return out

    @property
    def in_waiting(self):
        if not self.buf:
            self._fill(0)
        return len(self.buf)

    def write(self, data):
        if isinstance(data, str):
            data = data.encode("latin-1")
        self._call("POST", "/send_raw", {"text": bytes(data).decode("latin-1")})
        return len(data)

    def flush(self):
        pass

    def reset_input_buffer(self):
        self.buf = b""
        while True:
            n = len(self.buf)
            self._fill(0)
            if len(self.buf) == n:
                break
        self.buf = b""

    def close(self):
        self.is_open = False


# serial.tools.list_ports, which mmct.py's find_port imports only when no --port is given
tools = types.ModuleType("serial.tools")
list_ports = types.ModuleType("serial.tools.list_ports")
list_ports.comports = lambda: []
tools.list_ports = list_ports


def install():
    """Make `import serial` give this module."""
    me = sys.modules[__name__]
    sys.modules["serial"] = me
    sys.modules["serial.tools"] = tools
    sys.modules["serial.tools.list_ports"] = list_ports
