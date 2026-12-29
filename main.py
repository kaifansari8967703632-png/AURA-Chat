from kivy.config import Config
Config.set("kivy", "keyboard_mode", "system")

import hashlib
import math
import random
import socket
import threading
import time

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.effects.scroll import ScrollEffect
from kivy.graphics import Color, Ellipse, Line, Rectangle, RoundedRectangle
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.screenmanager import NoTransition, Screen, ScreenManager
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget

DEFAULT_PORT = 5555


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


class EmbeddedServer:
    def __init__(self, password_hash: str, port: int = DEFAULT_PORT):
        self.port = port
        self.password_hash = password_hash
        self.clients = set()
        self.lock = threading.Lock()
        self.running = False
        self.sock = None

    def start(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("0.0.0.0", self.port))
        self.sock.listen()
        self.running = True
        threading.Thread(target=self._accept_loop, daemon=True).start()

    def _accept_loop(self):
        while self.running:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                break
            threading.Thread(target=self._client_loop, args=(conn,), daemon=True).start()

    def _client_loop(self, conn):
        authenticated = False
        buffer = ""
        try:
            conn.settimeout(10)
            while self.running:
                data = conn.recv(4096)
                if not data:
                    break
                buffer += data.decode("utf-8", errors="ignore")
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    line = line.strip()
                    if not line:
                        continue
                    if not authenticated:
                        if line.startswith("AUTH|") and line.split("|", 1)[1] == self.password_hash:
                            authenticated = True
                            conn.settimeout(None)
                            with self.lock:
                                self.clients.add(conn)
                            conn.sendall(b"AUTH_OK\n")
                        else:
                            conn.sendall(b"AUTH_FAIL\n")
                            return
                    else:
                        self._broadcast(line)
        except OSError:
            pass
        finally:
            with self.lock:
                self.clients.discard(conn)
            try:
                conn.close()
            except OSError:
                pass

    def _broadcast(self, message: str):
        payload = (message + "\n").encode("utf-8")
        with self.lock:
            dead = []
            for conn in self.clients:
                try:
                    conn.sendall(payload)
                except OSError:
                    dead.append(conn)
            for conn in dead:
                self.clients.discard(conn)

    def stop(self):
        self.running = False
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        with self.lock:
            for conn in list(self.clients):
                try:
                    conn.close()
                except OSError:
                    pass
            self.clients.clear()


class RoundedInput(TextInput):
    def __init__(self, **kwargs):
        kwargs.setdefault("multiline", False)
        kwargs.setdefault("write_tab", False)
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_active", "")
        kwargs.setdefault("background_color", (0.10, 0.10, 0.10, 1))
        kwargs.setdefault("foreground_color", (1, 1, 1, 1))
        kwargs.setdefault("hint_text_color", (0.60, 0.60, 0.60, 1))
        kwargs.setdefault("cursor_color", (1, 1, 1, 1))
        kwargs.setdefault("padding", [14, 12, 14, 12])
        super().__init__(**kwargs)


class PillButton(Button):
    def __init__(self, **kwargs):
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_color", (0, 0, 0, 0))
        kwargs.setdefault("color", (0, 0, 0, 1))
        kwargs.setdefault("bold", True)
        super().__init__(**kwargs)
        with self.canvas.before:
            self._col = Color(1, 1, 1, 1)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[18])
        self.bind(pos=self._update_shape, size=self._update_shape, state=self._on_state)

    def _update_shape(self, *_args):
        self._rect.pos = self.pos
        self._rect.size = self.size

    def _on_state(self, _instance, value):
        self._col.rgba = (0.85, 0.85, 0.85, 1) if value == "down" else (1, 1, 1, 1)


class _FxCanvas(Widget):
    pass


class IntroScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.start_time = 0.0
        self.last_time = 0.0
        self.fading_out = False
        self.fade_out_start = 0.0
        self.burst_done = False
        self.ripple_r = 34.0
        self.ripple_a = 0.0
        self.particles = []
        self._ev = None

        with self.canvas:
            Color(0, 0, 0, 1)
            self._bg = Rectangle(pos=self.pos, size=self.size)

        self.bind(pos=self._sync_bg, size=self._sync_bg)

        self.fx = _FxCanvas()
        self.add_widget(self.fx)

        self.title_lbl = Label(
            text="AURA",
            font_size="44sp",
            bold=True,
            color=(1, 1, 1, 0),
            pos_hint={"center_x": 0.5, "center_y": 0.54},
        )
        self.sub_lbl = Label(
            text="P O W E R E D   B Y   A U R A",
            font_size="12sp",
            bold=True,
            color=(0.8, 0.8, 0.8, 0),
            pos_hint={"center_x": 0.5, "center_y": 0.10},
        )
        self.add_widget(self.title_lbl)
        self.add_widget(self.sub_lbl)

    def _sync_bg(self, *_args):
        self._bg.pos = self.pos
        self._bg.size = self.size
        self.fx.pos = self.pos
        self.fx.size = self.size

    def on_enter(self):
        now = time.perf_counter()
        self.start_time = now
        self.last_time = now
        self.fading_out = False
        self.burst_done = False
        self.particles.clear()
        self._ev = Clock.schedule_interval(self._tick, 1 / 45)

    def on_leave(self):
        if self._ev:
            self._ev.cancel()
            self._ev = None
        self.fx.canvas.clear()

    def on_touch_down(self, touch):
        if not self.fading_out:
            self.fading_out = True
            self.fade_out_start = time.perf_counter()
        return super().on_touch_down(touch)

    @staticmethod
    def _clamp01(x):
        return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)

    def _tick(self, _dt):
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self.last_time))
        self.last_time = now
        elapsed = now - self.start_time

        fade_in = self._clamp01(elapsed / 0.55)
        duration = 1.8
        fade_out_dur = 0.45
        if not self.fading_out and elapsed >= duration - fade_out_dur:
            self.fading_out = True
            self.fade_out_start = now

        if self.fading_out:
            fp = self._clamp01((now - self.fade_out_start) / fade_out_dur)
            alpha = (1.0 - fp) * fade_in
            if fp >= 1.0:
                self.on_leave()
                self.manager.current = "connect"
                return
        else:
            alpha = fade_in

        cx, cy = self.center_x, self.center_y
        if elapsed >= 0.30 and not self.burst_done:
            self.burst_done = True
            self.ripple_r = 34.0
            self.ripple_a = 0.72
            for _ in range(16):
                ang = random.uniform(0, 2 * math.pi)
                spd = random.uniform(100, 220)
                self.particles.append([cx, cy, math.cos(ang) * spd, math.sin(ang) * spd, 1.0, random.uniform(1.2, 1.8)])

        self.fx.canvas.clear()
        pulse = 0.65 + 0.35 * math.sin(elapsed * 3.4)
        with self.fx.canvas:
            Color(1, 1, 1, 0.22 * pulse * alpha)
            Line(circle=(cx, cy, 110), width=1.6)
            Color(1, 1, 1, 0.42 * pulse * alpha)
            Line(circle=(cx, cy, 74), width=2.2)

            if self.ripple_a > 0.03:
                self.ripple_r += 240 * dt
                self.ripple_a -= 1.3 * dt
                Color(1, 1, 1, max(0.0, self.ripple_a * alpha))
                Line(circle=(cx, cy, self.ripple_r), width=1.8)

            next_p = []
            for p in self.particles:
                p[2] *= max(0.0, 1.0 - 2.2 * dt)
                p[3] *= max(0.0, 1.0 - 2.2 * dt)
                p[0] += p[2] * dt
                p[1] += p[3] * dt
                p[4] -= p[5] * dt
                if p[4] > 0.05:
                    Color(1, 1, 1, p[4] * 0.9 * alpha)
                    Ellipse(pos=(p[0] - 3, p[1] - 3), size=(6, 6))
                    next_p.append(p)
            self.particles = next_p

            bar_p = self._clamp01((elapsed - 0.35) / 0.4)
            hw = 18 + 52 * bar_p
            Color(1, 1, 1, 0.9 * alpha)
            Line(points=[cx - hw, cy - 38, cx + hw, cy - 38], width=3.0, cap="round")

        t_alpha = self._clamp01((elapsed - 0.12) / 0.45) * alpha
        self.title_lbl.color = (1, 1, 1, t_alpha)
        self.sub_lbl.color = (0.8, 0.8, 0.8, self._clamp01((elapsed - 0.45) / 0.5) * 0.85 * alpha)


