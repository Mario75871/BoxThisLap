# Box This Lap

Simulasi strategi pit Formula 1 2D *top-down* (15 lap, **Sirkuit Nusantara**) untuk Tugas Besar mata kuliah **25TI3101 — Komputasi Numerik (Praktikum)**, D-4 Teknik Informatika, JTK POLBAN.

Metode numerik yang diimplementasikan secara eksplisit di `solvers/numerik.py` (murni `math`, tanpa `numpy`/`scipy`):
- **Modul 6 — Beda Tengah (*Central Difference*):** menghitung laju keausan ban sesaat $r \approx (W(u+h) - W(u-h)) / (2h)$.
- **Modul 8 — Interpolasi Polinomial Lagrange:** mengonversi laju keausan $r \in [2, 14]\text{ \%/lap}$ menjadi penalti waktu lap $\Delta t(r)$.

## Instalasi

Membutuhkan Python 3.13+ dengan dependensi di `requirements.txt`:

```powershell
pip install -r requirements.txt
```

## Cara Menjalankan

Jalankan dari direktori proyek (`BoxThisLap/`):

```powershell
# Menjalankan game secara interaktif (1280 x 720)
python main.py

# Menjalankan seluruh uji unit, uji integrasi, dan smoke test headless
python -m pytest -q

# Mencetak tabel eksperimen Konfigurasi A vs B (Modul 6 & 8) dan Uji Integrasi 15 Lap
python scripts/run_experiments.py

# Smoke test render screenshot headless (tanpa membuka jendela)
$env:SDL_VIDEODRIVER="dummy"; $env:SDL_AUDIODRIVER="dummy"; python main.py --autostart --frames 90 --shot preview_race.png
```

## Kontrol Pemain (Keyboard & Klik Tombol HUD)

| Tombol | Fungsi |
| :--- | :--- |
| `Space` | Mulai balapan / Pause / Resume |
| `M` | Ganti **Mode Numerik (2 Modul)** ↔ **Mode Santai** *(sebelum start / saat restart)* |
| `1` / `2` / `3` | Pilih mode mesin **Eco** / **Normal** / **Push** |
| `Q` / `W` / `E` | Pilih kompon **Soft (S)** / **Medium (M)** / **Hard (H)** *(start atau pit berikutnya)* |
| `B` | Jadwalkan / batalkan **BOX THIS LAP** (`+20,0 s`) di akhir lap berjalan |
| `F` | Toggle kecepatan animasi `1×` ↔ `4×` *(tidak mengubah angka numerik)* |
| `R` | Ulangi balapan dari awal (`PRE_RACE`) |
| `Esc` | Pause saat balapan / keluar dari menu |

## Aturan Menang

Selesaikan 15 lap lebih cepat dari Rival AI (`Hard 15 lap`, 0-stop) **dan** gunakan minimal **2 kompon ban berbeda** tanpa membiarkan ban mencapai *tire cliff* pecah ban ($W(u) \ge 100\%$, penalti darurat `+25,0 s`).
