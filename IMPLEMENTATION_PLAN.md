# Implementation Plan — *Box This Lap*

Dokumen ini adalah rencana implementasi teknis untuk membangun game **Box This Lap** (Simulasi Strategi Pit Formula 1 2D, 15 lap) pada folder proyek `ApexPitwall/`. Seluruh konstanta, rumus, dan acuan pengujian disinkronkan 100% dengan `PROPOSAL_TUGAS_BESAR_APEX_PIT_WALL_241524014.docx` dan `AGENTS.md`.

---

## 1. Ringkasan Teknis & Batasan Arsitektur

- **Stack:** Python `3.13`, `pygame` `2.6.1` (legacy pygame — **jangan** gunakan API khusus `pygame-ce` seperti `FRect`/`get_frect()`, gunakan `pygame.Vector2` untuk posisi *sub-pixel*), `pytest` `8.4.2`, dan pustaka standar `math`.
- **Target Hardware:** Windows, Intel Core i3-4030U (1,9 GHz), RAM 12 GB.
  - Visual 2D ringan berbasis primitif Pygame, target stabil 60 FPS.
  - Gunakan cache surface teks (`font.render` hanya dipanggil saat teks berubah) agar beban CPU tetap rendah.
  - Clamp delta time setiap frame: `dt = min(clock.tick(60) / 1000.0, 0.05)`.
- **Pemisahan Keras (*Separation of Concerns*):**
  - `solvers/numerik.py` dan `engine/simulator.py` **dilarang mengimpor `pygame`** agar seluruh uji unit dan uji integrasi berjalan cepat dan *headless*.
  - `solvers/numerik.py` **wajib** memakai aritmetika eksplisit & `math` saja (tanpa `numpy`/`scipy`).
- **Konsistensi Waktu Simulasi:**
  - Hasil numerik tiap lap **dikunci** saat lap diselesaikan dan hanya bergantung pada parameter balapan, bukan frame rate.
  - Pengaturan kecepatan animasi (`1×` atau `4×`) hanya menskalakan laju waktu simulasi per detik nyata (mis. `1× = 10 s sim / s nyata` → ~8 detik nyata per lap; `4× = 40 s sim / s nyata` → ~2 detik nyata per lap) sehingga total balapan 15 lap nyaman dimainkan (~30 s pada `4×`, ~2 menit pada `1×`) tanpa mengubah angka numerik apa pun.

---

## 2. Struktur Direktori Target (`ApexPitwall/`)

```text
ApexPitwall/
├── AGENTS.md                  # Panduan & kontrak proyek (sudah ada)
├── IMPLEMENTATION_PLAN.md     # Dokumen rencana ini
├── README.md                  # Cara instalasi, kontrol, dan perintah uji
├── requirements.txt           # pygame==2.6.1, pytest==8.4.2
├── config.py                  # Konstanta fisika/numerik, kompon, mesin, warna, layout UI
├── main.py                    # Entry point + argumen CLI headless (--frames, --shot, --mode)
├── solvers/
│   ├── __init__.py
│   └── numerik.py             # Modul 6 (keausan, laju_keausan) & Modul 8 (penalti_lagrange)
├── engine/
│   ├── __init__.py
│   ├── simulator.py           # State balapan 15 lap, stint, pit stop, puncture, AI rival, Mode Numerik/Santai
│   ├── track.py               # Geometri lintasan 2D Sirkuit Nusantara + jalur pit lane (Vector2 spline/polyline)
│   ├── game_loop.py           # State stack (PRE_RACE, RACING, PAUSED, POST_RACE) & input handler
│   └── renderer.py            # Render lintasan 2D, mobil F1, HUD pit wall, grafik telemetri, TextCache
├── scripts/
│   └── run_experiments.py     # Runner tabel Konfigurasi A vs B (M6, M8) & Uji Integrasi untuk laporan
└── tests/
    ├── test_numerik.py        # Uji unit Modul 6, Modul 8, validasi edge case, & A vs B
    ├── test_simulator.py      # Uji integrasi 15 lap (Sirkuit Nusantara), aturan 2 kompon, & independensi 1x/4x
    └── test_headless_ui.py    # Smoke test loop Pygame dengan SDL_VIDEODRIVER=dummy
```

---

## 3. Desain Layar, HUD, & Kontrol (`1280 × 720`)

Mengikuti kaidah *Game UI/UX* (kontras teks $\ge 4{,}5{:}1$, ukuran teks terbaca $\ge 16\text{–}18\text{ px}$, kode warna kompon selalu disertai label `S`/`M`/`H` dan ikon peringatan *tire cliff*):

