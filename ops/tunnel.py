"""Loopback-only SSH tunnel with pinned host key and bounded reconnects.

Network changes re-resolve the SSH hostname. No private API/SSH credentials
are printed or included on process command lines.
"""
from pathlib import Path
import logging
import re
import select
import socket
import socketserver
import threading
import time
import paramiko

ROOT = Path(__file__).resolve().parents[1]
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logging.getLogger('paramiko').setLevel(logging.CRITICAL)
LOG = logging.getLogger('qwen-tunnel')
stop = threading.Event()

class Link:
    def __init__(self):
        self.transport = None
        self.lock = threading.Lock()

    def get(self):
        with self.lock:
            return self.transport

    def set(self, transport):
        with self.lock:
            self.transport = transport

    def connect_forever(self):
        while not stop.is_set():
            cli = paramiko.SSHClient()
            cli.load_host_keys(str(ROOT / 'ops/private/known_hosts'))
            cli.set_missing_host_key_policy(paramiko.RejectPolicy())
            sock = None
            try:
                snapshot = (ROOT / 'ssh.txt').read_text(encoding='utf-8-sig')
                lines = [s.strip() for s in snapshot.splitlines() if s.strip()]
                match = re.search(r'ssh\s+-p\s+(\d+)\s+([^\s@]+)@([^\s]+)', lines[0])
                if not match or len(lines) < 2:
                    raise ValueError('Invalid SSH settings file')
                port, user, host = match.groups()
                sock = socket.create_connection((host, int(port)), timeout=10)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                if hasattr(socket, 'SIO_KEEPALIVE_VALS'):
                    sock.ioctl(socket.SIO_KEEPALIVE_VALS, (1, 30000, 10000))
                cli.connect(host, port=int(port), username=user, password=lines[1], sock=sock,
                            look_for_keys=False, allow_agent=False, timeout=10,
                            auth_timeout=10, banner_timeout=10)
                transport = cli.get_transport()
                transport.set_keepalive(20)
                self.set(transport)
                LOG.info('SSH connected; 127.0.0.1:6007 -> remote 127.0.0.1:6006')
                while not stop.wait(20):
                    if (ROOT / 'ssh.txt').read_text(encoding='utf-8-sig') != snapshot:
                        LOG.info('SSH settings changed; reconnecting to updated instance')
                        break
                    if not transport.is_active():
                        raise ConnectionError('SSH transport inactive')
                    # Require a round-trip response; unlike fire-and-forget
                    # keepalives, this detects a silently broken TUN/Wi-Fi path.
                    probe = transport.open_session(timeout=8)
                    probe.close()
            except paramiko.BadHostKeyException:
                LOG.critical('SSH HOST KEY CHANGED; stopping connection attempts')
                stop.set()
            except Exception as exc:
                LOG.warning('SSH unavailable (%s); retrying in 5 seconds', type(exc).__name__)
            finally:
                self.set(None)
                cli.close()
                if sock:
                    sock.close()
            stop.wait(5)

link = Link()
connections = threading.BoundedSemaphore(16)

class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        if not connections.acquire(blocking=False):
            return
        channel = None
        try:
            transport = link.get()
            if not transport or not transport.is_active():
                return
            channel = transport.open_channel('direct-tcpip', ('127.0.0.1', 6006),
                                             self.client_address, timeout=10)
            while not stop.is_set():
                ready, _, _ = select.select([self.request, channel], [], [], 5)
                if self.request in ready:
                    data = self.request.recv(65536)
                    if not data:
                        break
                    channel.sendall(data)
                if channel in ready:
                    data = channel.recv(65536)
                    if not data:
                        break
                    self.request.sendall(data)
        except Exception as exc:
            LOG.info('Forwarded connection closed (%s)', type(exc).__name__)
        finally:
            if channel:
                channel.close()
            connections.release()

class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = False

if __name__ == '__main__':
    with Server(('127.0.0.1', 6007), Handler) as server:
        threading.Thread(target=link.connect_forever, daemon=True).start()
        LOG.info('Loopback tunnel listener started')
        server.timeout = 1
        try:
            while not stop.is_set():
                server.handle_request()
        except KeyboardInterrupt:
            stop.set()
        finally:
            transport = link.get()
            if transport:
                transport.close()