class ConnectScreen(Screen):
    def __init__(self, app_ref, **kwargs):
        super().__init__(**kwargs)
        self.app_ref = app_ref
        with self.canvas.before:
            Color(0, 0, 0, 1)
            self._bg = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._sync_bg, size=self._sync_bg)

        root = BoxLayout(orientation="vertical", padding=24, spacing=14)
        root.add_widget(Label(text="AURA", font_size="28sp", bold=True, size_hint_y=None, height=52))
        root.add_widget(Label(text="ROOM ACCESS", font_size="12sp", bold=True, color=(0.55, 0.55, 0.55, 1), size_hint_y=None, height=24))

        self.name_input = RoundedInput(hint_text="Enter your name", size_hint_y=None, height=50)
        self.addr_input = RoundedInput(text=f"127.0.0.1:{DEFAULT_PORT}", hint_text="Host IP:Port", size_hint_y=None, height=50)
        self.pass_input = RoundedInput(hint_text="Room password", password=True, size_hint_y=None, height=50)

        root.add_widget(Label(text="Name", color=(0.8, 0.8, 0.8, 1), halign="left", size_hint_y=None, height=20))
        root.add_widget(self.name_input)
        root.add_widget(Label(text="Host IP / Port", color=(0.8, 0.8, 0.8, 1), halign="left", size_hint_y=None, height=20))
        root.add_widget(self.addr_input)
        root.add_widget(Label(text="Password", color=(0.8, 0.8, 0.8, 1), halign="left", size_hint_y=None, height=20))
        root.add_widget(self.pass_input)

        btns = BoxLayout(spacing=12, size_hint_y=None, height=50)
        host_btn = PillButton(text="Host Room")
        join_btn = PillButton(text="Join Room")
        host_btn.bind(on_release=lambda _b: self.app_ref.host_room())
        join_btn.bind(on_release=lambda _b: self.app_ref.join_room())
        btns.add_widget(host_btn)
        btns.add_widget(join_btn)
        root.add_widget(btns)

        self.status_lbl = Label(text="Share IP/tunnel + password with friends.", color=(0.6, 0.6, 0.6, 1), font_size="13sp")
        root.add_widget(self.status_lbl)
        self.add_widget(root)

    def _sync_bg(self, *_args):
        self._bg.pos = self.pos
        self._bg.size = self.size

    def set_status(self, msg: str):
        self.status_lbl.text = msg


class ChatScreen(Screen):
    def __init__(self, app_ref, **kwargs):
        super().__init__(**kwargs)
        self.app_ref = app_ref
        self._scroll_ev = None
        with self.canvas.before:
            Color(0, 0, 0, 1)
            self._bg = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._sync_bg, size=self._sync_bg)

        root = BoxLayout(orientation="vertical", padding=12, spacing=10)

        top = BoxLayout(size_hint_y=None, height=44)
        self.room_lbl = Label(text="AURA", bold=True, halign="left")
        leave_btn = PillButton(text="Leave", size_hint_x=None, width=92)
        leave_btn.bind(on_release=lambda _b: self.app_ref.leave_to_lobby())
        top.add_widget(self.room_lbl)
        top.add_widget(leave_btn)
        root.add_widget(top)

        self.scroll = ScrollView(do_scroll_x=False, effect_cls=ScrollEffect)
        self.msg_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=6, padding=[8, 8])
        self.msg_box.bind(minimum_height=self.msg_box.setter("height"))
        self.scroll.add_widget(self.msg_box)
        root.add_widget(self.scroll)

        bottom = BoxLayout(size_hint_y=None, height=50, spacing=8)
        self.msg_input = RoundedInput(hint_text="Type a message...")
        self.msg_input.bind(on_text_validate=lambda _i: self.app_ref.send_message())
        send_btn = PillButton(text="Send", size_hint_x=None, width=96)
        send_btn.bind(on_release=lambda _b: self.app_ref.send_message())
        bottom.add_widget(self.msg_input)
        bottom.add_widget(send_btn)
        root.add_widget(bottom)

        self.add_widget(root)

    def _sync_bg(self, *_args):
        self._bg.pos = self.pos
        self._bg.size = self.size

    def set_room_title(self, title: str):
        self.room_lbl.text = f"AURA  •  {title}"

    def clear_messages(self):
        self.msg_box.clear_widgets()

    def _snap_to_bottom(self, _dt):
        self.scroll.scroll_y = 0.0
        self._scroll_ev = None

    def add_message(self, sender: str, text: str):
        color = (0.6, 0.6, 0.6, 1) if sender == "System" else (1, 1, 1, 1)
        lbl = Label(
            text=f"{sender} ; {text}",
            color=color,
            font_size="15sp",
            size_hint_y=None,
            halign="left",
            valign="top",
        )
        lbl.bind(width=lambda inst, w: setattr(inst, "text_size", (w, None)))
        lbl.bind(texture_size=lambda inst, ts: setattr(inst, "height", max(28, ts[1] + 8)))
        self.msg_box.add_widget(lbl)

        if self._scroll_ev:
            self._scroll_ev.cancel()
        self._scroll_ev = Clock.schedule_once(self._snap_to_bottom, 0)