```text
+----------------------------------------------------------------------------------+
| [Mode: Numerik / 2 modul (M)] [Speed: 1x / 4x (F)]   LAP 6 / 15   GAP: -0.84 s  |
+---------------------------------------------------+------------------------------+
|                                                   |  PIT WALL — TELEMETRI LIVE   |
|                                                   |  Kompon Aktif : [S] SOFT     |
|           SIRKUIT NUSANTARA (2D Top-Down)         |  Umur Ban (u) : 6 lap        |
|                                                   |  Keausan W(u) : [===---] 26% |
|      [Mobil Pemain - Cyan]    [Rival AI - Red]    |  Laju r (M6)  : 6.90 %/lap   |
|               ____---------____                   |  Penalti (M8) : +0.72 s/lap  |
|             /                   \                 |  Waktu Lap    : 80.72 s      |
|            |    [START/FINISH]   |                |  Total Waktu  : 482.24 s     |
|             \___[ PIT LANE ]____/                 +------------------------------+
|                                                   |  KONTROL STRATEGI            |
|                                                   |  Mesin : [1 Eco][2 Norm][3 P]|
|                                                   |  Pit Berikutnya: [Q S][W M][E H]|
|                                                   |  [ B ] BOX THIS LAP (+20.0s) |
|                                                   +------------------------------+
|  [Mini Grafik: Waktu Lap & Keausan W(u) per Lap]  |  RIWAYAT LAP (Terkunci)      |
|  (Kurva real-time + batas Tire Cliff 100%)        |  L4 S 80.31s | L5 S 80.49s  |
+---------------------------------------------------+------------------------------+
```

**Kontrol Pemain (Mouse Klik + Shortcut Keyboard):**
- `M` — Ganti mode **Numerik / 2 modul** ↔ **Mode Santai** (aktif sebelum start atau saat restart agar perbandingan adil, dengan indikator jelas di sudut kiri atas)
- `1` / `2` / `3` — Pilih mode mesin **Eco** / **Normal** / **Push**
- `Q` / `W` / `E` — Pilih kompon ban untuk start atau *pit stop* berikutnya (**Soft** / **Medium** / **Hard**)
- `B` — Jadwalkan / batalkan **BOX THIS LAP** (*pit stop* di akhir lap berjalan, biaya `+20,0 s`)
- `F` — Toggle kecepatan animasi **1×** ↔ **4×**
- `Space` — Mulai balapan / Pause / Resume
- `R` — Ulangi balapan dari awal (`PRE_RACE`)
- `Esc` — Keluar / kembali ke menu

---

## 4. Rencana Implementasi Bertahap

### Fase 1 — Pondasi Proyek & Konstanta (`config.py`, `requirements.txt`)
**Tujuan:** Menyiapkan paket proyek dan mengunci seluruh parameter numerik serta desain UI di satu sumber tunggal.

1. Buat `requirements.txt` berisi `pygame==2.6.1` dan `pytest==8.4.2`.
2. Buat `config.py` berisi:
   - Konstanta balapan: `TOTAL_LAPS = 15`, `PIT_STOP_TIME = 20.0`, `PUNCTURE_THRESHOLD = 100.0`, `PUNCTURE_PENALTY = 25.0`, `MIN_COMPOUNDS_REQUIRED = 2`.
   - Konstanta Modul 6: `CUBIC_WEAR_COEFF = 0.012`, `DEFAULT_H = 0.5`, `COMPOUNDS` (`Soft`: $c_k=3.0, T_{\text{dasar}}=80.0$; `Medium`: $c_k=2.0, T_{\text{dasar}}=80.8$; `Hard`: $c_k=1.4, T_{\text{dasar}}=81.6$), `ENGINE_MODES` (`Eco`: $m_e=0.85, \Delta t=+0.7$; `Normal`: $m_e=1.00, \Delta t=0.0$; `Push`: $m_e=1.25, \Delta t=-0.6$).
   - Konstanta Modul 8: `RATE_CLAMP_BOUNDS = (2.0, 14.0)`, `CALIBRATION_POINTS = ((2.0, 0.10), (6.0, 0.55), (10.0, 1.60), (14.0, 3.55))`.
   - Konstanta UI & Simulasi: `WINDOW_SIZE = (1280, 720)`, `FPS = 60`, `BASE_SIM_SPEED = 10.0`, `FAST_SPEED_MULT = 4.0`, palet warna kontras tinggi (gelap aspal/pit wall + warna kompon Soft merah `#FF3B5C`, Medium kuning `#FFB703`, Hard putih `#E4F0FF`).
