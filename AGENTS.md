# AGENTS.md — Proyek Tugas Besar Komputasi Numerik (*Box This Lap*)

Dokumen ini menjadi panduan kerja utama bagi AI coding agent dan pengembang pada workspace Tugas Besar mata kuliah **25TI3101 — Komputasi Numerik (Praktikum)**, D-4 Teknik Informatika, JTK POLBAN.

For any game-development task, load the `router` skill first and follow the skill it points to.

---

## 1. Identitas & Acuan Proyek

- **Judul Game:** *Box This Lap* (Simulasi Strategi Pit Formula 1 2D *top-down*, 15 lap)
- **Pengembang:** Mario Julius Christianto — NIM `241524014` — Kelas `3A-TI4` (Individu, 2 modul)
- **Modul Terpilih:**
  - **Modul 6:** Turunan numerik — **Beda tengah** (*Central Difference*)
  - **Modul 8:** Interpolasi — **Interpolasi polinomial Lagrange**
- **Sumber Kebenaran Utama:** `PROPOSAL_TUGAS_BESAR_APEX_PIT_WALL_241524014.docx`
- **Referensi Arsitektur (Read-Only):** `kepler-x-bab8-starter/`, `kepler-x-bab9-starter/`, `Materi/`, `Proposal_GMBTD_3_Mahasiswa.pdf`, `TEMPLATE_PROPOSAL_TUGAS_BESAR_KOMPUTASI_NUMERIK.docx`. **Jangan mengubah atau menghapus berkas referensi tersebut.**

---

## 2. Lingkungan Pengembangan & Target Perangkat

- **Sistem Operasi & Shell:** Windows (PowerShell 5.1 — gunakan `;` dan cek `$LASTEXITCODE`, jangan gunakan operator bash `&&` atau utilitas POSIX).
- **Stack:** Python `3.13`, `pygame` `2.6.1`, `pytest` `8.4.2`, dan pustaka standar `math`.
- **Target Hardware:** Intel Core i3-4030U (1,9 GHz), RAM 12 GB (tanpa GPU diskret).
  - Rancang visual 2D ringan (primitif Pygame / sprite sederhana, target stabil 60 FPS, tanpa efek berat atau 3D).

---

## 3. Arsitektur Folder Proyek (`ApexPitwall/`)

Ikuti pemisahan tanggung jawab (*separation of concerns*) seperti referensi *Kepler-X*:

```text
ApexPitwall/
├── main.py                # Entry point aplikasi Pygame
├── config.py              # Seluruh konstanta desain (kompon, mesin, tabel kalibrasi, UI)
├── requirements.txt       # pygame==2.6.1, pytest==8.4.2
├── solvers/
│   ├── __init__.py
│   └── numerik.py         # Fungsi numerik murni (TANPA import pygame / numpy / scipy)
├── engine/
│   ├── __init__.py
│   ├── simulator.py       # Logika balapan 15 lap, stint, pit stop, AI rival, Mode Numerik/Santai (TANPA pygame)
│   ├── game_loop.py       # State machine, input pemain, kontrol kecepatan animasi 1x/4x
│   └── renderer.py        # Visual lintasan 2D top-down, mobil F1, HUD pit wall, grafik telemetri
└── tests/
    └── test_numerik.py    # Uji unit Modul 6, Modul 8, Konfigurasi A vs B, dan Uji Integrasi 15 lap
```

**Aturan pemisahan keras:**
- `solvers/numerik.py` dan `engine/simulator.py` **tidak boleh** mengimpor `pygame` agar seluruh suite `pytest` berjalan cepat dan *headless*.
- Implementasi numerik di `solvers/numerik.py` **wajib** memakai operasi aritmetika eksplisit & pustaka standar `math` (dilarang memakai fungsi kotak hitam seperti `scipy.interpolate`, `numpy.polyfit`, atau turunan otomatis).

---

## 4. Kontrak Model Numerik & Aturan Game (Wajib Sinkron dengan Proposal)

### A. Konstanta Desain (`config.py`)

| Parameter | Nilai | Satuan |
| :--- | :--- | :--- |
| Jumlah lap balapan | `15` | lap |
| Faktor kompon $c_k$ | `Soft = 3.0`, `Medium = 2.0`, `Hard = 1.4` | %/lap |
| Waktu lap dasar $T_{\text{dasar}}$ | `Soft = 80.0`, `Medium = 80.8`, `Hard = 81.6` | detik (s) |
| Pengali mode mesin $m_e$ | `Eco = 0.85`, `Normal = 1.00`, `Push = 1.25` | tak berdimensi |
| Koreksi waktu mesin $\Delta t_{\text{mesin}}$ | `Eco = +0.7`, `Normal = 0.0`, `Push = -0.6` | detik (s) |
| Langkah beda tengah standar $h$ | `0.5` | lap |
| Rentang batas masukan $r$ ke Modul 8 | `[2.0, 14.0]` | %/lap |
| Tabel kalibrasi ban $(r_i, \Delta t_i)$ | `(2.0, 0.10)`, `(6.0, 0.55)`, `(10.0, 1.60)`, `(14.0, 3.55)` | (%/lap, s) |
| Biaya *pit stop* normal | `20.0` | detik (s) |
| Ambang & penalti pecah ban (*puncture*) | $W(u) \ge 100{,}0\%$ → penalti `25.0` (dan *pit* darurat reset $u$) | %, detik (s) |

### B. Kontrak Fungsi di `solvers/numerik.py`

1. **`keausan(u: float, c_k: float, m_e: float) -> float`**
   - Menghitung keausan ban kumulatif (%):
     $$W(u) = c_k \cdot m_e \cdot (u + 0{,}012\,u^3)$$
