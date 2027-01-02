"""原厂 X3 telnet + su 提权工具（公开版：不内置任何设备口令，用环境变量提供）。
环境变量（优先级从高到低）：
  原厂 telnet admin 口令：X3_STOCK_ADMIN_PW → X3_ADMIN_PW
  原厂 su/root 口令：     X3_STOCK_ROOT_PW  → X3_ROOT_PW
  管理 IP：               X3_HOST（空则自动探测 192.168.1.13/192.168.1.14 的 23 端口）
未设置必填口令时 RootShell 抛 RuntimeError（不会用占位值尝试登录）。
"""
import socket, time, uuid, os

def _find_host():
    env = os.environ.get('X3_HOST')
    if env:
        return env
    for h in ('192.168.1.13', '192.168.1.14'):
        try:
            s = socket.create_connection((h, 23), timeout=1.5); s.close(); return h
        except Exception:
            pass
    return '192.168.1.13'

HOST = os.environ.get('X3_HOST', '')
ADMIN = os.environ.get('X3_STOCK_ADMIN_PW') or os.environ.get('X3_ADMIN_PW') or ''
ROOT = os.environ.get('X3_STOCK_ROOT_PW') or os.environ.get('X3_ROOT_PW') or ''

class RootShell:
    def __init__(self, host=None, admin=None, root=None, timeout=5):
        host = host or HOST or _find_host()
        admin = admin if admin is not None else (os.environ.get('X3_STOCK_ADMIN_PW') or os.environ.get('X3_ADMIN_PW') or '')
        root = root if root is not None else (os.environ.get('X3_STOCK_ROOT_PW') or os.environ.get('X3_ROOT_PW') or '')
        if not admin or not root:
            raise RuntimeError('请通过环境变量 X3_STOCK_ADMIN_PW/X3_STOCK_ROOT_PW（或 X3_ADMIN_PW/X3_ROOT_PW）提供原厂 telnet 与 su 口令（公开版不内置）')
        self.s = socket.create_connection((host, 23), timeout=timeout); self.s.settimeout(0.5)
        self.read_until(b'login:', 5)
        self.s.sendall(b'admin\r\n'); time.sleep(.2)
        self.read_until(b'Password:', 5)
        self.s.sendall(admin.encode() + b'\r\n'); time.sleep(.3)
        self.read_until(b'$', 5)
        self.s.sendall(b'su\r\n'); time.sleep(.2)
        self.read_until(b'Password:', 5)
        self.s.sendall(root.encode() + b'\r\n'); time.sleep(.3)
        out = self.read_until(b'#', 5)
        if b'#' not in out:
            raise RuntimeError('no root prompt: ' + repr(out[-200:]))
    def read_until(self, marker, timeout=5):
        end = time.time() + timeout; b = b''
        while time.time() < end:
            try:
                d = self.s.recv(4096)
                if not d: break
                b += d
                if marker in b: break
            except socket.timeout:
                pass
        return b
    def run(self, cmd, timeout=20):
        marker = ('__DONE_' + uuid.uuid4().hex[:10] + '__').encode()
        self.s.sendall(cmd.encode() + b'\r\n'); time.sleep(.1)
        self.s.sendall(b'echo ' + marker + b'\r\n')
        end = time.time() + timeout; b = b''
        pat1 = b'\r\n' + marker + b'\r\n'; pat2 = b'\n' + marker + b'\n'
        while time.time() < end:
            try:
                d = self.s.recv(4096)
                if not d: break
                b += d
                if pat1 in b or pat2 in b: break
            except socket.timeout:
                pass
        try: self.s.settimeout(0.3); self.s.recv(4096)
        except Exception: pass
        self.s.settimeout(0.5)
        return b.decode('utf-8', 'replace')
    def close(self):
        try: self.s.close()
        except Exception: pass