3. Buat paket kosong `solvers/__init__.py` dan `engine/__init__.py`.

**Kriteria Selesai Fase 1:** `python -c "import config; print(config.TOTAL_LAPS, config.CALIBRATION_POINTS)"` berjalan tanpa error.

---

### Fase 2 — Solver Numerik Murni (`solvers/numerik.py`) & Uji Unit (`tests/test_numerik.py`)
**Tujuan:** Mengimplementasikan kedua metode numerik secara eksplisit dan memverifikasi akurasinya terhadap nilai eksak serta hitungan manual proposal.

1. Implementasikan di `solvers/numerik.py` (hanya `import math` dan `collections.abc.Sequence`):
   - `keausan(u: float, c_k: float, m_e: float) -> float`
     - Validasi seluruh argumen berhingga (`math.isfinite`) dan `c_k > 0`, `m_e > 0`.
     - Rumus: `c_k * m_e * (u + 0.012 * (u ** 3))`.
   - `laju_keausan(u: float, c_k: float, m_e: float, h: float = 0.5) -> float`
     - Validasi `h > 0` dan seluruh argumen berhingga.
     - Rumus beda tengah: `(keausan(u + h, c_k, m_e) - keausan(u - h, c_k, m_e)) / (2.0 * h)`.
   - `penalti_lagrange(r: float, titik_kalibrasi: Sequence[tuple[float, float]] = CALIBRATION_POINTS) -> float`
     - Validasi minimal 2 titik, seluruh $r_i$ saling berbeda (penyebut $\ne 0$), dan seluruh nilai berhingga.
     - Evaluasi basis $L_i(r) = \prod_{j \ne i} \frac{r - r_j}{r_i - r_j}$ lalu jumlahkan $\sum \Delta t_i \cdot L_i(r)$ menggunakan `math.fsum`.
   - Helper `clamp_laju(r: float, batas: tuple[float, float] = (2.0, 14.0)) -> float`.
2. Implementasikan `tests/test_numerik.py`:
   - Uji Modul 6: $W(6) = 25{,}776\%$, $W(10) = 66{,}0\%$, turunan eksak $W'(8) = 9{,}912$, Konfig A ($h = 2{,}0 \to 10{,}056$, galat $0{,}144$), Konfig B ($h = 0{,}5 \to 9{,}921$, galat $0{,}009 \le 0{,}01$), dan rasio galat A/B $= 16{,}0$ (`pytest.approx`).
   - Uji Modul 8: 4 titik simpul exact `(0.10, 0.55, 1.60, 3.55)`, Konfig A ($r = 4{,}0 \to 0{,}26875\text{ s}$, galat $\le 10^{-10}$), Konfig B ($r = 12{,}0 \to 2{,}44375\text{ s}$, galat $\le 10^{-10}$).
   - Uji validasi error: `h <= 0`, `r_i` duplikat, `NaN`/`inf` harus memicu `ValueError`.

**Kriteria Selesai Fase 2:** `python -m pytest -q tests/test_numerik.py` lulus 100% tanpa mengimpor `pygame`.

---

### Fase 3 — Simulator Balapan *Headless* (`engine/simulator.py`) & Uji Integrasi (`tests/test_simulator.py`)
**Tujuan:** Membangun mesin logika balapan 15 lap yang 100% deterministik, *headless*, dan mengunci hasil setiap lap secara konsisten.

