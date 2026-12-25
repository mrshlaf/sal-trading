# research/

Bukti di balik strategi. Penjelasannya ada di [docs/RISET.md](../docs/RISET.md). Bot tidak memakai apa pun dari folder ini.

| File | Isinya |
|---|---|
| `reference_engine.py` | aturan strategi yang ditulis kedua kalinya, terpisah dari `sal/`. Dipakai sebagai pembanding |
| `check_parity.py` | membandingkan mesin bot dengan pembanding selama 9 tahun, trade demi trade. Pembanding mesin D adalah `snr_claim.py` |
| `money.py` | tabel modal, simulasi 12 bulan, dan garis berhenti. Hanya butuh folder `golden/` |
| `harian.py` | sebaran untung dan rugi per hari, minggu, dan bulan untuk modal dan risiko tertentu |
| `scalping.py` | uji ide scalping 5 sampai 60 menit, dengan syarat lulus yang ditulis sebelum hasilnya dilihat |
| `holding.py` | hasil entry bot sendiri kalau ditutup sesudah 15 menit sampai 8 jam |
| `snr_claim.py` | uji ide "SNR saja, klaim cepat": pantulan, konfirmasi, dan retest, dengan syarat lulus yang ditulis sebelum hasilnya dilihat |
| `ai_check.py` | menanyakan sinyal lama ke AI dan membandingkan jawabannya dengan hasil menurut aturan. Memakai saldo NusaGate |
| `golden/` | semua trade hasil mesin pembanding, 9.811 di BTC dan 9.755 di ETH |
| `results/` | tabel hasil yang dikutip di dokumen |
| `archive.zip` | 81 skrip riset asli, apa adanya. Disimpan sebagai catatan dan tidak dirawat. Lokasi datanya perlu disesuaikan kalau mau dijalankan |

Isi `results/`:

| File | Isinya |
|---|---|
| `gaya_BTC.csv`, `gaya_ETH.csv` | SNR tembus, retest, pantulan, indikator, dan sesi, dengan dan tanpa filter tren |
| `cara_keluar_btc.csv` | trade yang sama dengan TP, geser SL, dan trailing |
| `ringkasan_btc.csv` | ukuran lengkap tiap mesin dan gabungannya |
| `bulanan_AB.csv`, `bulanan_ABC.csv` | hasil per bulan pada risiko 0,35% |
| `akun_kecil_*.csv` | hasil menurut modal, dengan lot minimum 0,01 |
| `skenario_12bulan_*.csv` | 3.000 tahun acak untuk beberapa tingkat risiko |
| `harian_821_0.5.csv`, `harian_821_1.csv` | hasil `harian.py` untuk modal 821 USC, dengan risiko 0,5% dan 1% |
| `scalping_*.csv` | semua kombinasi scalping di BTC, ETH, emas, dan Nasdaq. Gerak dan biaya per 10.000 harga |
| `lama_pegang.csv` | hasil `holding.py` |
| `snr_klaim_BTC.csv` | semua 1.134 kombinasi `snr_claim.py` |
| `snr_klaim_koin_lain.csv` | ide aslinya dan kombinasi yang lulus, di sembilan koin lain sebelum biaya |
| `snr_klaim_buku.csv` | hasil per tahun dibanding mesin A dan B |
| `ai_check_awal.csv` | jawaban AI untuk 30 sinyal, sebelum datanya diperbaiki |
| `ai_check_ulang.csv` | sembilan sinyal yang tadinya ditolak, sesudah diperbaiki |
| `batas_wajar_*.csv` | seburuk apa hasil bisa jadi hanya karena sial |

Golden dibuat ulang dengan:

```
python research/reference_engine.py OUT.csv BTC 1.358 data/minutes/BTCUSDT-*.parquet
```
