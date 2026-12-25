# Perubahan

Yang terbaru di atas. Semua tanggal WIB.

## 25 Desember 2026: mesin D, retest SNR, dicatat saja

- **Baru:** mesin D. Kalau level SNR sudah tembus, harga balik ke situ, lalu ditolak, ia ikut arah tembusannya dan mengambil untung di 0,5R. Aturannya di [STRATEGI.md](STRATEGI.md#mesin-d-retest-snr-dicatat-saja).
- **Tidak memakai uang.** Tiap pagi bot menghitung hasilnya dari harga broker, dan angkanya muncul di kolom hitungan laporan harian. Config menolak `D = "trade"`, dan bot tidak punya jalan untuk mengirim order mesin ini.
- **Dari mana asalnya:** ide "fokus SNR, masuk saat harga mau balik, klaim cepat" diuji dalam 1.134 versi. Versi aslinya rugi, satu versi yang mirip lulus. Hasilnya di [RISET.md bagian 11](RISET.md#11-snr-saja-dan-klaim-cepat).
- Kalau hitungan mesin D gagal, laporan tentang uang asli tetap dikirim.
- **Skrip baru:** `research/snr_claim.py`.
- Aturan mesin A, B, dan C, SL, lot, dan jam tutup tidak berubah.

## 25 Desember 2026: pantauan pindah ke VPS

- **Baru:** 🩺 pantauan server. Tiap 10 menit VPS memeriksa bot, semua layanan, halaman pantau dan sertifikatnya, disk, memori, jam, dan cadangan jurnal, lalu mengabari kalau ada yang rusak atau sudah beres. Tidak butuh komputer di rumah. Cara pasang di [OPERASI.md](OPERASI.md#pantauan-server).
- **Baru:** 🌙 Kabar malam, hari kerja jam 22.45 WIB: entry hari ini, yang sedang ditunggu, sisa batas rugi, dan keadaan server. Diatur dengan `evening` di bagian `[reports]`, `""` untuk mematikan.
- **Baru:** ⏭️ pesan dengan alasannya kalau ada sinyal yang tidak jadi entry, misalnya karena spread melebar atau bot sedang mati.
- **Laporan harian** sekarang memuat setiap trade: jam, hasil, sempat untung berapa, dan selip SL. Kalau harinya buruk, tertulis seberapa sering hari seburuk itu muncul di data lama.
- **Selip SL** diukur di kartu tutup dan di laporan.
- **Perintah baru:** `sal server-check`.
- Aturan mesin A, B, dan C, SL, lot, dan jam tutup tidak berubah.

## 25 Desember 2026: riset scalping

- 592 cara scalping 5 sampai 60 menit diuji di BTC, ETH, emas, dan Nasdaq. Tidak ada yang lulus, jadi strateginya tidak berubah. Hasilnya di [RISET.md bagian 10](RISET.md#10-scalping).
- **Skrip baru:** `research/scalping.py` dan `research/holding.py`.

## 24 Desember 2026: halaman pantau dari HP

- **Baru:** halaman pantau bisa dibuka dari luar lewat HTTPS dan sandi. Cara pasang di [OPERASI.md bagian 7](OPERASI.md#7-halaman-pantau).
- **Isi baru:** hasil dalam rupiah, untung rugi posisi yang masih terbuka, yang sedang ditunggu bot, jawaban AI di setiap sinyal, biaya AI hari ini, dan persen menang. Tampilannya disesuaikan untuk layar HP.
- **Keamanan:** sandi acak, lima kali salah harus menunggu 15 menit, dan sesi 30 hari. Layanannya tidak bisa membaca file rahasia dan tidak punya jalan untuk mengirim order.
- **Perintah baru:** `sal web-password`, dan `sal dashboard --login`.
- **Bot:** `heartbeat.json` sekarang berisi hasil hari ini, untung rugi mengambang, dan yang sedang ditunggu. Aturan trading tidak berubah.
- Di VPS pemilik, halaman bot lama sudah ditutup.

## 24 Desember 2026: risiko 1% di pemasangan pemilik

- Atas permintaan pemilik: risiko per trade 0,5% → **1%**, batas rugi harian 1,5% → **5%**, total risiko terbuka 1,5% → **3%**. Rem drawdown tetap 15%.
- Diatur di `config/live.local.toml` di VPS. Bawaan di repo tetap 0,35% dan 1,5%.
- Akibatnya: untung dan rugi kira-kira dua kali lipat, dan rem drawdown jauh lebih sering tersentuh. Angkanya di [PLAN.md](PLAN.md#sehari-bisa-untung-atau-rugi-berapa).
- `research/harian.py` bisa menghitung batas harian dan total risiko yang lain.

## 24 Desember 2026: perkiraan harian dan tes gangguan

- **Dokumen:** [berapa untung dan rugi dalam sehari](PLAN.md#sehari-bisa-untung-atau-rugi-berapa), dihitung dengan `research/harian.py`.
- **Tes baru:** bot mati, koneksi putus, dijeda, spread melebar, dan SL hilang selagi menunggu AI, juga beberapa hari penuh jawaban AI campur aduk ditambah gangguan broker.
- Kode bot tidak berubah.

## 24 Desember 2026: verifikasi AI

- **Baru:** sebelum order dikirim di profil `live`, sinyal ditanyakan ke AI lewat NusaGate. AI hanya bisa setuju atau menolak. Penjelasan lengkap di [AI.md](AI.md).
- **Batas biaya** Rp200 per hari, terlihat di 📊 Status Akun.
- **Telegram:** baris AI di kartu OPEN POSITION, kartu AI MENOLAK SINYAL dan AI TIDAK MENJAWAB, dan nilai AI di laporan.
- **Alasan baru** di 🔎 Cek Kenapa Ga Entry: ditolak AI, AI tidak menjawab, batas biaya AI hari ini habis.
- **Jurnal:** tabel `verdicts` untuk setiap jawaban AI. Dibuat otomatis, data lama tidak berubah. `sal export` menambah `ai.csv`.
- **`sal check`** mengirim satu pertanyaan percobaan, sekitar Rp1.
- **Pengaturan baru:** bagian `[ai]` di config, dan `NUSAGATE_KEY` di `.env.live`. Tanpa key, profil `live` menolak jalan.
- **Riset:** `research/ai_check.py` dan hasil ujinya di [RISET.md bagian 9](RISET.md#9-verifikasi-ai).
- Aturan mesin A, B, dan C, SL, lot, dan jam tutup tidak berubah.

## 24 Desember 2026: uang asli di akun bersama

- **Baru:** `shared_account = true`. Batas rugi harian hanya menghitung posisi bot ini. Rem drawdown 15% tetap melihat seluruh akun.
- **Baru:** `config/<profil>.local.toml` untuk pengaturan milik satu komputer. File itu tidak ikut ke GitHub.
- **VPS:** `deploy/terminal-bersama.conf`, supaya layanan bot ikut terminal MT5 yang dipakai bersama.
- Risiko di pemasangan pemilik waktu itu 0,5% per trade, diatur di file lokal. Bawaan di repo tetap 0,35%.

## 24 Desember 2026: menu Telegram

- Menu dan kartu dibuat mirip bot lama: Scan Pasar, Matriks Multi-TF, Rekap Hari Ini, Cek Posisi, Reset Risk, dan kabar setiap posisi mencapai kelipatan 1R.
- Hanya tampilan. Aturan trading tidak berubah.

## 24 Desember 2026: simulasi

- **Baru:** profil `simulasi`, dengan harga asli dari broker tapi posisi dan saldo virtual. Menggantikan profil pantau yang hanya mencatat sinyal.
- Saldo awal virtual 1.800 USC, supaya sinyal A yang biasa cukup untuk lot minimum.

## 24 Desember 2026: versi pertama

- Mesin sinyal A, B, dan C, backtest per menit, mesin pembanding, dan data emas.
- Bot dengan jurnal, rem akun, laporan, Telegram, halaman pantau, dan sambungan MT5.
- Pemasangan di Windows dan VPS, tes otomatis di GitHub, dan dokumen rencana, strategi, riset, dan operasi.
- Token Telegram dikenali dari pesan BotFather yang ditempel utuh, dan tidak pernah muncul di pesan error.