1. Struktur data di `engine/simulator.py`:
   - `LapRecord` (frozen dataclass): `lap`, `compound`, `engine_mode`, `tire_age`, `wear_pct`, `wear_rate`, `penalty_s`, `lap_time_s`, `pit_s`, `puncture`, `cumulative_time_s`.
   - `CarState`: `name`, `compound`, `next_compound`, `engine_mode`, `tire_age`, `wear_pct`, `current_lap`, `lap_progress` ($0 \to 1$), `current_lap_target_time`, `in_pit_timer`, `pit_requested`, `used_compounds: set[str]`, `punctures`, `total_time_s`, `finished`, `history: list[LapRecord]`.
   - `RaceSimulator`:
     - Mendukung `mode_numerik: bool = True` (`Numerik / 2 modul` vs `Mode Santai`), `h: float = 0.5`.
     - **Evaluasi per lap (terkunci):** fungsi `compute_lap_outcome(...)` menghitung keausan $W(u)$, mendeteksi *puncture* ($W(u) \ge 100\% \Rightarrow$ penalti `+25,0 s`, reset $u = 1$ dengan ban baru), menghitung $r$ (Modul 6) & $\Delta t$ (Modul 8, atau `0,0` saat Mode Santai), lalu menghitung $T_{\text{lap}}$ dan menambahkan `+20,0 s` bila *pit stop* dijadwalkan di akhir lap.
     - **Update kontinu untuk animasi (`step(sim_dt)`):** memajukan `lap_progress` mobil pemain dan rival AI secara proporsional terhadap `current_lap_target_time` sehingga posisi visual di lintasan 2D 100% mencerminkan kecepatan lap aktual; saat `lap_progress >= 1.0`, lap dikunci ke `history` dan lap berikutnya dimulai.
     - **Fungsi simulasi cepat *batch* (`simulate_plan(plan, mode_numerik, h)`):** untuk uji integrasi dan skrip eksperimen.
     - **Rival AI:** Default strategi `Hard 15 lap (0-stop)` (`1234,97 s` pada Mode Numerik) dengan opsi *preset* rival untuk *replayability*.
     - **Aturan Menang/Gagal (`evaluate_result()`):** Menang jika `player.total_time_s < rival.total_time_s` **dan** `len(player.used_compounds) >= 2`; gagal jika waktu lebih lambat atau melanggar aturan minimal 2 kompon.
2. Implementasikan `tests/test_simulator.py`:
   - Verifikasi **Uji Integrasi Sirkuit Nusantara (15 Lap, Normal, $h=0{,}5$)**:
     - `Soft 6 + Pit 20s + Medium 9` Mode Numerik = `1232,66 s` (±0,01 s), stint 1 `482,24 s` (`25,78%`, `6,90 %/lap`), stint 2 `730,42 s` (`35,50%`, `7,84 %/lap`), 0 pecah ban, **Menang** vs Rival `Hard 15` (`1234,97 s`, selisih `2,31 s`).
     - Mode Santai strategi sama = `1227,20 s` (selisih `5,46 s`).
     - `Soft 15` (0-stop) = `1243,40 s` dengan `1` pecah ban, **Kalah**.
     - `Soft 7 + Soft 8` (hanya 1 kompon) → melanggar aturan 2 kompon (**Gagal** meskipun waktu lebih cepat).
   - Verifikasi **Independensi Kecepatan Animasi**: hasil `step()` dengan kecepatan `1×` dan `4×` menghasilkan `total_time_s` dan `history` yang identik.

**Kriteria Selesai Fase 3:** `python -m pytest -q tests/test_numerik.py tests/test_simulator.py` lulus 100%.

---

### Fase 4 — Visual 2D, Game Loop Pygame, & Headless Smoke Test (`engine/track.py`, `engine/renderer.py`, `engine/game_loop.py`, `main.py`)
**Tujuan:** Membangun pengalaman bermain yang responsif, informatif, dan ringan pada i3-4030U.

1. **`engine/track.py`:**
   - Mendefinisikan *Sirkuit Nusantara* sebagai lintasan tertutup 2D dengan serangkaian *waypoints* halus (Catmull-Rom spline ter-precompute saat startup menjadi ~300 segmen tetap → biaya per frame $O(1)$!).
   - Menyediakan `sample_position_and_heading(progress: float) -> tuple[Vector2, float]` untuk memposisikan dan memutar mobil F1 mulus di lintasan, plus jalur pintas *pit lane* di dekat garis start/finish.
2. **`engine/renderer.py`:**
   - Kelas `TextCache` (kamus `(font_id, text, color) -> Surface`) untuk menghindari `font.render` berulang tiap frame.
   - Pre-render lapisan lintasan statis (latar sirkuit, aspal, *kerb* merah-putih, garis start/finish, *pit lane*) ke satu `pygame.Surface.convert()` sekali saat inisialisasi → menggambar trek tiap frame cukup 1 `blit()`!
   - Menggambar mobil F1 top-down (bodi + sayap depan/belakang + indikator kompon) untuk Pemain & Rival AI, bar keausan dengan zona bahaya *tire cliff* ($\ge 75\%$), tombol interaktif HUD dengan status hover/aktif, mini grafik telemetri lap-time & keausan, serta overlay `PRE_RACE`, `PAUSED`, dan `POST_RACE` (ringkasan hasil, status aturan 2 kompon, perbandingan waktu vs rival, dan tombol `R` ulangi).
