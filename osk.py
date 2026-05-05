#!/usr/bin/env python3
"""Wayland 虚拟键盘 — uinput 内核注入, 配合 KWin 窗口规则防止焦点抢夺

主题选择: --theme dark (默认) | light | system
"""

import sys
import time
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk
from evdev import UInput, ecodes as e

# ── 主题定义 ─────────────────────────────────────────────────────
THEMES = {
    "dark": b"""
        * { background-color: #2d2d2d; color: #ffffff; }
        window { background-color: #2d2d2d; }
        box { background-color: #2d2d2d; }
        button {
            font-size: 12px;
            padding: 2px 4px;
            border: 1px solid #555;
            border-radius: 4px;
            background-image: none;
            background-color: #3c3c3c;
            color: #ffffff;
            outline: none;
            text-shadow: none;
            box-shadow: none;
        }
        button:hover {
            background-color: #4a4a4a;
            border-color: #777;
        }
        button:active {
            background-color: #555;
        }
        button label {
            color: #ffffff;
        }
        .mod-active {
            background-color: #4a90d9;
            color: #ffffff;
            font-weight: bold;
        }
    """,
    "light": b"""
        window, box { background-color: #f0f0f0; }
        button {
            font-size: 12px;
            padding: 2px 4px;
            border: 1px solid #bbb;
            border-radius: 4px;
            background-color: #fafafa;
            color: #222;
            outline: none;
        }
        button:hover {
            background-color: #e8e8e8;
            border-color: #999;
        }
        button:active {
            background-color: #ddd;
        }
        .mod-active {
            background-color: #4a90d9;
            color: white;
            font-weight: bold;
        }
    """,
    "system": b"""
        button { font-size: 12px; }
        .mod-active {
            background-color: #4a90d9;
            color: white;
            font-weight: bold;
        }
    """,
}


def _letter_code(letter):
    """根据字母获取正确的 keycode (不能简单用 KEY_A + offset, 因为不连续)"""
    return getattr(e, f"KEY_{letter.upper()}")


# ── 按键映射 ────────────────────────────────────────────────────
CHAR_MAP = {
    # 小写字母: 直接映射
    **{c: _letter_code(c) for c in "abcdefghijklmnopqrstuvwxyz"},
    # 大写字母: shift + 对应 keycode
    **{c.upper(): (_letter_code(c), "shift") for c in "abcdefghijklmnopqrstuvwxyz"},
    # 数字/符号 (小写 = 数字, 大写 = 符号 + shift)
    "`": e.KEY_GRAVE,    "~": (e.KEY_GRAVE, "shift"),
    "1": e.KEY_1,        "!": (e.KEY_1, "shift"),
    "2": e.KEY_2,        "@": (e.KEY_2, "shift"),
    "3": e.KEY_3,        "#": (e.KEY_3, "shift"),
    "4": e.KEY_4,        "$": (e.KEY_4, "shift"),
    "5": e.KEY_5,        "%": (e.KEY_5, "shift"),
    "6": e.KEY_6,        "^": (e.KEY_6, "shift"),
    "7": e.KEY_7,        "&": (e.KEY_7, "shift"),
    "8": e.KEY_8,        "*": (e.KEY_8, "shift"),
    "9": e.KEY_9,        "(": (e.KEY_9, "shift"),
    "0": e.KEY_0,        ")": (e.KEY_0, "shift"),
    "-": e.KEY_MINUS,    "_": (e.KEY_MINUS, "shift"),
    "=": e.KEY_EQUAL,    "+": (e.KEY_EQUAL, "shift"),
    "[": e.KEY_LEFTBRACE,  "{": (e.KEY_LEFTBRACE, "shift"),
    "]": e.KEY_RIGHTBRACE, "}": (e.KEY_RIGHTBRACE, "shift"),
    "\\": e.KEY_BACKSLASH, "|": (e.KEY_BACKSLASH, "shift"),
    ";": e.KEY_SEMICOLON,  ":": (e.KEY_SEMICOLON, "shift"),
    "'": e.KEY_APOSTROPHE, "\"": (e.KEY_APOSTROPHE, "shift"),
    ",": e.KEY_COMMA,    "<": (e.KEY_COMMA, "shift"),
    ".": e.KEY_DOT,      ">": (e.KEY_DOT, "shift"),
    "/": e.KEY_SLASH,    "?": (e.KEY_SLASH, "shift"),
}

SPECIAL = {
    "BackSpace": e.KEY_BACKSPACE,
    "Tab":       e.KEY_TAB,
    "Return":    e.KEY_ENTER,
    "Escape":    e.KEY_ESC,
    "Left":      e.KEY_LEFT,
    "Right":     e.KEY_RIGHT,
    "Up":        e.KEY_UP,
    "Down":      e.KEY_DOWN,
    "Home":      e.KEY_HOME,
    "End":       e.KEY_END,
    "Delete":    e.KEY_DELETE,
    "space":     e.KEY_SPACE,
}