class AuraMobileApp(App):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.server = None
        self.sock = None
        self.connected = False
        self.current_user = ""
        self.sm = None
        self.connect_screen = None
        self.chat_screen = None

    def build(self):
        Window.clearcolor = (0, 0, 0, 1)
        self.sm = ScreenManager(transition=NoTransition())
        self.connect_screen = ConnectScreen(self, name="connect")
        self.chat_screen = ChatScreen(self, name="chat")
        self.sm.add_widget(IntroScreen(name="intro"))
        self.sm.add_widget(self.connect_screen)
        self.sm.add_widget(self.chat_screen)
        return self.sm

    def _parse_addr(self, raw: str):
        raw = (raw or f"127.0.0.1:{DEFAULT_PORT}").strip()
        if ":" in raw:
            host, port_s = raw.rsplit(":", 1)
            return host.strip() or "127.0.0.1", int(port_s.strip())
        return raw, DEFAULT_PORT

    def host_room(self):
        name = self.connect_screen.name_input.text.strip()
        pwd = self.connect_screen.pass_input.text
        if not name:
            self.connect_screen.set_status("Enter your name first.")
            return
        if not pwd:
            self.connect_screen.set_status("Set a room password first.")
            return
        if not (self.server and self.server.running):
            try:
                srv = EmbeddedServer(hash_password(pwd), DEFAULT_PORT)
                srv.start()
                self.server = srv
            except OSError as exc:
                self.connect_screen.set_status(f"Host failed: {exc}")
                return
        self.current_user = name
        self._connect_socket("127.0.0.1", DEFAULT_PORT, pwd)

    def join_room(self):
        name = self.connect_screen.name_input.text.strip()
        pwd = self.connect_screen.pass_input.text
        if not name:
            self.connect_screen.set_status("Enter your name first.")
            return
        if not pwd:
            self.connect_screen.set_status("Enter the room password.")
            return
        try:
            host, port = self._parse_addr(self.connect_screen.addr_input.text)
        except ValueError:
            self.connect_screen.set_status("Invalid IP:Port format.")
            return
        self.current_user = name
        self._connect_socket(host, port, pwd)

    def _connect_socket(self, host: str, port: int, password: str):
        def worker():
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(5)
                sock.connect((host, port))
                sock.sendall(f"AUTH|{hash_password(password)}\n".encode("utf-8"))
                resp = sock.recv(1024).decode("utf-8", errors="ignore").strip()
                if resp != "AUTH_OK":
                    sock.close()
                    Clock.schedule_once(lambda _dt: self.connect_screen.set_status("Wrong password."), 0)
                    return
                sock.settimeout(None)
            except OSError as exc:
                Clock.schedule_once(lambda _dt, e=exc: self.connect_screen.set_status(f"Failed: {e}"), 0)
                return

            self.sock = sock
            self.connected = True
            Clock.schedule_once(lambda _dt: self._enter_chat(f"{host}:{port}"), 0)
            self._receive_loop()

        threading.Thread(target=worker, daemon=True).start()

    def _enter_chat(self, title: str):
        self.chat_screen.clear_messages()
        self.chat_screen.set_room_title(title)
        self.chat_screen.add_message("System", f"Connected as {self.current_user}.")
        self.sm.current = "chat"

    def _receive_loop(self):
        buf = ""
        try:
            while self.connected and self.sock:
                data = self.sock.recv(4096)
                if not data:
                    break
                buf += data.decode("utf-8", errors="ignore")
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    line = line.strip()
                    if "|||" in line:
                        sender, text = line.split("|||", 1)
                        Clock.schedule_once(lambda _dt, s=sender, t=text: self.chat_screen.add_message(s, t), 0)
        except OSError:
            pass
        finally:
            if self.connected:
                Clock.schedule_once(lambda _dt: self.leave_to_lobby("Disconnected."), 0)

    def send_message(self):
        msg = self.chat_screen.msg_input.text.strip()
        if not msg or not self.connected or not self.sock:
            return
        try:
            self.sock.sendall(f"{self.current_user}|||{msg}\n".encode("utf-8"))
            self.chat_screen.msg_input.text = ""
            self.chat_screen.msg_input.focus = True
        except OSError:
            self.leave_to_lobby("Send failed.")

    def leave_to_lobby(self, status_msg: str = "Disconnected."):
        self.connected = False
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
        if self.server:
            self.server.stop()
            self.server = None
        self.connect_screen.set_status(status_msg)
        self.sm.current = "connect"

    def on_stop(self):
        self.leave_to_lobby()


if __name__ == "__main__":
    AuraMobileApp().run()