3. **`engine/game_loop.py` & `main.py`:**
   - State stack / FSM bersih: `PRE_RACE` → `RACING` ↔ `PAUSED` → `POST_RACE`.
   - Drain `pygame.event.get()` di semua state; tangani klik tombol HUD maupun shortcut keyboard (`M`, `1/2/3`, `Q/W/E`, `B`, `F`, `Space`, `R`, `Esc`).
   - Dukung argumen CLI pada `main.py`:
     - `--frames N` — jalankan tepat `N` frame lalu keluar bersih.
     - `--shot path.png` — simpan frame terakhir ke PNG untuk verifikasi visual otomatis.
     - `--mode numerik|santai` — mulai langsung pada mode tertentu.
     - `--autostart` — langsung masuk state `RACING` (berguna untuk *smoke test* & tangkapan layar balapan).
4. **`tests/test_headless_ui.py`:**
   - Uji `main.py` dengan `SDL_VIDEODRIVER=dummy` dan `SDL_AUDIODRIVER=dummy` selama `--frames 90 --autostart --shot ...`, memastikan tidak ada exception, file PNG terbentuk berukuran `1280 × 720`, dan `solvers/numerik.py` tidak pernah mengimpor `pygame`.

**Kriteria Selesai Fase 4:**
- `python -m pytest -q` seluruh suite lulus.
- Tangkapan layar *headless* pada state `PRE_RACE`, `RACING`, dan `POST_RACE` terbaca jelas, tidak ada teks terpotong/tumpang tindih.

---

### Fase 5 — Skrip Eksperimen A vs B, Playtest, & Dokumentasi (`scripts/run_experiments.py`, `README.md`)
**Tujuan:** Memastikan seluruh data eksperimen untuk laporan akhir dapat direproduksi dalam satu perintah dan game sudah diuji langsung.

1. Buat `scripts/run_experiments.py` yang mencetak tabel rapi ke terminal (dan opsional ekspor CSV/Markdown):
   - Tabel Hasil Konfigurasi A vs B untuk **Modul 6** ($h = 2{,}0$ vs $0{,}5\text{ lap}$, acuan eksak $9{,}912$, galat absolut, rasio $16\times$).
   - Tabel Hasil Konfigurasi A vs B untuk **Modul 8** ($r = 4{,}0$ vs $12{,}0\text{ \%/lap}$, acuan manual, galat absolut).
   - Tabel **Uji Integrasi 15 Lap** membandingkan `Soft 6 + Med 9 (Numerik)`, `Soft 6 + Med 9 (Santai)`, `Hard 15 (Rival AI)`, dan `Soft 15 (0-stop, pecah ban)`.
2. Buat `README.md` di `ApexPitwall/` berisi cara menjalankan game, daftar kontrol, perintah `pytest`, dan perintah `run_experiments.py`.
3. *Playtest* & pemolesan akhir:
   - Jalankan game interaktif secara normal (`python main.py`), uji semua tombol mouse & keyboard, uji skenario menang (1-stop Soft+Medium), kalah waktu, pelanggaran aturan 1 kompon, pecah ban, dan peralihan *Mode Numerik* ↔ *Mode Santai*.
   - Pantau FPS pada Intel i3-4030U (target $\ge 55\text{–}60\text{ FPS}$ stabil).

---

## 5. Perintah Verifikasi & Definition of Done (PowerShell)

Jalankan dari direktori `ApexPitwall/`:

```powershell
# 1. Verifikasi seluruh uji unit, uji integrasi, dan smoke test headless
python -m pytest -q

# 2. Reproduksi tabel eksperimen Konfigurasi A vs B dan Uji Integrasi
python scripts/run_experiments.py

# 3. Smoke test render screenshot headless (tanpa membuka jendela)
$env:SDL_VIDEODRIVER="dummy"; $env:SDL_AUDIODRIVER="dummy"; python main.py --autostart --frames 90 --shot preview_race.png

# 4. Jalankan game secara interaktif
python main.py
```

**Definition of Done (DoD):**
- [ ] `solvers/numerik.py` dan `engine/simulator.py` 100% bebas `pygame` dan bebas pustaka numerik kotak hitam.
- [ ] Seluruh kasus uji di `tests/test_numerik.py`, `tests/test_simulator.py`, dan `tests/test_headless_ui.py` lulus (`python -m pytest -q`).
- [ ] Seluruh angka keluaran `scripts/run_experiments.py` cocok persis dengan `PROPOSAL_TUGAS_BESAR_APEX_PIT_WALL_241524014.docx`.
- [ ] Game berjalan mulus di `1280 × 720` dengan kontrol mouse & keyboard responsif, pengalih **Mode Numerik / Mode Santai** berfungsi, dan hasil lap terkunci identik pada kecepatan `1×` maupun `4×`.