MODS = {"ctrl": e.KEY_LEFTCTRL, "alt": e.KEY_LEFTALT, "shift": e.KEY_LEFTSHIFT}


def _gather_codes():
    codes = set()
    for v in CHAR_MAP.values():
        codes.add(v[0] if isinstance(v, tuple) else v)
    codes.update(SPECIAL.values())
    codes.update(MODS.values())
    return sorted(codes)


ALL_CODES = _gather_codes()


class VirtualKeyboard(Gtk.Window):
    def __init__(self):
        Gtk.Window.__init__(self, title="虚拟键盘 (UInput)")
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_keep_above(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_decorated(True)
        self.set_resizable(False)

        self.shift_active = True
        self.ctrl_active = False
        self.alt_active = False
        self._uinput = None

        self._init_uinput()
        self._build_ui()

    # ── UInput 管理 ──────────────────────────────────────────────

    def _init_uinput(self):
        try:
            self._uinput = UInput(
                {e.EV_KEY: ALL_CODES},
                name="osk-virtual-keyboard",
                vendor=0x1234, product=0x5678, version=0x01,
            )
            print(f"[OSK] uinput 就绪: {self._uinput.device.path}")
        except Exception as ex:
            print(f"[OSK] uinput 创建失败: {ex}")
            self._uinput = None

    def _close_uinput(self):
        if self._uinput:
            try:
                self._uinput.syn()
                self._uinput.close()
                print("[OSK] uinput 已关闭")
            except Exception:
                pass
            self._uinput = None

    def _inject(self, code, press):
        if self._uinput:
            try:
                self._uinput.write(e.EV_KEY, code, 1 if press else 0)
                self._uinput.syn()
            except Exception as ex:
                print(f"[OSK] 注入失败: {ex}")

    def _inject_key(self, base_code, extra_mod_codes):
        """直接注入按键 (不隐藏窗口, 依赖 KWin 规则防止焦点抢夺)"""
        if not self._uinput:
            return
        try:
            for m in extra_mod_codes:
                self._inject(m, True)
                time.sleep(0.002)
            self._inject(base_code, True)
            time.sleep(0.002)
            self._inject(base_code, False)
            time.sleep(0.002)
            for m in reversed(extra_mod_codes):
                self._inject(m, False)
                time.sleep(0.002)
            self._uinput.syn()
        except Exception as ex:
            print(f"[OSK] 按键注入异常: {ex}")

    # ── UI 构建 ──────────────────────────────────────────────────

    def _build_ui(self):
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        vbox.set_margin_start(4); vbox.set_margin_end(4)
        vbox.set_margin_top(4); vbox.set_margin_bottom(4)

        # Row 1: 数字行
        r = Gtk.Box(spacing=2)
        for k in ["`","1","2","3","4","5","6","7","8","9","0","-","="]:
            r.pack_start(self._key_btn(k), False, False, 0)
        r.pack_start(self._btn("⌫", 52, lambda: self._on_special("BackSpace")), False, False, 0)
        vbox.pack_start(r, False, False, 0)

        # Row 2: QWERTY 上排
        r = Gtk.Box(spacing=2)
        r.pack_start(self._btn("Tab", 52, lambda: self._on_special("Tab")), False, False, 0)
        for k in ["q","w","e","r","t","y","u","i","o","p","[","]","\\"]:
            r.pack_start(self._key_btn(k), False, False, 0)
        vbox.pack_start(r, False, False, 0)

        # Row 3: 中排
        r = Gtk.Box(spacing=2)
        r.pack_start(self._btn("Caps", 56, self._on_caps), False, False, 0)
        for k in ["a","s","d","f","g","h","j","k","l",";","'"]:
            r.pack_start(self._key_btn(k), False, False, 0)
        r.pack_start(self._btn("⏎", 68, lambda: self._on_special("Return")), False, False, 0)
        vbox.pack_start(r, False, False, 0)

        # Row 4: 下排
        r = Gtk.Box(spacing=2)
        self.shift_btn = self._btn("", 72, self._on_shift)
        r.pack_start(self.shift_btn, False, False, 0)
        for k in ["z","x","c","v","b","n","m",",",".","/"]:
            r.pack_start(self._key_btn(k), False, False, 0)
        self.shift_btn2 = self._btn("", 72, self._on_shift)
        r.pack_start(self.shift_btn2, False, False, 0)
        self._update_shift_btns()
        vbox.pack_start(r, False, False, 0)

        # Row 5: 修饰键 + 空格 + 方向键
        r = Gtk.Box(spacing=2)

        self.ctrl_btn = self._btn("Ctrl", 52, lambda: self._on_mod("ctrl"))
        r.pack_start(self.ctrl_btn, False, False, 0)
        self.alt_btn = self._btn("Alt", 42, lambda: self._on_mod("alt"))
        r.pack_start(self.alt_btn, False, False, 0)
        r.pack_start(self._btn("Esc", 42, lambda: self._on_special("Escape")), False, False, 0)

        r.pack_start(self._btn("␣", 160, lambda: self._on_special("space")), True, True, 0)

        # 方向键
        r.pack_start(self._btn("←", 40, lambda: self._on_special("Left")), False, False, 0)
        r.pack_start(self._btn("↓", 40, lambda: self._on_special("Down")), False, False, 0)
        r.pack_start(self._btn("↑", 40, lambda: self._on_special("Up")), False, False, 0)
        r.pack_start(self._btn("→", 40, lambda: self._on_special("Right")), False, False, 0)

        r.pack_start(self._btn("✕", 42, self._on_close), False, False, 0)
        vbox.pack_start(r, False, False, 0)

        self.add(vbox)

    def _key_btn(self, key):
        label = self._shift_label(key) if self.shift_active else key
        btn = Gtk.Button(label=label)
        btn.set_size_request(40, 40)
        btn.set_can_focus(False)
        btn.orig_key = key
        btn.connect("clicked", self._on_char, key)
        return btn

    def _btn(self, label, width, callback):
        btn = Gtk.Button(label=label)
        btn.set_size_request(width, 40)
        btn.set_can_focus(False)
        btn.connect("clicked", lambda w, cb=callback: cb())
        return btn

    # ── 按键回调 ─────────────────────────────────────────────────

    def _on_char(self, widget, key):
        # 决定查找哪个字符: 大写模式查找 shifted 字符，否则查原始
        lookup = self._shift_label(key) if self.shift_active else key
        info = CHAR_MAP.get(lookup)
        if info is None:
            print(f"[OSK] 未知按键: {lookup}")
            return

        if isinstance(info, tuple):
            base_code, mod_name = info
            extra_mods = [MODS[mod_name]]
        else:
            base_code = info
            extra_mods = []

        mod_codes = list(extra_mods)
        if self.ctrl_active:
            mod_codes.append(e.KEY_LEFTCTRL)
        if self.alt_active:
            mod_codes.append(e.KEY_LEFTALT)

        self._inject_key(base_code, mod_codes)

    def _on_special(self, name):
        code = SPECIAL.get(name)
        if code is None:
            return
        mod_codes = []
        if self.ctrl_active:
            mod_codes.append(e.KEY_LEFTCTRL)
        if self.alt_active:
            mod_codes.append(e.KEY_LEFTALT)
        self._inject_key(code, mod_codes)

    def _on_shift(self):
        self.shift_active = not self.shift_active
        self._update_shift_btns()
        self._refresh_keys()

    def _on_caps(self):
        self._on_shift()

    def _on_mod(self, mod):
        if mod == "ctrl":
            self.ctrl_active = not self.ctrl_active
            ctx = self.ctrl_btn.get_style_context()
            (ctx.add_class if self.ctrl_active else ctx.remove_class)("mod-active")
        elif mod == "alt":
            self.alt_active = not self.alt_active
            ctx = self.alt_btn.get_style_context()
            (ctx.add_class if self.alt_active else ctx.remove_class)("mod-active")

    def _on_close(self):
        self._close_uinput()
        self.destroy()

    # ── UI 辅助 ─────────────────────────────────────────────────

    def _update_shift_btns(self):
        t = "↑ Shift" if not self.shift_active else "⇑ SHIFT"
        self.shift_btn.set_label(t)
        self.shift_btn2.set_label(t)

    def _refresh_keys(self):
        vbox = self.get_child()
        for row in vbox.get_children():
            if isinstance(row, Gtk.Box):
                for btn in row.get_children():
                    if hasattr(btn, "orig_key"):
                        k = btn.orig_key
                        btn.set_label(self._shift_label(k) if self.shift_active else k)

    @staticmethod
    def _shift_label(key):
        m = {
            "`": "~", "1": "!", "2": "@", "3": "#", "4": "$", "5": "%",
            "6": "^", "7": "&", "8": "*", "9": "(", "0": ")", "-": "_",
            "=": "+", "[": "{", "]": "}", "\\": "|", ";": ":", "'": "\"",
            ",": "<", ".": ">", "/": "?",
        }
        return m.get(key, key.upper())


def main():
    import signal
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    theme = "dark"
    if "--theme" in sys.argv:
        idx = sys.argv.index("--theme")
        if idx + 1 < len(sys.argv):
            theme = sys.argv[idx + 1]
    if theme not in THEMES:
        print(f"[OSK] 未知主题: {theme}, 可用: {', '.join(THEMES)}")
        theme = "dark"

    css = THEMES[theme]
    sp = Gtk.CssProvider()
    sp.load_from_data(css)
    screen = Gdk.Screen.get_default()
    Gtk.StyleContext.add_provider_for_screen(
        screen, sp, Gtk.STYLE_PROVIDER_PRIORITY_USER)

    print(f"[OSK] 主题: {theme}")
    if theme == "dark":
        settings = Gtk.Settings.get_default()
        settings.set_property("gtk-application-prefer-dark-theme", True)

    win = VirtualKeyboard()
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
