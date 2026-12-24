# sal-trading

[![tes](https://github.com/mrshlaf/sal-trading/actions/workflows/ci.yml/badge.svg)](https://github.com/mrshlaf/sal-trading/actions/workflows/ci.yml)

Bot trading MetaTrader 5 yang ditulis dari nol. Strateginya: **tembus SNR** digabung **momentum sesi New York** di Bitcoin.
Semua aturan diuji pada data 2018 sampai 2026, dan bot ini harus lulus di akun demo dulu sebelum boleh memakai uang asli.

**Status 24 Desember 2026:** kode dan tes selesai, dan Telegram sudah diuji dengan bot sungguhan. Belum pernah tersambung ke terminal MT5 asli. Profil uang asli masih terkunci.

| Mesin | Kapan entry | Profil demo | Profil uang asli |
|---|---|---|---|
| **A** Sesi New York | harga keluar dari range 30 menit pertama, atau bergerak lebih jauh dari biasanya sejak 09.30 New York | BTC, ETH | BTC |
| **B** Tembus SNR | M15 tutup menembus support atau resistance | BTC, ETH | BTC |
| **C** Silang EMA | EMA9 memotong EMA21 di M15 | BTC, ETH | hanya dicatat |

SL selalu terpasang di server broker. Semua posisi ditutup paling lambat 15.59 New York, yaitu 02.59 atau 03.59 WIB.

## Mulai di Windows

1. Pasang [Python](https://www.python.org/downloads/) 3.11 atau lebih baru, dan MT5 dari Exness.
2. Buka MT5, login ke akun **demo**, nyalakan tombol **Algo Trading**.
3. Klik dua kali `install.bat`.
4. Hubungkan Telegram: `.venv\Scripts\sal telegram`
5. Periksa semuanya: `.venv\Scripts\sal check`
6. Klik dua kali `start.bat`.

Panduan lengkap, termasuk cara membuat akun demo dan memasang di VPS, ada di [docs/OPERASI.md](docs/OPERASI.md).

## Perintah

| Di Telegram | Di terminal | Gunanya |
|---|---|---|
| 📊 Status | `sal status` | saldo, hasil hari ini, drawdown, keadaan bot |
| 📌 Posisi | | posisi terbuka, dengan tombol tutup |
| 💰 Profit Harian | `sal report` | hasil 7 hari terakhir |
| 🧾 Laporan Terakhir | `sal report --day 2026-12-23` | laporan satu hari trading |
| 📈 Kinerja | `sal report --week`, `--month` | minggu ini dan bulan ini |
| 🔎 Kenapa Belum Entry? | | apa yang sedang ditunggu tiap mesin |
| 🧯 Log Error | | error terakhir, dengan tombol bersihkan |
| 📁 Kirim CSV | `sal export` | semua catatan untuk Excel |
| ⏸ Jeda, ▶️ Lanjut | `sal pause`, `sal resume` | berhenti atau mulai lagi buka posisi |
| ⛔ Tutup Semua | `sal close`, `sal panic` | tutup posisi. `panic` tetap jalan walau bot mati |

Tanpa diminta, bot mengirim laporan harian jam 06.00 WIB, rekap mingguan dan bulanan, kabar setiap posisi dibuka dan ditutup, dan peringatan kalau ada yang rusak atau hasilnya sudah di luar batas wajar.

Perintah terminal lain: `sal census` (tabel biaya spread), `sal dashboard` (halaman pantau), `sal download`, `sal backtest`, `sal rehearse`.

## Isi repo

```
config/        pengaturan profil demo, live, dan pantau (hanya membaca)
sal/core/      aturan strategi, ukuran lot, rem akun (tanpa ketergantungan apa pun)
sal/broker/    sambungan MT5, dan broker tiruan untuk tes
sal/runtime/   bot, jurnal, log, perintah
sal/notify/    Telegram dan semua kalimat bot
sal/backtest/  uji aturan pada data lama
sal/dashboard/ halaman pantau
research/      mesin pembanding, hasil riset, data emas (golden)
tests/         tes, termasuk gladi resik bot penuh memakai harga asli
deploy/        file untuk VPS Ubuntu
```

## Dokumen

- [PLAN.md](docs/PLAN.md): keputusan, target yang masuk akal, risiko, dan tahap sampai uang asli
- [STRATEGI.md](docs/STRATEGI.md): aturan persis tiap mesin, dengan contoh
- [RISET.md](docs/RISET.md): bukti, yang gagal, dan batas riset ini
- [OPERASI.md](docs/OPERASI.md): pasang, jalankan, dan perbaiki

## Yang perlu diingat

Ini proyek pribadi, bukan saran keuangan. Tidak ada jaminan untung: hasil di sini berasal dari data lama, dan sekitar tiga dari sepuluh bulan berakhir rugi.
Jangan pernah mengirim file `.env.*` atau token ke siapa pun. File itu tidak ikut ke GitHub.
