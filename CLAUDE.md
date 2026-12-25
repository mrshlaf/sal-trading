# Aturan untuk agen AI di repo ini

- Bot ini bisa mengirim order uang asli. Jangan menjalankan `sal run`, `sal panic`, atau `sal close`, dan jangan mengubah `armed` atau `LIVE_CONFIRM`, tanpa permintaan eksplisit dari pemilik repo.
- Jangan pernah membaca, mencetak, atau meng-commit isi `.env.*`. Repo ini public.
- Aturan trading hanya berubah lewat proses di `docs/PLAN.md` bagian 11. Kalau tes golden gagal, kodenya yang salah, bukan datanya.
- Mesin D di `sal/core/retest.py` hanya dicatat. Jangan memberinya jalan ke order tanpa keputusan pemilik dan syarat di `docs/PLAN.md` bagian 9.
- `sal/core/` tidak boleh mengimpor bagian lain dari repo. Backtest, gladi resik, dan bot asli harus terus memakai mesin sinyal yang sama.
- Jawaban `None` dari MT5 adalah kegagalan, bukan daftar kosong. Order yang nasibnya tidak jelas dicari, tidak dikirim ulang.
- Waktu di dalam kode adalah detik UTC. New York hanya untuk jam sesi, Jakarta hanya untuk tampilan.
- AI di `sal/runtime/advisor.py` hanya boleh setuju atau menolak. Jangan biarkan ia mengubah SL, lot, atau jam tutup, dan jangan kirim nomor akun, saldo, atau lot ke sana.
- Halaman pantau di `sal/dashboard/` hanya membaca. Jangan menambah tombol yang mengubah bot, dan jangan menulis alamat VPS di repo ini.
- Pemeriksa server di `sal/server_check.py` juga hanya membaca. Menghidupkan ulang adalah tugas systemd dan `deploy/watchdog.sh`.
- Setiap perubahan yang terasa oleh pengguna dicatat di `docs/PERUBAHAN.md`.
- Teks untuk pengguna ditulis dalam bahasa Indonesia dan dikumpulkan di `sal/notify/cards.py`. Komentar kode dalam bahasa Inggris.

Sebelum commit:

```
.venv\Scripts\ruff check .
.venv\Scripts\ruff format --check .
.venv\Scripts\python -X utf8 -m pytest
```

Kalau `sal/core/` atau `sal/backtest/` berubah, jalankan juga `python research/check_parity.py BTC` dan `ETH`.
