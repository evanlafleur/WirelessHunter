# --- capture.py ---
# Lightweight monitor-mode capture. A busy channel carries thousands of
# frames a second, far more than a Pi 3 can dissect in Python, so frames
# pile up and readings arrive seconds late (or are dropped). Instead:
#   - a small kernel filter (classic BPF) passes only beacons and probe
#     responses to us; everything else is discarded before Python sees it;
#   - the radiotap header is read by hand for signal strength and frequency.
# Linux only (raw AF_PACKET socket), needs root.

import ctypes
import socket
import struct
import threading

ETH_P_ALL = 0x0003
SO_ATTACH_FILTER = 26
BEACON, PROBE_RESPONSE = 0x80, 0x50     # first frame-control byte

# classic BPF as (opcode, jump-if-true, jump-if-false, constant)
FILTER = (
    (0x30, 0, 0, 3),            # A = radiotap length, high byte (it's little-endian)
    (0x64, 0, 0, 8),            # A <<= 8
    (0x07, 0, 0, 0),            # X = A
    (0x30, 0, 0, 2),            # A = radiotap length, low byte
    (0x4C, 0, 0, 0),            # A |= X
    (0x07, 0, 0, 0),            # X = radiotap length
    (0x50, 0, 0, 0),            # A = first byte of the 802.11 frame
    (0x15, 1, 0, BEACON),       # beacon -> accept
    (0x15, 0, 1, PROBE_RESPONSE),
    (0x06, 0, 0, 0x40000),      # accept
    (0x06, 0, 0, 0),            # drop
)

# radiotap fields up to the signal strength: bit -> (size, alignment)
_FIELDS = ((8, 8), (1, 1), (1, 1), (4, 2), (2, 2), (1, 1))

def parse_radiotap(data):
    """-> (offset of the 802.11 frame, signal dBm or None, frequency MHz or
    None, flags), or None if this isn't a sane radiotap frame."""
    if len(data) < 8 or data[0] != 0:
        return None
    length = data[2] | data[3] << 8
    if length < 8 or length > len(data):
        return None
    present = first = struct.unpack_from("<I", data, 4)[0]
    pos = 8
    while present & 0x80000000:                 # more presence words follow
        if pos + 4 > length:
            return None
        present = struct.unpack_from("<I", data, pos)[0]
        pos += 4
    signal = freq = None
    flags = 0
    for bit, (size, align) in enumerate(_FIELDS):
        if not first & (1 << bit):
            continue
        pos = (pos + align - 1) // align * align
        if pos + size > length:
            break
        if bit == 1:
            flags = data[pos]
        elif bit == 3:
            freq = data[pos] | data[pos + 1] << 8
        elif bit == 5:
            signal = data[pos] - 256 if data[pos] > 127 else data[pos]
        pos += size
    return length, signal, freq, flags

def attach_filter(sock):
    code = b"".join(struct.pack("HBBI", *ins) for ins in FILTER)
    buf = ctypes.create_string_buffer(code, len(code))
    sock.setsockopt(socket.SOL_SOCKET, SO_ATTACH_FILTER, struct.pack("HP", len(FILTER), ctypes.addressof(buf)))


class Capture:
    """Calls on_frame(bytes) for each beacon / probe response heard on iface.
    start() and stop() are quick; .exception says why it isn't running."""
    def __init__(self, iface, on_frame):
        self.iface = iface
        self.on_frame = on_frame
        self.running = False
        self.exception = None
        self.filtered = False        # whether the kernel filter took
        self._stop = threading.Event()
        self._thread = None
        self._sock = None

    def _open(self):
        sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETH_P_ALL))
        try:
            sock.bind((self.iface, 0))
            try:
                attach_filter(sock)
                self.filtered = True
            except OSError:
                self.filtered = False    # still works: other frames are skipped cheaply below
            sock.settimeout(0.5)
        except OSError:
            sock.close()
            raise
        return sock

    def start(self):
        try:
            self._sock = self._open()
        except (OSError, AttributeError) as e:
            self.exception = e
            return
        self.running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        try:
            while not self._stop.is_set():
                try:
                    data = self._sock.recv(4096)
                except socket.timeout:
                    continue
                try:
                    self.on_frame(data)
                except Exception:
                    pass    # one malformed frame mustn't end the capture
        except OSError as e:
            if not self._stop.is_set():
                self.exception = e
        finally:
            self.running = False

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        if self._sock is not None:
            self._sock.close()
            self._sock = None
        self.running = False
