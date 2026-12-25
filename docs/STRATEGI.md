# Strategi

Dokumen ini adalah aturan lengkap. Kode di `sal/core/` dan mesin pembanding di `research/` ditulis terpisah dari dokumen ini, dan keduanya harus menghasilkan trade yang sama persis.

## Istilah

- **R**: hasil dibagi risiko awal. Rugi penuh karena SL = −1R. Untung tiga kali jarak SL = +3R.
- **M15, H1**: candle 15 menit dan 1 jam.
- **ATR**: rata-rata panjang candle (14 candle, cara Wilder). Dipakai supaya jarak SL ikut ramai atau sepinya pasar.
- **Jam New York**: semua jam sesi mengikuti New York, karena di situlah pasar paling ramai. Jamnya di WIB bergeser satu jam dua kali setahun.

| Kejadian | New York | WIB, November–Maret | WIB, Maret–November |
|---|---|---|---|
| Hari trading baru, laporan dihitung sampai sini | 17.00 | 05.00 | 04.00 |
| Mesin B dan C mulai lagi | 18.30 | 06.30 | 05.30 |
| Sesi New York buka | 09.30 | 21.30 | 20.30 |
| Range pembukaan selesai, cek momentum pertama | 10.00 | 22.00 | 21.00 |
| Batas akhir tembus range | 13.00 | 01.00 | 00.00 |
| Cek momentum terakhir, mesin B dan C berhenti entry | 15.00 | 03.00 | 02.00 |
| Semua posisi ditutup | 15.59 | 03.59 | 02.59 |

Jam New York berikutnya maju pada 14 Maret 2027 dan mundur pada 7 November 2027. Bot mengurusnya sendiri.

## Aturan untuk semua mesin

1. Sinyal hanya dilihat saat candle M15 **selesai**. Order dikirim sekitar dua detik sesudahnya.
2. SL dikirim bersama order, jadi tidak pernah ada posisi tanpa SL.
3. Keluar hanya lewat dua cara: SL kena, atau jam 15.59 New York. Tidak ada TP, geser SL ke modal, trailing, atau tutup sebagian. Satu-satunya pengecualian adalah mesin D, yang memang tidak memakai uang.
4. Satu mesin hanya boleh punya satu posisi per simbol. Sinyal baru selama itu dilewati.
5. Tidak ada entry kalau jam tutup kurang dari 30 menit lagi.
6. Mesin B, C, dan D libur dari Jumat sore sampai Minggu sore New York, dan tidak entry antara 15.00 dan 18.30 New York. Mesin A hanya jalan Senin sampai Jumat.
7. Tidak ada martingale, averaging, grid, atau menambah lot setelah rugi.

- Di profil uang asli, sinyal yang sudah lolos semua aturan ditanyakan dulu ke [AI](AI.md). AI hanya bisa setuju atau menolak. SL, lot, dan jam tutup selalu dari aturan di halaman ini.

## Mesin A: sesi New York

Idenya: kalau pasar sudah memilih arah di awal sesi New York, arah itu sering berlanjut sampai sesi tutup.

Dua pemicu, masing-masing paling banyak sekali sehari:

- **Tembus range pembukaan.** Range adalah harga tertinggi dan terendah dari 09.30 sampai 10.00. Beli kalau M15 tutup di atas range, jual kalau tutup di bawahnya, sampai 13.00. SL di sisi range yang lain.
- **Momentum sesi.** Setiap jam bulat dan setengah jam dari 10.00 sampai 15.00, bandingkan gerak harga sejak 09.30 dengan rata-rata gerak pada jam yang sama di 14 sesi terakhir. Kalau lebih jauh dari biasanya, ikuti arahnya. SL di harga pembukaan 09.30.

Jarak SL dijaga di antara 1× ATR M15 dan 3× ATR H1.

## Mesin B: tembus SNR

Idenya: di sekitar level yang dilihat semua orang banyak SL dan order menumpuk. Kalau level itu benar-benar tembus, order-order itu mendorong harga lebih jauh.

Level yang dipakai:

- **Swing H1**: high yang lebih tinggi dari lima candle H1 sebelum dan sesudahnya, atau low yang lebih rendah. Berlaku 10 hari.
- **High dan low hari trading kemarin** (17.00 sampai 17.00 New York). Berlaku satu hari.
- Dua level sejenis yang jaraknya kurang dari 0,15× ATR H1 dihitung sebagai satu level.

Entry kalau M15 **tutup** melewati level lebih dari 0,10× ATR H1, padahal M15 sebelumnya belum. Tembus resistance berarti beli, tembus support berarti jual. Setelah ditembus, level itu tidak dipakai lagi.

SL diletakkan 0,25× ATR H1 di belakang level, dan tidak lebih dekat dari 1,5× ATR M15. Kalau jarak SL mencapai 3× ATR H1, sinyal dilewati karena harga sudah lari terlalu jauh.

## Mesin C: silang EMA (latihan)

Beli saat EMA9 memotong EMA21 ke atas di M15, jual saat memotong ke bawah. SL 2× ATR M15.

Mesin ini untung di 8 dari 9 tahun, tapi **rugi 12 bulan terakhir** (−10,9R). Karena itu di profil uang asli ia hanya dicatat, sedangkan di demo tetap jalan.

## Mesin D: retest SNR (dicatat saja)

Idenya: level yang sudah tembus sering didatangi sekali lagi dari sisi sebaliknya. Kalau harga ditolak di situ, ikuti arah tembusannya dan ambil untungnya cepat.

Levelnya sama dengan mesin B, tapi semuanya dilihat di M5:

1. M5 tutup melewati level lebih dari 0,10× ATR H1. Itu tembusannya.
2. Mulai candle kedua sesudahnya, paling lama satu hari, tunggu candle yang kembali ke level (paling jauh 0,10× ATR H1) tapi tutup lagi di sisi tembusan, di 40% ujung candle yang menjauhi level. Hanya kedatangan pertama yang dihitung.
3. Kalau sebelum itu M5 tutup lebih dari 0,30× ATR H1 di sisi yang salah, tembusannya dianggap gagal.
4. Sinyalnya hanya berlaku kalau pasar sedang datar, yaitu jarak EMA50 dan EMA200 di H1 kurang dari 1× ATR H1.

Jarak SL dihitung dari penutupan candle ke level, atau ke ekor candle kalau ekornya lebih jauh, ditambah 0,25× ATR M15. Paling sedikit 1,5× ATR M15, dan sinyalnya dilewati kalau mencapai 3× ATR H1. Hasilnya lalu **dikali dua**. Untung diambil di **0,5R**. Jam tutup, hari libur, dan jeda entry sama dengan mesin B.

Mesin ini tidak bisa mengirim order. Tiap pagi bot menghitung dari harga M1 broker apa yang akan terjadi, dan hasilnya masuk ke kolom hitungan di laporan. Trade-nya sedikit, sekitar 1,5 seminggu dan bisa kosong berminggu-minggu saat pasar sedang tren. Buktinya di [RISET.md bagian 11](RISET.md#11-snr-saja-dan-klaim-cepat), syarat naik ke uang asli di [PLAN.md bagian 9](PLAN.md#9-tahap).

## Ukuran lot dan rem

Lot dihitung supaya satu SL merugikan **0,35%** dari ekuitas. Kalau lot minimum broker (0,01) masih kebesaran, lot itu tetap boleh dipakai selama risikonya paling banyak 1,5× target. Lebih dari itu, sinyal dilewati.

| Rem | Demo | Uang asli | Akibatnya |
|---|---|---|---|
| Risiko per trade | 0,35% | 0,35% | menentukan lot |
| Risiko semua posisi terbuka | 3% | 1,5% | sinyal baru dilewati |
| Jumlah posisi | 6 | 3 | sinyal baru dilewati |
| Rugi harian | 2,5% | 1,5% | tidak ada posisi baru sampai hari trading berikutnya |
| Drawdown dari puncak | 15% | 15% | berhenti sampai kamu menekan Lanjut |
| Spread | 8% dari jarak SL | 8% | sinyal itu dilewati |
| Terlambat | 120 detik | 120 detik | sinyal itu dilewati, tidak dikejar |

Setoran dan penarikan tidak dihitung sebagai untung atau rugi.

## Contoh nyata, November 2026

Harga BTC dari Binance, spread 1,36 per 10.000 harga. Uang dihitung untuk lot 0,01 di akun cent, yaitu 0,01 USC per gerak $1.

| Waktu WIB | Mesin | Yang terjadi | SL | Hasil |
|---|---|---|---|---|
| Rab 4 Nov 14.15 | B | Beli di 78.145,97 setelah menembus resistance 78.063,30 | 77.690,24 | tutup 03.59 di 80.159,36: **+4,42R**, 20,1 USC ≈ Rp3.300 |
| Rab 18 Nov 22.00 | A | Jual di 63.672,45. Sejak 21.30 turun 0,51%, biasanya 0,47% | 64.007,80 | tutup 03.59 di 62.562,90: **+3,31R**, 11,1 USC ≈ Rp1.800 |
| Kam 5 Nov 12.15 | C | Jual di 80.485,27 setelah EMA9 memotong ke bawah | 80.882,85 | tutup 03.59 di 76.168,32: **+10,86R** |
| Sel 3 Nov 19.30 | B | Beli di 77.409,14 setelah menembus 77.314,01, lalu harga balik | 77.142,22 | SL kena 21.02: **−1,01R**, −2,7 USC ≈ −Rp445 |

Contoh keempat adalah yang paling sering terjadi. Hanya sekitar **satu dari tiga** trade yang untung.

## Kenapa tidak ada TP

Trade yang sama diuji dengan cara keluar yang berbeda (BTC, mesin A dan B, 2018–2026):

| Cara keluar | Menang | Rata-rata per trade | Saat biaya dinaikkan |
|---|---|---|---|
| **SL atau 15.59 New York** | 34% | **+0,195R** | **+0,140R** |
| TP 1R | 51% | +0,027R | −0,005R |
| TP 2R | 40% | +0,050R | +0,017R |
| TP 5R | 35% | +0,134R | +0,083R |
| Geser SL ke modal di 1R | 25% | +0,152R | +0,114R |
| Trailing 1× jarak SL | 38% | +0,042R | +0,006R |

TP membuat bot lebih sering menang, tapi keuntungannya habis. Satu persen trade terbaik menghasilkan 74% dari seluruh keuntungan, jadi memotong trade besar sama dengan membuang hasilnya. Alasan yang sama membuat bot tidak boleh sering mati: melewatkan satu trade besar sangat mahal.

Alasan itu juga berlaku untuk scalping. Entry yang sama, kalau ditutup sesudah 30 menit, tinggal menghasilkan +0,017R per trade. Uji lengkapnya di [RISET.md bagian 10](RISET.md#10-scalping).

## Mengubah aturan

`tests/test_backtest.py` gagal kalau satu saja trade berubah. Itu disengaja. Aturan hanya boleh diganti lewat proses di [PLAN.md bagian 11](PLAN.md#11-aturan-mengubah-strategi).
