# sal-trading

[![tes](https://github.com/mrshlaf/sal-trading/actions/workflows/ci.yml/badge.svg)](https://github.com/mrshlaf/sal-trading/actions/workflows/ci.yml)

Bot trading MetaTrader 5 yang ditulis dari nol. Strateginya: **tembus SNR** digabung **momentum sesi New York** di Bitcoin.
Semua aturan diuji pada data 2018 sampai 2026, dan bot ini harus lulus di akun demo dulu sebelum boleh memakai uang asli.

**Status 25 Desember 2026:** kode dan tes selesai, dan bot berjalan di VPS sejak 24 Desember. Tahap demo di PLAN.md dilewati atas keputusan pemilik, jadi eksekusi dan slip order asli masih dalam pembuktian dengan modal kecil. Di repo ini profil uang asli tetap terkunci.

| Mesin | Kapan entry | Profil demo | Profil uang asli |
|---|---|---|---|
| **A** Sesi New York | harga keluar dari range 30 menit pertama, atau bergerak lebih jauh dari biasanya sejak 09.30 New York | BTC, ETH | BTC |
| **B** Tembus SNR | M15 tutup menembus support atau resistance | BTC, ETH | BTC |
| **C** Silang EMA | EMA9 memotong EMA21 di M15 | BTC, ETH | hanya dicatat |
| **D** Retest SNR | harga balik ke level yang sudah tembus, lalu ditolak | hanya dicatat | hanya dicatat |

Di profil uang asli, setiap sinyal yang lolos aturan juga ditanyakan ke [AI](docs/AI.md) sebelum order dikirim. AI hanya bisa setuju atau menolak.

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
| 📊 Status Akun | `sal status` | saldo, sisa kuota rugi, drawdown, keadaan bot |
| 🔍 Scan Pasar | | harga, spread, SNR terdekat, dan yang ditunggu tiap mesin |
| 📋 Posisi Aktif, 🧠 Cek Posisi | | posisi terbuka dengan tombol tutup, dan rinciannya |
| 🎯 Matriks Multi-TF | | arah tren M15, H1, H4. Untuk dibaca saja |
| 💰 Rekap Hari Ini | | win rate, profit factor, sisa kuota |
| 💵 Daily Profit | `sal report` | hasil 7 hari terakhir |
| 📑 Laporan Hari Ini | `sal report --day 2026-12-23` | laporan satu hari trading, dengan CSV |
| 🏆 Kinerja | `sal report --week`, `--month` | minggu ini dan bulan ini |
| 🔎 Cek Kenapa Ga Entry | | apa yang sedang ditunggu, dan nasib sinyal hari ini |
| 📈 Audit CSV | `sal export` | semua catatan untuk Excel |
| ⚠️ Log Error, 🧹 Bersihkan Log | | error terakhir, dan arsipkan |
| 🛑 Kunci Darurat | `sal close`, `sal panic` | tutup posisi dan kunci entry. `panic` tetap jalan walau bot mati |
| 🟢 Buka Kunci, 🔄 Reset Risk | `sal resume` | buka entry lagi, atau hitung ulang rem risiko dari nol |
| `/jeda` | `sal pause` | kunci entry saja, posisi tetap dijaga |

Tanpa diminta, bot mengirim laporan harian jam 06.00 WIB, kabar malam jam 22.45, rekap mingguan dan bulanan, kabar setiap posisi dibuka dan ditutup, alasan kalau ada sinyal yang batal, dan peringatan kalau ada yang rusak atau hasilnya sudah di luar batas wajar. Di VPS, [pemeriksa terpisah](docs/OPERASI.md#pantauan-server) juga menjaga servernya.

Perintah terminal lain: `sal census` (tabel biaya spread), `sal dashboard` ([halaman pantau](docs/OPERASI.md#7-halaman-pantau), bisa juga dari HP), `sal server-check` (keadaan VPS), `sal download`, `sal backtest`, `sal rehearse`.

## Isi repo

```
config/        pengaturan profil simulasi, demo, dan live
sal/core/      aturan strategi, ukuran lot, rem akun (tanpa ketergantungan apa pun)
sal/broker/    sambungan MT5, simulasi, dan broker tiruan untuk tes
sal/runtime/   bot, jurnal, log, perintah, verifikasi AI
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
- [AI.md](docs/AI.md): verifikasi AI, biayanya, dan cara menilai apakah ia membantu
- [OPERASI.md](docs/OPERASI.md): pasang, jalankan, dan perbaiki
- [PERUBAHAN.md](docs/PERUBAHAN.md): semua perubahan, dari yang terbaru

## Yang perlu diingat

Ini proyek pribadi, bukan saran keuangan. Tidak ada jaminan untung: hasil di sini berasal dari data lama, dan sekitar tiga dari sepuluh bulan berakhir rugi.
Jangan pernah mengirim file `.env.*` atau token ke siapa pun. File itu tidak ikut ke GitHub.
