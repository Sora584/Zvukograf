"""GUI aplikace (wxPython): obraz, ovladaci panel, prehravani zvuku.

Snimky se pocitaji ve vlastnim vlakne (MainFrame._render_loop), hlavni vlakno wx je jen
zobrazuje a obsluhuje ovladani, takze posuvniky reaguji plynule i pri narocnem snimku.
Synchronizace obrazu se zvukem se bere z cteci pozice prehravace (Phasor v audio vlakne pyo).
"""
import math
import os
import sys
import threading
import time

import cv2
import numpy as np
import pyo
import wx

from audio import (EQ_OFF_DB, FEATURES, SILENT, Player, analyze, apply_eq, default_output_id, eq_gain,
                   estimate_tempo, features_at, load_samples)
from generators import start_pool, stop_pool
from visualizer import COLORMAPS, MODES, Visualizer, open_writer

EQ_BANDS = (("eq_bass", "Basy"), ("eq_mid", "Středy"), ("eq_high", "Výšky"))
ZOOM_RANGE = (0.2, 4.0)
WHEEL_STEP = 1.1  # jeden krok kolecka mysi = zoom ×1,1


class Canvas(wx.Panel):
    """Zobrazuje posledni snimek (BGR numpy). Kolecko mysi = zoom, tazeni = otaceni obrazu."""

    def __init__(self, parent, main):
        super().__init__(parent)
        self.main = main
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetMinSize((480, 300))
        self.frame = None
        self.drag = None  # uhel kurzoru kolem stredu pri tazeni [rad]
        self.Bind(wx.EVT_PAINT, self.on_paint)
        # vizualizace se renderuje presne ve velikosti platna -> obraz vzdy vyplni volnou plochu
        self.Bind(wx.EVT_SIZE, lambda e: (main.vis.resize(*self.GetClientSize()), e.Skip()))
        self.Bind(wx.EVT_MOUSEWHEEL, self.on_wheel)
        self.Bind(wx.EVT_LEFT_DOWN, self.on_down)
        self.Bind(wx.EVT_MOTION, self.on_motion)
        self.Bind(wx.EVT_LEFT_UP, self.on_up)
        self.Bind(wx.EVT_MOUSE_CAPTURE_LOST, lambda e: setattr(self, "drag", None))

    def show(self, bgr):
        self.frame = bgr
        self.Refresh(False)
        self.Update()  # prekreslit hned, ne az pri dalsim pruchodu smyckou udalosti

    def on_paint(self, _):
        dc = wx.AutoBufferedPaintDC(self)
        dc.SetBackground(wx.BLACK_BRUSH)
        dc.Clear()
        if self.frame is None:
            return
        cw, ch = self.GetClientSize()
        fh, fw = self.frame.shape[:2]
        img = self.frame
        if (fw, fh) != (cw, ch):  # jen tesne po zmene velikosti okna, jinak snimek sedi presne
            k = min(cw / fw, ch / fh)
            fw, fh = max(1, int(fw * k)), max(1, int(fh * k))
            img = cv2.resize(img, (fw, fh))
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        dc.DrawBitmap(wx.Bitmap.FromBuffer(fw, fh, rgb), (cw - fw) // 2, (ch - fh) // 2)

    def _angle(self, e):
        cw, ch = self.GetClientSize()
        x, y = e.GetPosition()
        return math.atan2(ch / 2 - y, x - cw / 2)  # osa y nahoru: kladny uhel = proti smeru hodin

    def on_wheel(self, e):
        self.main.zoom_by(WHEEL_STEP ** (e.GetWheelRotation() / max(1, e.GetWheelDelta())))

    def on_down(self, e):
        self.drag = self._angle(e)
        self.CaptureMouse()

    def on_motion(self, e):
        if self.drag is not None and e.Dragging():
            a = self._angle(e)
            # obraz se otoci o stejny uhel jako kurzor kolem stredu (prechod pres ±π bez skoku)
            self.main.vis.turn_by(math.remainder(a - self.drag, 2 * math.pi))
            self.drag = a

    def on_up(self, _):
        self.drag = None
        if self.HasCapture():
            self.ReleaseMouse()


class MainFrame(wx.Frame):
    def __init__(self, cfg, args, resolve):
        super().__init__(None, title="Zvukograf", size=(1320, 860))
        self.cfg = cfg
        self.fps = cfg["fps"]
        self.vis = Visualizer(cfg)
        self.vis.budget = cfg["frame_budget"] / self.fps  # zbytek snimku zbude na zobrazeni
        start_pool()  # procesy pro Juliovu mnozinu startuji soubezne s bootem serveru
        self.server = pyo.Server(duplex=0)
        self.server.setOutputDevice(pyo.pa_get_default_output())
        self.server.boot().start()
        self.out_dev = default_output_id()
        # Stav prehravani sdileny s vlaknem vykreslovani (to cte pozici, priznaky a zapisuje video).
        self.state = threading.RLock()
        self.player = None
        self.playing = False
        self.pos0 = 0.0     # pozice ve zvuku pri poslednim play/pause [s]
        self.t0 = 0.0       # cas posledniho play
        self.writer = None
        self.rec_t0, self.rec_frames, self.rec_size = 0.0, 0, None
        self.out_dir = resolve(cfg["output_dir"])
        # tiche priznaky, dokud se nenacte zvuk (kdyz vychozi sample chybi, aplikace bezi dal)
        self.feats = {k: np.zeros(1, np.float32) for k in FEATURES}
        self.shares = np.full(3, 1 / 3, np.float32)
        self.gains = (1.0, 1.0, 1.0)
        self.duration, self.name = 1.0, "(žádný zvuk)"
        self.dt_avg = 1 / self.fps  # prumerna doba snimku (fps = 1 / prumer; prumer 1/dt by pri kolisani nadsazoval)
        self.latest, self.paint_pending, self.closing = None, False, False

        self.canvas = Canvas(self, self)
        self.status = self.CreateStatusBar()
        side = wx.ScrolledWindow(self, style=wx.VSCROLL)
        side.SetScrollRate(0, 12)
        self.side = side
        self.box = wx.BoxSizer(wx.VERTICAL)
        self._build_controls()
        side.SetSizer(self.box)
        side.SetMinSize((self.box.GetMinSize()[0] + 20, -1))

        # uzke tlacitko mezi obrazem a panelem zustava videt i se schovanym panelem
        self.panel_btn = wx.Button(self, label="▶", size=(22, -1), style=wx.BU_EXACTFIT)
        self.panel_btn.SetToolTip("Schovat / zobrazit nastavení [H]")
        self.panel_btn.Bind(wx.EVT_BUTTON, lambda e: self.toggle_panel())

        # casova stopa skladby pod obrazem: zobrazuje pozici, tazenim/kliknutim se pretaci
        self.seek_slider = wx.Slider(self, minValue=0, maxValue=1000)
        self.seek_slider.Bind(wx.EVT_SLIDER, self.on_seek)
        self.time_label = wx.StaticText(self, label="0:00 / 0:00")
        self.seek_call = None   # odlozene spusteni zvuku po pretaceni
        self.seek_last = 0.0    # cas posledniho zasahu uzivatele do casove stopy
        seek_row = wx.BoxSizer(wx.HORIZONTAL)
        seek_row.Add(self.seek_slider, 1, wx.EXPAND)
        seek_row.Add(self.time_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT | wx.RIGHT, 8)
        left = wx.BoxSizer(wx.VERTICAL)
        left.Add(self.canvas, 1, wx.EXPAND)
        left.Add(seek_row, 0, wx.EXPAND | wx.TOP | wx.BOTTOM, 4)

        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(left, 1, wx.EXPAND)
        row.Add(self.panel_btn, 0, wx.EXPAND)
        row.Add(side, 0, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(row)

        self.Bind(wx.EVT_CHAR_HOOK, self.on_key)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        # hlidani vystupniho zarizeni (sluchatka, Bluetooth) v hlavnim vlakne, kazdych 0,5 s
        self.out_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda e: self.follow_output_device(), self.out_timer)
        self.out_timer.Start(500)
        # zvuk se nacte az po zobrazeni okna (analyza trva), do te doby obraz bezi s tichem
        wx.CallAfter(self.load, resolve(args.sample or cfg["sample"]))
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._render_loop, name="render", daemon=True)
        self.thread.start()

    # ---- ovladaci prvky
    def _label(self, text):
        self.box.Add(wx.StaticText(self.side, label=text), 0, wx.TOP, 6)

    def _choice(self, text, items, value, on_change):
        self._label(text)
        c = wx.Choice(self.side, choices=items)
        c.SetStringSelection(value)
        c.Bind(wx.EVT_CHOICE, lambda e: on_change(e.GetString()))
        self.box.Add(c, 0, wx.EXPAND)
        return c

    def _checkbox(self, text, key, on_change=None, flags=wx.TOP, border=6):
        cb = wx.CheckBox(self.side, label=text)
        cb.SetValue(self.vis.params[key])
        cb.Bind(wx.EVT_CHECKBOX, lambda e: (on_change or (lambda v: self.vis.set(**{key: v})))(cb.GetValue()))
        self.box.Add(cb, 0, flags, border)
        return cb

    def _slider(self, text, key, lo, hi, scale=1.0, on_change=None, fmt="{:g}".format):
        """Posuvnik nastavujici parametr vizualizace `key` = hodnota / scale; `on_change(v)` navic."""
        value = self.vis.params[key]
        lbl = wx.StaticText(self.side, label=f"{text}: {fmt(value)}")
        self.box.Add(lbl, 0, wx.TOP, 6)
        s = wx.Slider(self.side, value=int(round(value * scale)), minValue=lo, maxValue=hi, size=(230, -1))
        s.label, s.text, s.fmt, s.scale = lbl, text, fmt, scale

        def changed(_):
            v = s.GetValue() / scale if scale != 1 else s.GetValue()
            lbl.SetLabel(f"{text}: {fmt(v)}")
            self.vis.set(**{key: v})
            if on_change:
                on_change(v)

        s.Bind(wx.EVT_SLIDER, changed)
        self.box.Add(s, 0, wx.EXPAND)
        return s

    def _sync(self, slider, value):
        """Nastavi posuvnik a jeho popisek na hodnotu zmenenou jinak nez posuvnikem."""
        slider.SetValue(int(round(value * slider.scale)))
        slider.label.SetLabel(f"{slider.text}: {slider.fmt(value)}")

    def _button(self, text, handler, sizer=None):
        b = wx.Button(self.side, label=text)
        b.Bind(wx.EVT_BUTTON, lambda e: handler())
        (sizer or self.box).Add(b, 1, wx.EXPAND | wx.TOP, 4)
        return b

    def _build_controls(self):
        p, cfg = self.vis.params, self.cfg
        row = wx.BoxSizer(wx.HORIZONTAL)
        self._button("Načíst zvuk…", self.on_open, row)
        self.play_btn = self._button("▶ Přehrát", self.toggle_play, row)
        self.box.Add(row, 0, wx.EXPAND)

        names = list(MODES.values())
        self.mode_choice = self._choice("Generátor [1/2]", names, MODES[p["mode"]],
                                        lambda s: self.set_mode(next(k for k, v in MODES.items() if v == s)))
        self._choice("Barevná paleta", list(COLORMAPS), p["colormap"], lambda s: self.vis.set(colormap=s))
        self._slider("Citlivost na zvuk", "sensitivity", 0, 300, 100)
        self._slider("Vliv dynamiky skladby", "dynamics", 0, 200, 100)
        self.speed_slider = self._slider("Rychlost animace", "speed", 0, 300, 100)
        self._checkbox("Podle tempa skladby", "auto_speed", self.set_auto_speed, border=2)
        self.tempo_double = self._checkbox("2× tempo", "tempo_double", self.set_tempo_double,
                                           wx.TOP | wx.LEFT, 2)
        self.zoom_slider = self._slider("Zoom / měřítko [kolečko]", "zoom", 20, 400, 100)
        self._slider("Stopy (feedback)", "trail", 0, 95, 100)

        self._label("— Juliova množina —")
        self._slider("Max. iterací", "iterations", 20, 500)

        self._label("— L-systém —")
        self.preset_choice = self._choice("Předloha", list(cfg["lsystems"]), p["preset"], self.set_preset)
        self.depth_slider = self._slider("Max. hloubka rekurze", "depth", 1, cfg["lsystems"][p["preset"]]["max_depth"])
        self._slider("Vítr (výkyv větví °)", "sway", 0, 150, 10)

        self._label("— Ekvalizér —")
        db = lambda v: "vyp." if v <= EQ_OFF_DB else f"{v:+g} dB"  # noqa: E731
        self.eq_sliders = [self._slider(name, key, int(EQ_OFF_DB), 12, on_change=lambda v: self.update_eq(), fmt=db)
                           for key, name in EQ_BANDS]
        self._button("Rovně (0 dB)", self.flat_eq)

        self._label("— Výstup —")
        self._slider("Hlasitost", "volume", 0, 100, 100, on_change=lambda v: self.player and self.player.set_volume(v))
        self._slider("Zpoždění obrazu za zvukem", "latency", 0, 400, 1000, fmt=lambda v: f"{v * 1000:.0f} ms")
        self._checkbox("Ukazatele zvukových příznaků", "meters")
        row = wx.BoxSizer(wx.HORIZONTAL)
        self._button("Uložit PNG [S]", self.save_png, row)
        self.rec_btn = self._button("● Nahrávat [R]", self.toggle_record, row)
        self.box.Add(row, 0, wx.EXPAND | wx.TOP, 6)
        row = wx.BoxSizer(wx.HORIZONTAL)
        # CallAfter: panel (vcetne tohoto tlacitka) se prestavi az po dokonceni udalosti kliknuti
        self._button("↺ Výchozí nastavení", lambda: wx.CallAfter(self.reset_settings), row)
        self.box.Add(row, 0, wx.EXPAND)
        self.box.Add(wx.StaticText(self.side, label="Mezerník = přehrát/pauza, H = schovat panel\n"
                                                    "Kolečko myši = zoom, tažení = otáčení obrazu"), 0, wx.TOP, 8)

    # ---- akce
    def reset_settings(self):
        """Vrati parametry vizualizace na vychozi z konfigurace a panel postavi znovu."""
        self.vis.set(**self.cfg["defaults"])
        self.vis.turn_by(-self.vis.turn)
        if self.player:
            self.player.set_volume(self.vis.params["volume"])
        self.side.DestroyChildren()
        self.box.Clear()
        self._build_controls()
        if self.playing:
            self.play_btn.SetLabel("⏸ Pauza")
        if self.writer:
            self.rec_btn.SetLabel("■ Stop záznam")
        self.set_auto_speed(self.vis.params["auto_speed"])
        self.update_eq()
        self.side.Layout()
        self.Layout()

    def toggle_panel(self):
        """Schova/zobrazi panel nastaveni; obraz se roztahne na uvolnene misto."""
        shown = not self.side.IsShown()
        self.side.Show(shown)
        self.panel_btn.SetLabel("▶" if shown else "◀")
        self.Layout()

    def zoom_by(self, k):
        z = min(max(self.vis.params["zoom"] * k, ZOOM_RANGE[0]), ZOOM_RANGE[1])
        self.vis.set(zoom=z)
        self._sync(self.zoom_slider, z)

    def update_eq(self):
        """Zisky ekvalizeru z posuvniku -> prehravac (zvuk) a priznaky pro obraz (apply_eq)."""
        gains = tuple(eq_gain(self.vis.params[key]) for key, _ in EQ_BANDS)
        with self.state:
            self.gains = gains
            if self.player:
                self.player.set_eq(gains)

    def flat_eq(self):
        self.vis.set(**{key: 0 for key, _ in EQ_BANDS})
        for s in self.eq_sliders:
            self._sync(s, 0)
        self.update_eq()

    def on_seek(self, _):
        self.seek(self.seek_slider.GetValue() / 1000 * self.duration)

    def seek(self, sec):
        """Pretoci na `sec`. Obraz skoci hned; zvuk se pri tazeni posuvnikem spusti az
        120 ms po poslednim pohybu, aby se pyo prehravac nerestartoval s kazdou udalosti."""
        with self.state:
            self.pos0, self.t0, self.seek_last = sec, time.perf_counter(), time.perf_counter()
            if self.playing:
                self.player.stop()
        if self.playing:
            if self.seek_call:
                self.seek_call.Stop()
            self.seek_call = wx.CallLater(120, self._resume_after_seek)

    def _resume_after_seek(self):
        with self.state:
            if self.playing:
                self.player.play(self.position())

    def set_mode(self, mode):
        self.vis.set(mode=mode)
        self.mode_choice.SetStringSelection(MODES[mode])

    def set_auto_speed(self, on):
        """Zapne/vypne rychlost podle tempa; posuvnik pak jen ukazuje odvozenou hodnotu."""
        self.vis.set(auto_speed=on)
        sl, tempo = self.speed_slider, self.vis.tempo
        if on and tempo:
            speed = self.vis.speed()
            sl.SetValue(int(round(speed * 100)))
            double = " ×2" if self.vis.params["tempo_double"] else ""
            sl.label.SetLabel(f"Rychlost animace: {speed:.2f} ({tempo:.0f} BPM{double})")
        else:
            sl.SetValue(int(round(self.vis.params["speed"] * 100)))
            note = " (tempo nezjištěno)" if on else ""
            sl.label.SetLabel(f"Rychlost animace: {self.vis.params['speed']:g}{note}")
        sl.Enable(not (on and tempo))
        self.tempo_double.Enable(on)  # 2× se uplatni jen pri rychlosti podle tempa

    def set_tempo_double(self, on):
        """Dvojnasobna rychlost podle tempa (kdyz odhad vyjimecne chyti polovicni tempo skladby)."""
        self.vis.set(tempo_double=on)
        self.set_auto_speed(self.vis.params["auto_speed"])  # prepocita posuvnik a popisek

    def set_preset(self, name):
        self.vis.set(preset=name)
        self.preset_choice.SetStringSelection(name)
        self.depth_slider.SetMax(self.cfg["lsystems"][name]["max_depth"])  # hlubsi urovne se nevykresli
        self.depth_slider.SetValue(self.vis.params["depth"])
        self.depth_slider.GetEventHandler().ProcessEvent(wx.CommandEvent(wx.wxEVT_SLIDER, self.depth_slider.GetId()))

    def load(self, path):
        try:
            with wx.BusyCursor():
                samples, sr, table = load_samples(path)
                feats = analyze(samples, sr, self.fps)
                tempo = estimate_tempo(samples, sr)
        except Exception as exc:  # neplatny soubor nesmi shodit aplikaci ani zastavit hrajici skladbu
            wx.MessageBox(f"Soubor nelze načíst:\n{exc}", "Chyba", wx.ICON_ERROR)
            return
        was_playing = self.playing
        self.pause()
        with self.state:
            self.feats, self.shares, self.vis.tempo = feats, feats["band_share"], tempo
            self.duration = len(samples) / sr
            self.player = Player(table, self.vis.params["volume"], self.gains)
            self.pos0 = 0.0
            self.name = os.path.basename(path)
        self.set_auto_speed(self.vis.params["auto_speed"])  # nove tempo -> nova rychlost
        if was_playing:
            self.toggle_play()

    def on_open(self):
        with wx.FileDialog(self, "Vyber zvukový sample", wildcard="Zvuk|*.wav;*.mp3;*.aif;*.aiff;*.flac;*.ogg",
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                self.load(dlg.GetPath())

    def position(self):
        # Hraje-li zvuk, pozice se bere z audio vlakna; podle hodin jen v pauze a behem
        # odlozeneho spusteni po pretaceni (prehravac tehdy stoji).
        with self.state:
            pos = self.player.position() if self.playing and self.player else None
            if pos is None:
                pos = self.pos0 + (time.perf_counter() - self.t0 if self.playing else 0.0)
            return pos % self.duration

    def pause(self):
        with self.state:
            if self.playing:
                self.pos0 = self.position()
                self.player.stop()
                self.playing = False
        self.play_btn.SetLabel("▶ Přehrát")

    def toggle_play(self):
        if self.playing:
            self.pause()
            return
        with self.state:
            if not self.player:
                return
            self.player.play(self.pos0)
            self.t0 = time.perf_counter()
            self.playing = True
        self.play_btn.SetLabel("⏸ Pauza")

    def save_png(self):
        if self.canvas.frame is None:  # jeste se nevykreslil zadny snimek
            return
        os.makedirs(self.out_dir, exist_ok=True)
        path = os.path.join(self.out_dir, f"zvukograf_{time.strftime('%Y%m%d_%H%M%S')}.png")
        cv2.imwrite(path, self.canvas.frame)
        self.status.SetStatusText(f"Uloženo: {path}")

    def toggle_record(self):
        with self.state:
            if self.writer:
                self.writer.release()
                self.writer = None
                self.rec_btn.SetLabel("● Nahrávat [R]")
                return
            os.makedirs(self.out_dir, exist_ok=True)
            path = os.path.join(self.out_dir, f"zaznam_{time.strftime('%Y%m%d_%H%M%S')}.mp4")
            self.rec_size = (self.vis.w, self.vis.h)  # velikost videa je pevna i pri zmene okna
            self.writer = open_writer(path, self.fps, self.rec_size)
            self.rec_t0, self.rec_frames = time.perf_counter(), 0
        self.rec_btn.SetLabel("■ Stop záznam")

    def on_key(self, e):
        key = e.GetKeyCode()
        if isinstance(self.FindFocus(), wx.Slider) and key in (wx.WXK_LEFT, wx.WXK_RIGHT, wx.WXK_UP, wx.WXK_DOWN):
            e.Skip()
        elif key == wx.WXK_SPACE:
            self.toggle_play()
        elif key in (ord("1"), ord("2")):
            self.set_mode(list(MODES)[key - ord("1")])
        elif key == ord("S"):
            self.save_png()
        elif key == ord("R"):
            self.toggle_record()
        elif key == ord("H"):
            self.toggle_panel()
        else:
            e.Skip()

    # ---- vykreslovani (vlastni vlakno)
    def _render_loop(self):
        """Snimky v pevnem rytmu fps: kazdy termin je absolutni (next += 1/fps), takze se doba
        renderu ani nepresnost cekani nescitaji. Pri zpozdeni se termin posune na ted
        (zadne dohaneni davkou snimku)."""
        last = next_t = time.perf_counter()
        while not self.stop.is_set():
            now = time.perf_counter()
            dt, last = now - last, now
            with self.state:
                pos = self.position()
                # zvuk z vystupu zazni o latenci zarizeni pozdeji, nez ho prehravac spocita
                # (u kabelu ~ jako snimek obrazu, u Bluetooth sluchatek 0,15–0,25 s); tesne po
                # spusteni je ve sluchatkach jeste ticho, ne konec skladby (pozice − latence < 0)
                lat = self.vis.params["latency"]
                f = features_at(self.feats, pos - lat, self.fps) if self.playing and now - self.t0 >= lat else SILENT
                f = apply_eq(f, self.gains, self.shares)
            frame = self.vis.render(f, dt)
            with self.state:
                if self.writer:
                    # Video ma pevne fps: zapise se tolik snimku, kolik odpovida uplynulemu casu
                    # (pri poklesu vykonu se snimek zopakuje, zaznam tak nezrychli a sedi se zvukem).
                    due = int((now - self.rec_t0) * self.fps) + 1
                    rec = frame if frame.shape[1::-1] == self.rec_size else cv2.resize(frame, self.rec_size)
                    while self.rec_frames < due:
                        self.writer.write(rec)
                        self.rec_frames += 1
            self.latest = (frame, pos, dt)
            if not self.paint_pending:  # hlavni vlakno dostane vzdy jen posledni hotovy snimek
                self.paint_pending = True
                wx.CallAfter(self._present)
            next_t += 1 / self.fps
            wait = next_t - time.perf_counter()
            if wait < 0:
                next_t = time.perf_counter()
            else:
                self.stop.wait(wait)

    def _present(self):
        """Hlavni vlakno: zobrazi posledni snimek a aktualizuje casovou stopu a stavovy radek."""
        self.paint_pending = False
        if self.closing or self.latest is None:
            return
        frame, pos, dt = self.latest
        self.canvas.show(frame)
        if time.perf_counter() - self.seek_last > 0.3:  # behem tazeni posuvnik neprepisovat
            self.seek_slider.SetValue(int(pos / self.duration * 1000))
        self.time_label.SetLabel(f"{int(pos) // 60}:{int(pos) % 60:02d} / "
                                 f"{int(self.duration) // 60}:{int(self.duration) % 60:02d}")
        state = "▶" if self.playing else "⏸"
        rec = "  ● REC" if self.writer else ""
        self.dt_avg += 0.05 * (min(dt, 1.0) - self.dt_avg)
        bpm = f"  {self.vis.tempo:.0f} BPM" if self.vis.tempo else ""
        q = self.vis.scenes["julia"].used if self.vis.params["mode"] == "julia" else 1.0  # skutecne pocitana
        self.status.SetStatusText(f"{state} {self.name}{bpm}  {pos:6.1f} / {self.duration:.1f} s   "
                                  f"{1 / max(self.dt_avg, 1e-3):4.0f} fps  kvalita {q:.0%}{rec}")

    def follow_output_device(self):
        """Po zmene vychoziho vystupu (sluchatka, Bluetooth, AirPlay) restartuje pyo server
        na nove zarizeni a pokracuje v prehravani ze stejneho mista."""
        dev = default_output_id()
        if dev is None or dev == self.out_dev:
            return
        with self.state:
            pos, playing = self.position(), self.playing
            if self.player:
                self.player.stop()
            try:
                self.server.stop()
                self.server.shutdown()  # az po shutdown PortAudio znovu nacte seznam zarizeni
                self.server.setOutputDevice(pyo.pa_get_default_output())
                self.server.boot().start()
            except Exception as exc:  # zarizeni jeste neni pripravene -> zkusi se znovu za 0,5 s
                self.status.SetStatusText(f"Zvukový výstup nelze přepnout: {exc}")
                return
            self.out_dev = dev
            if playing:
                self.pos0, self.t0 = pos, time.perf_counter()
                self.player.play(pos)

    def on_close(self, e):
        self.closing = True
        self.out_timer.Stop()
        self.stop.set()
        self.thread.join(1.0)
        stop_pool()
        with self.state:
            if self.writer:
                self.writer.release()
            if self.player:
                self.player.stop()
        self.server.stop()
        self.server.shutdown()
        e.Skip()


def bring_to_front():
    """macOS: python spusteny z terminalu neni „aplikace“ z Finderu a jeho okno by zustalo za
    terminalem. Proto se aplikace aktivuje primo pres Cocoa: [NSApp activateIgnoringOtherApps:YES]."""
    if sys.platform != "darwin":
        return
    import ctypes
    import ctypes.util
    objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
    objc.objc_getClass.restype = objc.sel_registerName.restype = ctypes.c_void_p
    send = objc.objc_msgSend
    send.restype, send.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_void_p]
    nsapp = send(objc.objc_getClass(b"NSApplication"), objc.sel_registerName(b"sharedApplication"))
    send.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool]
    send(nsapp, objc.sel_registerName(b"activateIgnoringOtherApps:"), True)


def run(cfg, args, resolve):
    app = wx.App()
    MainFrame(cfg, args, resolve).Show()
    bring_to_front()
    app.MainLoop()
