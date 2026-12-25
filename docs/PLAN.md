# Plan sal-trading

Ditulis 24 Desember 2026. Angka berasal dari harga Februari 2018 sampai November 2026, dan sudah dipotong spread dan slip, kecuali disebut lain. **R** adalah hasil dibagi risiko awal: −1R berarti SL kena, +3R berarti untung tiga kali jarak SL.

1. [Jawaban singkat](#1-jawaban-singkat)
2. [Kenapa SNR tembus dan sesi New York](#2-kenapa-snr-tembus-dan-sesi-new-york)
3. [Apa yang ditradingkan](#3-apa-yang-ditradingkan)
4. [Seberapa sering entry](#4-seberapa-sering-entry)
5. [Harapan yang masuk akal](#5-harapan-yang-masuk-akal)
6. [Risiko dan modal](#6-risiko-dan-modal)
7. [Cara kerja bot](#7-cara-kerja-bot)
8. [Kalau ada yang rusak](#8-kalau-ada-yang-rusak)
9. [Tahap](#9-tahap)
10. [Kapan harus berhenti](#10-kapan-harus-berhenti)
11. [Aturan mengubah strategi](#11-aturan-mengubah-strategi)
12. [Yang dibawa dari bot lama, dan yang tidak](#12-yang-dibawa-dari-bot-lama-dan-yang-tidak)
13. [Yang bisa membuat plan ini gagal](#13-yang-bisa-membuat-plan-ini-gagal)
14. [Keputusan yang masih kamu pegang](#14-keputusan-yang-masih-kamu-pegang)

## 1. Jawaban singkat

- **SNR atau indikator?** SNR, tapi yang **ditembus**. Entry di pantulan SNR rugi di data. SNR tembus digabung dengan momentum sesi New York.
- **Indikator?** ATR dipakai untuk mengukur jarak SL. Satu mesin silang EMA ikut latihan di demo, dan belum boleh memakai uang asli.
- **Pasar?** Bitcoin dulu, karena biayanya murah dibanding geraknya dan lot minimumnya cocok untuk modal kecil.
- **Seberapa sering?** Uang asli 2 sampai 3 entry per hari kerja. Demo sekitar 8 per hari.
- **Keluar?** SL, atau tutup otomatis 15.59 New York. Tanpa TP.
- **Kapan uang asli?** Setelah minimal 8 minggu demo yang lolos gerbang di [bagian 9](#9-tahap).

## 2. Kenapa SNR tembus dan sesi New York

Enam gaya diuji di BTC dengan aturan keluar dan biaya yang sama. Kolom stres memakai spread dan slip 1,5 kali lipat, dan entry terlambat satu menit.

| Gaya | 2018–2021 | 2022–2026 | Semua, stres | Keputusan |
|---|---|---|---|---|
| **SNR tembus** | +0,307R | +0,197R | +0,172R | **mesin B** |
| **Sesi New York** | +0,102R | +0,178R | +0,105R | **mesin A** |
| Enam indikator tren | +0,179R | +0,122R | +0,114R | satu wakil, mesin C, demo dulu |
| SNR retest | +0,128R | +0,096R | +0,076R | kalah dari tembus. Versi klaim cepatnya dicatat sebagai mesin D |
| SNR pantulan | +0,064R | −0,106R | −0,050R | ditolak |
| Bollinger + RSI (balik arah) | −0,119R | −0,066R | −0,090R | ditolak |

Yang untung semuanya mengikuti arah, yang rugi semuanya melawan arah. SNR pantulan dengan TP 2R bahkan lebih buruk lagi: −0,111R per trade. Klaim yang lebih cepat juga tidak menolong: di 0,3R bot menang 73% tapi tetap rugi ([RISET.md bagian 11](RISET.md#11-snr-saja-dan-klaim-cepat)).

**Kenapa tidak semuanya dinyalakan?** Mesin C menambah entry, tapi 12 bulan terakhir ia rugi 10,9R, dan drawdown terdalam naik dari 12% menjadi 24%. Jadi ia harus membuktikan diri dulu di demo.

**Kenapa bukan emas atau forex?** Untuk trading M15, biaya harus kecil dibanding gerak harga. Ini spread akun cent Exness dibanding ATR M15:

| Simbol | Spread / ATR M15 | |
|---|---|---|
| Bitcoin | 3% | layak |
| Emas | 3% | layak, tapi lot minimum 0,01 butuh modal sekitar 3.640 USC |
| Nasdaq, Dow | 2% | layak, tapi strategi sesi gagal di data 2011–2021 |
| Ethereum | 14% | demo dulu |
| EURUSD, GBPUSD | 17% | terlalu mahal |
| AUDUSD, USDCAD | 22–33% | terlalu mahal |

Bukti lengkap, termasuk semua yang gagal, ada di [RISET.md](RISET.md). Aturan persisnya di [STRATEGI.md](STRATEGI.md).

## 3. Apa yang ditradingkan

| Simbol | Mesin | Demo | Uang asli | Alasannya |
|---|---|---|---|---|
| BTCUSD | A Sesi New York | order | order | untung di 9 dari 9 tahun |
| BTCUSD | B Tembus SNR | order | order | untung di 9 dari 9 tahun |
| BTCUSD | C Silang EMA | order | dicatat saja | rugi 12 bulan terakhir |
| BTCUSD | D Retest SNR | dicatat saja | dicatat saja | baru lulus uji 25 Desember 2026, dan hanya sekitar 1,5 trade seminggu |
| ETHUSD | A, B, C | order | dicatat saja | spread $1 terlalu mahal selama ETH di bawah sekitar $2.500 |

Mesin yang hanya dicatat tetap dihitung hasilnya setiap hari, jadi buktinya terkumpul tanpa mempertaruhkan uang.

## 4. Seberapa sering entry

Buku uang asli (A dan B di BTC) rata-rata **2,4 entry per hari kerja**:

| Entry dalam sehari | 0 | 1 | 2 | 3 | 4 | 5 atau lebih |
|---|---|---|---|---|---|---|
| Porsi hari | 1% | 14% | 47% | 29% | 8% | 1% |

60% entry terjadi jam 20.00–24.00 WIB, sisanya tersebar dari pagi sampai dini hari. Di demo, enam mesin menghasilkan sekitar 8 sinyal per hari kerja.

Dengan modal kecil jumlahnya berkurang, karena lot 0,01 kadang masih terlalu besar. Di bawah 1.200 USC sebagian sinyal harus dilewati (lihat [bagian 5](#5-harapan-yang-masuk-akal)).

**Cara menambah entry yang boleh:** meloloskan mesin C, menunggu spread ETH turun di bawah 4 per 10.000 harga, atau menambah emas saat modal cukup.
**Yang tidak boleh:** memindahkan mesin A, B, dan C ke M5 atau entry akhir pekan, karena keduanya sudah diuji dan menurunkan hasil. Juga melonggarkan batas spread atau mempersempit SL, karena biaya jadi memakan porsi lebih besar dari setiap trade.

## 5. Harapan yang masuk akal

Backtest buku uang asli dengan risiko 0,35% per trade, keuntungan ikut diputar:

| | Hasil |
|---|---|
| Rata-rata per bulan | +3,5% |
| Bulan tengah-tengah | +2,5% |
| Bulan terburuk dan terbaik | −6,4% dan +19% |
| Bulan yang untung | 71% |
| Drawdown terdalam | 11,8% (stres: 25,7%) |
| Rugi beruntun terpanjang | 19 trade |
| Terlama di bawah puncak | 160 hari |

Backtest hampir selalu lebih bagus dari kenyataan, dan Bitcoin dipilih karena hasilnya paling bagus dari sepuluh koin. Jadi **rencanakan dengan setengahnya**. Simulasi 12 bulan ke depan, dari minggu-minggu lama yang diacak:

| Keunggulan yang tersisa | Hasil tengah-tengah | Peluang rugi setahun | Peluang rugi 8 minggu | Drawdown biasa | Drawdown 1 dari 20 |
|---|---|---|---|---|---|
| Penuh | +48% | 2% | 22% | 11% | 18% |
| **Setengah** | **+20%** | **19%** | **37%** | **15%** | **26%** |
| Habis | −2% | 55% | 54% | 21% | 37% |

Dalam rupiah, dengan harga BTC $47.000 dan tanpa memutar keuntungan:

| Modal | Sinyal yang bisa diambil | Entry per hari | Per bulan, backtest | Per bulan, setengah keunggulan |
|---|---|---|---|---|
| 600 USC (Rp99 ribu) | 45% | 1,1 | Rp2.500 | Rp1.700 |
| 850 USC (Rp140 ribu) | 70% | 1,7 | Rp3.600 | Rp1.900 |
| 1.200 USC (Rp198 ribu) | 87% | 2,1 | Rp5.600 | Rp3.100 |
| 1.800 USC (Rp297 ribu) | 96% | 2,3 | Rp8.400 | Rp4.300 |
| 6.000 USC (Rp990 ribu) | 100% | 2,4 | Rp31.800 | Rp16.400 |
| 60.000 USC (Rp9,9 juta) | 100% | 2,4 | Rp338.000 | Rp170.000 |

Artinya jelas: dengan modal ratusan ribu, tujuan tahun pertama adalah **membuktikan bot ini benar**, bukan penghasilan. Rupiahnya baru terasa kalau modalnya besar, dan modal baru pantas ditambah setelah ada bukti.

### Sehari bisa untung atau rugi berapa?

Semua 2.303 hari kerja sejak Februari 2018 dimainkan ulang seolah-olah terjadi hari ini: modal 821 USC (Rp135 ribu), risiko 0,5% per trade, harga dan spread BTC sekarang, lot minimum, dan semua rem.

| Satu hari kerja | Seberapa sering | Hasil |
|---|---|---|
| Rugi | **58%** | rata-rata −5,7 USC (−Rp940) |
| Untung | **35%** | rata-rata +13,5 USC (+Rp2.230) |
| Tidak ada trade | 7% | 0 |
| Hari buruk, 1 dari 20 | 5% | −10,5 USC (−Rp1.740) atau lebih buruk |
| Hari bagus, 1 dari 20 | 5% | +26,6 USC (+Rp4.390) atau lebih baik |
| Terburuk dan terbaik | sekali | −17,8 USC (−Rp2.930) dan +182 USC (+Rp30.000) |

| Rata-rata | Backtest | Setengah keunggulan |
|---|---|---|
| Per hari | +1,4 USC (+Rp240) | +0,7 USC (+Rp120) |
| Per bulan | +31 USC (+Rp5.100) | +16 USC (+Rp2.700) |
| Bulan yang rugi | 32% | 43% |
| Bulan terburuk | −70 USC (−Rp11.600) | −82 USC (−Rp13.500) |

- **Rugi lebih sering daripada untung, dan itu normal.** Hari rugi pernah 13 kali berturut-turut.
- **Untungnya datang dari sedikit hari.** Lima persen hari terbaik menghasilkan 157% dari total. Tanpa hari-hari itu hasilnya minus, jadi mematikan bot atau menutup posisi lebih awal bisa menghapus seluruh keuntungan.
- **SL paling banyak kena berapa kali sehari?** Tidak pernah 28% hari, sekali 39%, dua kali 24%, tiga kali atau lebih 9%.
- **Cara trade berakhir:** 59% kena SL (rata-rata −3,6 USC), 33% ditutup untung di jam tutup (rata-rata +9,1 USC), 8% ditutup rugi di jam tutup.
- **Rem harian** menghentikan entry baru setelah rugi 1,5%. Posisi yang masih terbuka tetap bisa kena SL, jadi rugi sehari bisa sampai sekitar 3%, dan lebih kalau harga melompati SL. Rugi di atas 1,5% terjadi di 2,4% hari.

Batasnya: rem di hitungan ini hanya melihat trade yang sudah selesai, dan pengaruh verifikasi AI belum dihitung. Sebagai pembanding, gladi resik bot lengkap di 22 Oktober sampai 29 November 2026 membuat 45 trade, dan hitungan ini 43. Ulangi untuk modal atau risiko lain dengan `python research/harian.py 1200 0.35`.

**Setelan pemilik sejak 24 Desember 2026, 15.01 WIB:** risiko 1% per trade, batas rugi harian 5%, dan total risiko terbuka 3%. Hitungan yang sama untuk setelan itu, dengan beberapa pilihan di atasnya:

| Risiko per trade | Hari untung | Hari rugi | Hari terburuk | Rem drawdown 15% tersentuh dalam 3 bulan | Akun pernah turun lebih dari 50% dalam setahun |
|---|---|---|---|---|---|
| 0,5% (batas harian 1,5%) | +Rp2.200 | −Rp940 | −Rp2.900 | 3–11% | hampir 0% |
| **1%** | **+Rp4.400** | **−Rp1.800** | **−Rp5.900** | **42–65%** | **1–7%** |
| 1,5% | +Rp6.900 | −Rp2.900 | −Rp8.900 | 83–94% | 10–38% |
| 2% | +Rp9.500 | −Rp3.900 | −Rp10.300 | 97–99% | 32–70% |

Rupiah dari backtest. Peluang pertama untuk keunggulan penuh, yang kedua untuk setengahnya, dan keduanya dihitung seolah-olah bot tidak pernah berhenti. Di kode, risiko di atas 1% per trade tetap ditolak. Tabel lengkap 1% ada di `research/results/harian_821_1.csv`.

## 6. Risiko dan modal

Kenapa 0,35% per trade dan tidak lebih? Ini 12 bulan dengan setengah keunggulan:

| Risiko per trade | Hasil tengah-tengah | Drawdown 1 dari 20 | Peluang drawdown lebih dari 15% |
|---|---|---|---|
| 0,25% | +14% | 20% | 19% |
| **0,35%** | **+20%** | **26%** | **48%** |
| 0,5% | +29% | 37% | 82% |
| 1% | +52% | 59% | hampir pasti |

Tiga kali risiko tidak memberi tiga kali hasil, tapi drawdown-nya lebih dari dua kali lipat.

- Batas semua rem ada di [STRATEGI.md](STRATEGI.md#ukuran-lot-dan-rem). Konfigurasi menolak risiko di atas 1% per trade, supaya salah ketik tidak menghabiskan akun.
- Modal yang disarankan untuk mulai: **1.200 sampai 1.800 USC** (Rp200–300 ribu). Di bawah 850 USC lebih baik tetap di demo.
- Pakai uang yang kalau hilang semua tidak mengubah hidupmu. Jangan pakai uang pinjaman.

## 7. Cara kerja bot

```mermaid
flowchart LR
  MT5[Terminal MT5] -- candle, harga, posisi --> Mesin[Mesin A, B, C]
  Mesin -- sinyal --> Rem[Rem akun dan lot]
  Rem -- order dengan SL --> MT5
  Rem --> Jurnal[(Jurnal)]
  Jurnal --> Laporan[Laporan harian, CSV, halaman pantau]
  Laporan --> Telegram
  Telegram -- perintah --> Rem
```

Setiap detik bot melakukan hal yang sama, dengan urutan tetap: cocokkan posisi dengan broker, tutup yang sudah waktunya, periksa rem akun, baru melihat sinyal baru. Kalau langkah pertama gagal, tidak ada posisi baru.

Lima prinsip yang dipegang kode:

1. **Broker selalu benar.** Jurnal menyesuaikan diri dengan posisi asli, bukan sebaliknya.
2. **Tidak ada jawaban bukan berarti tidak ada posisi.** Kesalahan membaca tidak pernah dianggap daftar kosong.
3. **Order yang nasibnya tidak jelas dicari, tidak dikirim ulang.** Setiap sinyal punya label tetap, jadi tidak bisa dobel walau bot dihidupkan ulang.
4. **Satu aturan, satu kode.** Backtest, gladi resik, dan bot asli memakai mesin sinyal yang sama.
5. **Uang asli butuh dua kunci**: `armed = true` di `config/live.toml`, dan nomor akun di `.env.live`. Profil `simulasi` tidak bisa mengirim order sama sekali.

Setiap pagi bot mengulang hari kemarin dari data broker dan membandingkannya dengan sinyal yang ia lihat sendiri. Hasilnya muncul di laporan harian.

## 8. Kalau ada yang rusak

Semua baris ini punya tes otomatis, kecuali yang diberi tanda bintang.

| Kejadian | Yang dilakukan bot |
|---|---|
| Internet atau MT5 putus | SL tetap jaga di server broker. Bot mencoba lagi terus, dan memberi kabar setelah satu menit |
| Bot mati lalu hidup lagi | membaca jurnal, mencocokkan posisi, menutup yang sudah lewat jam. Sinyal yang terlewat lebih dari 2 menit tidak dikejar |
| Jawaban order hilang | mencari order itu 90 detik, tidak mengirim ulang |
| SL hilang dari posisi | dipasang lagi. Kalau tidak bisa, posisi ditutup |
| Broker menolak menutup | dicoba terus, kamu diberi tahu setelah 3 kali gagal |
| Ada posisi bot yang tidak ada di jurnal | diadopsi dan dijaga |
| Posisi bot lain atau posisi manual | tidak disentuh |
| Kamu menutup posisi dari HP | terdeteksi dan dicatat |
| Akun di terminal diganti | bot berhenti trading dan memberi tahu |
| Setor atau tarik dana | dicatat sebagai setoran, tidak dihitung untung atau rugi |
| Dua bot dengan profil sama | yang kedua menolak jalan |
| Spread melebar, Algo Trading mati, lot minimum kebesaran | sinyal dilewati, alasannya tercatat |
| Orang lain mengirim perintah ke bot Telegram | diabaikan |
| AI tidak menjawab, atau batas biayanya habis | ditanya sampai 3 kali, lalu sinyal itu dilewati dan kamu diberi tahu. Posisi yang terbuka tetap dijaga seperti biasa |
| Koneksi putus, bot dijeda, atau spread melebar selagi menunggu AI | semua aturan diperiksa lagi sesudah AI menjawab. AI hanya ditanya sekali per sinyal |
| Bot mati selagi menunggu AI | sinyal itu dilewati, tidak ada order susulan |
| SL posisi hilang selagi menunggu AI | tetap dipasang lagi, karena AI berjalan di jalur terpisah |
| Bot menggantung lebih dari 5 menit | dihidupkan ulang oleh penjaga, hanya di VPS* |

## 9. Tahap

Pindah tahap hanya kalau semua syaratnya terpenuhi. **Untung bukan syarat**, karena 8 minggu terlalu pendek untuk membuktikannya: dengan keunggulan penuh pun ada peluang 22% rugi selama 8 minggu.

| Tahap | Isinya | Syarat lanjut |
|---|---|---|
| **0. Bangun** ✅ | repo, mesin, bot, tes, gladi resik | mesin bot sama persis dengan mesin pembanding di 19.566 trade, bot sama dengan backtest di gladi resik |
| **1. Sambungkan** | Telegram, MT5 demo, `sal check`, `sal census` | `sal check` tanpa GAGAL, bot hidup 48 jam tanpa error yang belum dijelaskan |
| **2. Demo** | simulasi dengan harga akun asli boleh dimulai lebih dulu, tapi syaratnya dihitung dari akun demo. Semua mesin, BTC dan ETH | lihat daftar di bawah |
| **3. Uang asli kecil** | A dan B di BTC, 1.200–1.800 USC, 0,35% | minimal 3 bulan, syarat tahap 2 tetap terpenuhi, hasil di atas garis 1% di [bagian 10](#10-kapan-harus-berhenti) |
| **4. Tambah modal** | risiko tetap 0,35%, modal paling banyak dua kali lipat per 3 bulan | hasil di atas garis 5% |

Syarat lulus demo, semuanya bisa dibaca dari laporan bot:

- [ ] minimal 8 minggu **dan** 150 trade
- [ ] sinyal bot cocok dengan hitung ulang minimal 95% (ada di laporan harian)
- [ ] tidak pernah ada posisi tanpa SL, order dobel, atau posisi yang lupa ditutup
- [ ] "Nyata dibanding hitungan" tidak lebih buruk dari −0,03R per trade (ada di rekap)
- [ ] spread BTC paling banyak 2 per 10.000 harga, sekarang 1,36 (lihat `sal census`)
- [ ] "Masih wajar?" di rekap mingguan tidak pernah berbunyi 🚨 berhenti

Mesin C boleh naik ke uang asli kalau hasil hitungannya positif selama 6 bulan sejak sekarang. ETH boleh naik kalau spread-nya di bawah 4 per 10.000 harga dan hasil demonya sejalan dengan hitungan.

Mesin D boleh naik ke uang asli setelah dicatat minimal 3 bulan **dan** 20 trade, kalau jumlahnya masih di atas −3R. Di bawah −5R ia dibuang. Dua puluh trade terlalu sedikit untuk membuktikan untung, karena dari hitungan lama pun seperempatnya berakhir minus. Masa ini gunanya memastikan harga broker memberi hasil yang sejalan dengan risetnya. Sebelum naik, bot juga harus bisa membaca M5 langsung dan memasang TP di broker.

## 10. Kapan harus berhenti

Sial dan rusak terlihat mirip, jadi batasnya ditentukan sekarang, sebelum emosi ikut campur. Angka ini untuk A dan B di BTC, dari 20.000 periode acak. Bot memeriksanya sendiri dan melaporkannya di rekap mingguan dan di 🏆 Kinerja:

| Lama | Trade | Biasanya | Garis 5%: periksa | Garis 1%: berhenti |
|---|---|---|---|---|
| 4 minggu | 48 | +8R | −15R | −23R |
| 8 minggu | 95 | +17R | −18R | −31R |
| 13 minggu | 155 | +28R | −17R | −34R |
| 26 minggu | 309 | +58R | −9R | −34R |
| 52 minggu | 618 | +118R | +21R | −16R |

- **Di bawah garis 5%:** periksa slip, spread, sinyal yang terlewat, dan log. Trading boleh jalan terus.
- **Di bawah garis 1%:** jeda bot. Hasil seperti itu hampir tidak mungkin cuma sial. Cari penyebabnya, dan mulai lagi dari demo.
- **Drawdown 15%:** bot berhenti sendiri. Baca laporannya dulu sebelum menekan Buka Kunci. Dengan setengah keunggulan, rem ini tersentuh di sekitar separuh tahun, jadi menyentuhnya bukan tanda kiamat.

Alarm ini bisa salah. Kalau keunggulan tinggal separuh tapi masih ada, garis 1% tersentuh di sekitar 3 dari 100 periode 8 minggu. Kalau keunggulan sudah habis, 9 dari 100 dalam 8 minggu dan 42 dari 100 dalam setahun. Jadi garis ini menangkap kerusakan besar dengan cepat, dan keunggulan yang pelan-pelan habis dengan lambat.

## 11. Aturan mengubah strategi

1. Tulis dulu idenya, alasannya, dan syarat lulusnya, **sebelum** melihat hasil.
2. Semua percobaan dicatat di [RISET.md](RISET.md), termasuk yang gagal.
3. Syarat minimal: untung di 2018–2021 dan 2022–2026, tetap untung dengan biaya stres, dan minimal 300 trade.
4. Data BTC lama sudah dipakai habis-habisan. Ide baru hanya bisa diuji dengan jujur di koin lain atau di data yang belum terjadi.
5. Yang lolos masuk sebagai *shadow* (dicatat saja) minimal 3 bulan, baru order.
6. Jangan mengubah aturan karena satu minggu yang buruk.

Mesin pembanding diubah dulu, data golden dibuat ulang, lalu mesin bot disamakan sampai tes hijau lagi.

**Pengecualian: verifikasi AI.** Atas keputusan pemilik, filter ini langsung dipakai di uang asli sejak 24 Desember 2026, tanpa masa shadow di langkah 5. Belum ada bukti ia menambah hasil. Karena itu setiap jawabannya dicatat bersama hasil menurut aturan, supaya bisa dinilai. Cara menilainya ada di [AI.md](AI.md#menilai-apakah-ai-membantu).

## 12. Yang dibawa dari bot lama, dan yang tidak

Tidak ada satu baris pun kode atau aturan trading dari bot lama. Yang dibawa hanya **fungsi umumnya**, ditulis ulang:

| Dulu | Sekarang |
|---|---|
| Status akun, posisi aktif, tombol tutup | 📊 Status Akun, 📋 Posisi Aktif, 🧠 Cek Posisi (fakta saja, tanpa AI) |
| Verifikasi AI lewat NusaGate | [verifikasi AI](AI.md), hanya bisa setuju atau menolak. Ditambahkan 24 Desember 2026 |
| Rekap, laporan harian, daily profit | laporan otomatis 06.00 WIB, 💰 Rekap Hari Ini, 💵 Daily Profit, 📑 Laporan Hari Ini, 🏆 Kinerja |
| Cek kenapa tidak entry | 🔎 Cek Kenapa Ga Entry dan 🔍 Scan Pasar, dengan harga yang ditunggu tiap mesin |
| Matriks multi-TF | 🎯 Matriks Multi-TF, hanya untuk dibaca, tidak ikut menentukan entry |
| Audit CSV | 📈 Audit CSV |
| Log error dan bersihkan log | ⚠️ Log Error, 🧹 Bersihkan Log (diarsipkan, tidak dihapus) |
| Kunci darurat, buka kunci, reset risk | 🛑 Kunci Darurat, 🟢 Buka Kunci, 🔄 Reset Risk, dengan konfirmasi |
| Dashboard | halaman pantau yang hanya bisa dilihat. Dari luar komputer itu lewat HTTPS dan sandi |

Yang sengaja **tidak** dibuat:

- skor gabungan, dan matriks banyak timeframe sebagai syarat entry: tidak ada bukti menambah hasil, dan sulit diuji
- tombol geser SL ke modal: menurunkan hasil dari +0,195R ke +0,152R
- martingale, grid, averaging: kelihatan menang sampai akun habis
- trading berita, scalping di bawah M15, dan copy trade

## 13. Yang bisa membuat plan ini gagal

| Risiko | Seberapa besar | Yang dilakukan |
|---|---|---|
| Hanya satu pasar | tinggi | BTC adalah satu-satunya pasar uang asli. Kalau BTC lama bergerak datar, bot rugi pelan-pelan |
| Keunggulan mengecil | sedang | di delapan koin lain, keunggulan mesin B memang mengecil setelah 2022. Garis berhenti ada di bagian 10 |
| Slip SL di broker lebih besar dari perkiraan | sedang | dari tick broker rata-rata 1,5 per 10.000 harga, dan laporan harian sekarang mengukurnya. Kalau naik ke 5, hasil turun dari +0,195R ke +0,147R |
| Demo lebih ramah dari akun asli | sedang | tahap 3 dimulai dengan modal kecil |
| A dan B rugi bersamaan | sedang | total risiko terbuka dibatasi 1,5% |
| Tergoda menaikkan risiko setelah untung | tinggi | aturan tahap 4: yang ditambah modal, bukan risiko |

## 14. Keputusan yang masih kamu pegang

1. **Telegram:** ✅ sudah tersambung lewat bot baru. Untuk uang asli nanti buat bot satu lagi, supaya demo dan uang asli tidak berebut token.
2. **Akun demo:** buat di Exness, tipe Standard, MT5, saldo 1.500. Caranya di [OPERASI.md](OPERASI.md).
3. **Tempat jalan:** PC Windows yang menyala terus, atau VPS dengan terminal MT5 terpisah.
4. **Bot lain di akun yang sama:** kalau ada, jeda entry barunya sebelum tahap 3, supaya risiko dua bot tidak bertumpuk. Posisi yang sudah ada biarkan dijaga sampai selesai.
5. **Modal awal** untuk tahap 3.
