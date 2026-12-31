"""Game loop, state machine (PRE_RACE / RACING / PAUSED / POST_RACE), dan input handler."""

from __future__ import annotations

import pygame

import config
from config import GameState
from engine.renderer import GameRenderer
from engine.simulator import RaceSimulator
from engine.track import CircuitTrack


class GameApp:
    """Pengelola utama siklus event -> update -> render pada Pygame."""

    def __init__(
        self,
        screen: pygame.Surface,
        *,
        mode_numerik: bool = True,
        autostart: bool = False,
        fast_mode: bool = False,
        initial_post_tab: int = 0,
        rival_preset: str = "conservative",
        initial_screen: str = "menu",
    ) -> None:
        self.screen = screen
        self.clock = pygame.time.Clock()
        self.mode_numerik = bool(mode_numerik)
        self.fast_mode = bool(fast_mode)
        self.rival_preset = rival_preset
        self.running = True
        self._default_post_tab = 1 if initial_post_tab == 1 else 0
        self.post_race_tab: int = self._default_post_tab
        self.selected_lap_idx: int = 0
        self.show_lagrange_chart: bool = True

        self.track = CircuitTrack(config.LAYOUT["track_panel"])
        self.renderer = GameRenderer(screen, self.track)
        self.sim = RaceSimulator(
            mode_numerik=self.mode_numerik,
            h=config.DEFAULT_H,
            rival_preset=self.rival_preset,
        )

        self._state_stack: list[GameState] = [GameState.MAIN_MENU]
        self._toast_message: str = ""
        self._toast_timer: float = 0.0
        self._is_dummy_driver: bool = pygame.display.get_driver() == "dummy"

        if autostart:
            self._set_state(GameState.RACING)
        elif initial_screen == "prerace":
            self._set_state(GameState.PRE_RACE)
        elif initial_screen == "about":
            self._state_stack = [GameState.MAIN_MENU, GameState.ABOUT]

    @property
    def state(self) -> GameState:
        """Mengembalikan state teratas pada stack."""
        return self._state_stack[-1]

    def _set_state(self, new_state: GameState) -> None:
        self._state_stack = [new_state]

    def _push_state(self, overlay_state: GameState) -> None:
        if self.state != overlay_state:
            self._state_stack.append(overlay_state)

    def _pop_state(self) -> None:
        if len(self._state_stack) > 1:
            self._state_stack.pop()

    def _show_toast(self, message: str, duration: float = 2.5) -> None:
        self._toast_message = message
        self._toast_timer = duration

    def reset_race(self, *, mode_numerik: bool | None = None) -> None:
        """Mengulang balapan dari awal (PRE_RACE) sambil menjaga preferensi kecepatan."""
        if mode_numerik is not None:
            self.mode_numerik = bool(mode_numerik)
        self.sim = RaceSimulator(
            mode_numerik=self.mode_numerik,
            h=config.DEFAULT_H,
            rival_preset=self.rival_preset,
        )
        self.renderer.reset_fx()
        self.post_race_tab = 0
        self.selected_lap_idx = 0
        self._set_state(GameState.PRE_RACE)
        mode_label = "Numerik (2 Modul)" if self.mode_numerik else "Mode Santai"
        self._show_toast(f"Balapan direset • {mode_label}", duration=2.0)

    # ------------------------------------------------------------------
    # Eksekusi Aksi (Dipanggil dari Keyboard maupun Klik Tombol HUD)
    # ------------------------------------------------------------------
    def _dispatch_action(self, action_id: str) -> None:
        if action_id == "quit_game":
            self.running = False
            return

        if action_id == "menu_start":
            if self.state == GameState.MAIN_MENU:
                self._set_state(GameState.PRE_RACE)
            return

        if action_id == "menu_about":
            if self.state == GameState.MAIN_MENU:
                self._push_state(GameState.ABOUT)
            return

        if action_id == "menu_back":
            if self.state == GameState.ABOUT:
                self._pop_state()
            return

        if action_id == "start_race":
            if self.state == GameState.PRE_RACE:
                self._set_state(GameState.RACING)
                self._show_toast("Lampu padam — Balapan dimulai!", duration=1.8)
            return

        if action_id == "resume_race":
            if self.state == GameState.PAUSED:
                self._pop_state()
            return

        if action_id == "restart_race":
            self.reset_race()
            return

        if action_id == "switch_mode_restart":
            self.reset_race(mode_numerik=not self.mode_numerik)
            return

        if action_id == "post_tab_summary":
            self.post_race_tab = 0
            return

        if action_id == "post_tab_math":
            self.post_race_tab = 1
            return

        if action_id.startswith("select_lap_"):
            idx = int(action_id.removeprefix("select_lap_"))
            if 0 <= idx < len(self.sim.player.history):
                self.selected_lap_idx = idx
            return

        if action_id == "toggle_pause":
            if self.state == GameState.PRE_RACE:
                self._dispatch_action("start_race")
            elif self.state == GameState.RACING:
                self._push_state(GameState.PAUSED)
            elif self.state == GameState.PAUSED:
                self._pop_state()
            elif self.state == GameState.POST_RACE:
                self.reset_race()
            return

        if action_id == "toggle_speed":
            self.fast_mode = not self.fast_mode
            self._show_toast(
                "Kecepatan animasi: 4x (hasil numerik tetap identik)"
                if self.fast_mode
                else "Kecepatan animasi: 1x",
                duration=1.8,
            )
            return

        if action_id == "toggle_chart":
            self.show_lagrange_chart = not self.show_lagrange_chart
            return

        if action_id == "toggle_mode":
            if self.state == GameState.PRE_RACE:
                self.mode_numerik = not self.mode_numerik
                self.sim.set_mode_numerik(self.mode_numerik)
                lbl = "Numerik (2 Modul)" if self.mode_numerik else "Mode Santai"
                self._show_toast(f"Mode aktif: {lbl}", duration=1.8)
            elif self.state == GameState.POST_RACE:
                self.reset_race(mode_numerik=not self.mode_numerik)
            else:
                self._show_toast("Ganti mode hanya tersedia sebelum start atau saat restart [R].")
            return

        if action_id.startswith("engine_"):
            mode_map = {
                "engine_eco": "Eco",
                "engine_normal": "Normal",
                "engine_push": "Push",
            }
            chosen = mode_map.get(action_id)
            if chosen and self.state in (GameState.PRE_RACE, GameState.RACING):
                if self.sim.set_player_engine_mode(chosen):
                    self._show_toast(f"Mode mesin: {chosen}", duration=1.4)
                else:
                    self._show_toast("Sedang di pit box — ubah mesin setelah keluar pit.", duration=1.6)
            return

        if action_id.startswith("compound_"):
            comp_map = {
                "compound_soft": "Soft",
                "compound_medium": "Medium",
                "compound_hard": "Hard",
            }
            chosen = comp_map.get(action_id)
            if not chosen:
                return
            if self.state == GameState.PRE_RACE:
                self.sim.set_player_starting_compound(chosen)
                # Otomatis pilihkan kompon kedua berbeda agar siap untuk pit stop pertama
                if self.sim.player.next_compound == chosen:
                    for kandidat in config.COMPOUND_ORDER:
                        if kandidat != chosen:
                            self.sim.set_player_next_compound(kandidat)
                            break
                self._show_toast(f"Kompon start: {chosen}", duration=1.4)
            elif self.state == GameState.RACING:
                self.sim.set_player_next_compound(chosen)
                self._show_toast(f"Kompon pit berikutnya: {chosen}", duration=1.4)
            return

        if action_id.startswith("rival_"):
            preset = action_id.removeprefix("rival_")
            preset_labels = {
                "conservative": "Konservatif (Hard 15 lap, 0-Stop)",
                "balanced": "Seimbang (Med 8 -> Pit -> Soft 7)",
                "aggressive": "Agresif (Soft 5 Push -> Pit -> Med 10)",
            }
            if preset in preset_labels and self.state == GameState.PRE_RACE:
                self.rival_preset = preset
                self.sim.set_rival_preset(preset)
                self._show_toast(f"Rival AI: {preset_labels[preset]}", duration=1.8)
            return

        if action_id == "toggle_pit":
            if self.state == GameState.RACING:
                aktif = self.sim.toggle_player_pit()
                if aktif:
                    self._show_toast(
                        f"BOX THIS LAP! Ganti ke {self.sim.player.next_compound} (+20.0 s)",
                        duration=2.0,
                    )
                elif self.sim.player.in_pit_timer > 0.0:
                    self._show_toast("Sedang di pit box — tidak bisa dibatalkan.", duration=1.6)
                elif self.sim.player.current_lap >= self.sim.total_laps:
                    self._show_toast("Lap terakhir — pit stop tidak tersedia.", duration=1.6)
                else:
                    self._show_toast("Pit stop dibatalkan — tetap di lintasan.", duration=1.6)

    # ------------------------------------------------------------------
    # Input Event Handler (Keyboard + Mouse)
    # ------------------------------------------------------------------
    def handle_events(self) -> None:
        """Menguras seluruh antrean event Pygame setiap frame agar jendela responsif."""
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
                return

            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                action_id = self.renderer.hit_test(event.pos)
                if action_id:
                    self._dispatch_action(action_id)
                continue

            if event.type == pygame.KEYDOWN:
                self._handle_keydown(event.key)

    def _handle_keydown(self, key: int) -> None:
        if self.state == GameState.MAIN_MENU:
            if key == pygame.K_ESCAPE:
                self.running = False
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                self._dispatch_action("menu_start")
            elif key == pygame.K_a:
                self._dispatch_action("menu_about")
            return

        if self.state == GameState.ABOUT:
            if key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                self._dispatch_action("menu_back")
            return

        if key == pygame.K_ESCAPE:
            if self.state == GameState.RACING:
                self._push_state(GameState.PAUSED)
            elif self.state == GameState.PRE_RACE:
                self._set_state(GameState.MAIN_MENU)
            else:
                self.running = False
            return

        if key == pygame.K_SPACE:
            self._dispatch_action("toggle_pause")
        elif key == pygame.K_r:
            self._dispatch_action("restart_race")
        elif key == pygame.K_f:
            self._dispatch_action("toggle_speed")
        elif key == pygame.K_m:
            self._dispatch_action("toggle_mode")
        elif key == pygame.K_1:
            self._dispatch_action("engine_eco")
        elif key == pygame.K_2:
            self._dispatch_action("engine_normal")
        elif key == pygame.K_3:
            self._dispatch_action("engine_push")
        elif key == pygame.K_q:
            self._dispatch_action("compound_soft")
        elif key == pygame.K_w:
            self._dispatch_action("compound_medium")
        elif key == pygame.K_e:
            self._dispatch_action("compound_hard")
        elif key == pygame.K_b:
            self._dispatch_action("toggle_pit")
        elif key == pygame.K_g:
            self._dispatch_action("toggle_chart")
        elif key == pygame.K_v and self.state == GameState.PRE_RACE:
            order = ("conservative", "balanced", "aggressive")
            next_idx = (order.index(self.rival_preset) + 1) % len(order)
            self._dispatch_action(f"rival_{order[next_idx]}")
        elif key == pygame.K_TAB and self.state == GameState.POST_RACE:
            self.post_race_tab = 1 - self.post_race_tab
        elif key == pygame.K_UP and self.state == GameState.POST_RACE and self.post_race_tab == 1:
            self.selected_lap_idx = max(0, self.selected_lap_idx - 1)
        elif key == pygame.K_DOWN and self.state == GameState.POST_RACE and self.post_race_tab == 1:
            max_idx = max(0, len(self.sim.player.history) - 1)
            self.selected_lap_idx = min(max_idx, self.selected_lap_idx + 1)

    # ------------------------------------------------------------------
    # Update & Main Loop
    # ------------------------------------------------------------------
    def update(self, dt: float) -> None:
        """Memperbarui timer toast dan memajukan simulasi bila sedang RACING."""
        if self._toast_timer > 0.0:
            self._toast_timer = max(0.0, self._toast_timer - dt)
            if self._toast_timer == 0.0:
                self._toast_message = ""

        if self.state == GameState.RACING:
            prev_punctures = self.sim.player.punctures
            speed_mult = config.FAST_SPEED_MULT if self.fast_mode else 1.0
            sim_dt = dt * config.BASE_SIM_SPEED * speed_mult
            self.sim.step(sim_dt)

            if self.sim.player.punctures > prev_punctures:
                self._show_toast(
                    f"PECAH BAN! Pit darurat +{config.PUNCTURE_PENALTY:.1f} s!",
                    duration=3.0,
                )

            if self.sim.is_finished:
                self.post_race_tab = self._default_post_tab
                self.selected_lap_idx = 0
                self._set_state(GameState.POST_RACE)

        self.renderer.update_fx(dt, self.sim, self.state)

    def run(self, *, max_frames: int = 0, screenshot_path: str | None = None) -> int:
        """Menjalankan loop utama Pygame hingga keluar atau mencapai max_frames."""
        frames = 0
        while self.running:
            if self._is_dummy_driver and max_frames > 0:
                dt = 1.0 / config.FPS
                fps = float(config.FPS)
            else:
                dt = min(self.clock.tick(config.FPS) / 1000.0, config.MAX_FRAME_DT)
                fps = self.clock.get_fps() or float(config.FPS)

            self.handle_events()
            self.update(dt)

            mouse_pos = pygame.mouse.get_pos()
            self.renderer.render(
                self.sim,
                self.state,
                fast_mode=self.fast_mode,
                mouse_pos=mouse_pos,
                fps=fps,
                status_toast=self._toast_message,
                post_race_tab=self.post_race_tab,
                selected_lap_idx=self.selected_lap_idx,
                show_lagrange_chart=self.show_lagrange_chart,
            )
            pygame.display.flip()

            frames += 1
            if max_frames > 0 and frames >= max_frames:
                if screenshot_path:
                    pygame.image.save(self.screen, screenshot_path)
                self.running = False

        return frames