2. **`laju_keausan(u: float, c_k: float, m_e: float, h: float = 0.5) -> float`** *(Modul 6 — Beda tengah)*
   - Validasi `h > 0` dan seluruh masukan berhingga (`math.isfinite`).
   - Menghitung laju keausan sesaat (%/lap):
     $$r \approx \frac{W(u + h) - W(u - h)}{2h}$$
3. **`penalti_lagrange(r: float, titik_kalibrasi: Sequence[tuple[float, float]] = ...) -> float`** *(Modul 8 — Interpolasi Polinomial Lagrange)*
   - Validasi seluruh $r_i$ saling berbeda (penyebut tak nol) dan hasil berhingga.
   - Membatasi (atau menerima) nilai $r \in [2{,}0;\; 14{,}0]$ di lapisan simulasi, lalu menghitung:
     $$\Delta t(r) = \sum_{i=0}^{3} \Delta t_i \prod_{\substack{j=0 \\ j \neq i}}^{3} \frac{r - r_j}{r_i - r_j}$$
4. **Perhitungan Waktu Lap (`engine/simulator.py`):**
   - **Mode Numerik (`Numerik / 2 modul`):** $T_{\text{lap}} = T_{\text{dasar}} + \Delta t_{\text{mesin}} + \Delta t(\text{clamp}(r, 2, 14))$.
   - **Mode Santai:** $\Delta t = 0{,}0\text{ s}$ (pembanding tanpa penalti keausan ban).
   - Hasil tiap lap **dikunci** begitu lap selesai. Kecepatan animasi (`1×` / `4×`) **hanya** mengubah laju render, tidak boleh mengubah hasil numerik.
   - Syarat menang: total waktu finis lebih cepat dari rival AI **dan** menggunakan minimal 2 kompon ban berbeda.

---

## 5. Acuan Pengujian & Kriteria Lulus (`tests/test_numerik.py`)

Seluruh angka berikut adalah acuan wajib yang harus teruji oleh `pytest`:

1. **Verifikasi Modul 6 (Soft $c_k = 3{,}0$, Normal $m_e = 1{,}0$, $u = 8\text{ lap}$):**
   - Turunan eksak: $W'(8) = 9{,}912\text{ \%/lap}$.
   - Konfigurasi A ($h = 2{,}0\text{ lap}$): $r = 10{,}056\text{ \%/lap}$ (galat absolut $= 0{,}144\text{ \%/lap}$).
   - Konfigurasi B ($h = 0{,}5\text{ lap}$): $r = 9{,}921\text{ \%/lap}$ (galat absolut $= 0{,}009\text{ \%/lap} \le 0{,}01\text{ \%/lap}$).
   - Rasio penyusutan galat A terhadap B tepat **$16\times$** (bukti orde $O(h^2)$).
2. **Verifikasi Modul 8 (tabel 4 titik kalibrasi tetap):**
   - Konfigurasi A ($r = 4{,}0\text{ \%/lap}$): $\Delta t = 0{,}26875\text{ s}$ (selisih dari manual $\le 10^{-10}\text{ s}$).
   - Konfigurasi B ($r = 12{,}0\text{ \%/lap}$): $\Delta t = 2{,}44375\text{ s}$ (selisih dari manual $\le 10^{-10}\text{ s}$).
   - Nilai di keempat titik simpul `(2, 6, 10, 14)` tepat sama dengan `(0.10, 0.55, 1.60, 3.55)`.
3. **Uji Integrasi — Sirkuit Nusantara (15 Lap, mode Normal, $h = 0{,}5\text{ lap}$):**
   - Strategi 1-stop (`Soft 6 lap` → `Pit 20,0 s` → `Medium 9 lap`) Mode Numerik:
     - Stint 1 selesai: keausan `25,78%`, $r = 6{,}90\text{ \%/lap}$, durasi `482,24 s`.
     - Stint 2 selesai: keausan `35,50%`, $r = 7{,}84\text{ \%/lap}$, durasi `730,42 s`.
     - Total finis: **`1232,66 s`** (0 pecah ban).
   - Mode Santai (strategi 1-stop sama): **`1227,20 s`** (selisih `5,46 s`).
   - Rival AI (`Hard 15 lap`, 0-stop, Mode Numerik): **`1234,97 s`** (keausan akhir `77,70%`) → pemain menang `2,31 s`.
   - Strategi nekat (`Soft 15 lap`, 0-stop, Mode Numerik): **`1243,40 s`** (1× pecah ban).

---

## 6. Perintah Kerja & Kebiasaan Wajib Agent

Jalankan dari direktori proyek `ApexPitwall/` di PowerShell:

```powershell
# Menjalankan seluruh uji unit & uji integrasi
python -m pytest -q

# Menjalankan game
python main.py
```

**Checklist sebelum menganggap perubahan selesai:**
- [ ] Seluruh tes di `tests/test_numerik.py` lulus (`python -m pytest -q`).
- [ ] Tidak ada import `pygame` di `solvers/` maupun `engine/simulator.py`.
- [ ] Perubahan konstanta atau rumus apa pun harus disepakati dulu dengan pengguna agar tetap 100% sinkron dengan `PROPOSAL_TUGAS_BESAR_APEX_PIT_WALL_241524014.docx`.
- [ ] Teks UI, label HUD, dan docstring menggunakan Bahasa Indonesia yang jelas dengan istilah balap F1 standar (*Soft, Medium, Hard, Eco, Normal, Push, Pit Stop, Lap*).
