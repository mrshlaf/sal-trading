# Riset

Isi dokumen ini: bukti di balik strategi, semua yang gagal, dan seberapa jauh bukti ini bisa dipercaya. Kesimpulannya ada di [PLAN.md](PLAN.md), aturannya di [STRATEGI.md](STRATEGI.md).

## 1. Cara menguji

- **Harga:** candle 1 menit dari arsip publik Binance, Januari 2018 sampai November 2026. Bulan pertama hanya untuk pemanasan indikator. Checksum setiap file diperiksa.
- **Biaya BTC:** spread 1,358 per 10.000 harga, sama dengan akun cent Exness pada Desember 2026 ($6,40 saat BTC $47.141). Ditambah slip 0,25× spread setiap masuk dan keluar.
- **Stres:** spread dan slip 1,5 kali lipat, dan entry terlambat satu menit.
- **Sengaja pesimis:** entry di harga pembukaan menit berikutnya. Kalau satu menit menyentuh SL, SL dianggap kena.
- **Dua masa:** 2018–2021 dan 2022–2026 harus sama-sama untung.
- **t:** seberapa sulit hasilnya dijelaskan oleh kebetulan, dihitung dari hasil per hari. Di atas 2 lumayan, di atas 3 kuat.

## 2. Hasil per mesin di BTC

| | A Sesi New York | B Tembus SNR | C Silang EMA |
|---|---|---|---|
| Jumlah trade | 2.668 | 2.820 | 4.258 |
| Per hari kerja | 1,16 | 1,22 | 1,85 |
| Menang | 38% | 30% | 31% |
| Rata-rata per trade | +0,143R | +0,244R | +0,150R |
| 2018–2021 | +0,102R | +0,307R | +0,192R |
| 2022–2026 | +0,178R | +0,197R | +0,120R |
| Stres | +0,105R | +0,172R | +0,122R |
| t | 3,8 | 4,8 | 4,3 |
| Tahun yang untung | 9 dari 9 | 9 dari 9 | 8 dari 9 |
| 12 bulan terakhir | +27,4R | +51,4R | **−10,9R** |

Total R per tahun:

| Tahun | A | B | C |
|---|---|---|---|
| 2018 | +14,6 | +51,8 | +122,1 |
| 2019 | +52,5 | +151,5 | +76,8 |
| 2020 | +19,3 | +136,2 | +110,2 |
| 2021 | +36,7 | +28,8 | +24,6 |
| 2022 | +51,1 | +22,3 | +5,0 |
| 2023 | +111,1 | +120,0 | +130,8 |
| 2024 | +50,7 | +68,9 | +112,9 |
| 2025 | +22,9 | +65,8 | +82,1 |
| 2026 (sampai November) | +23,8 | +42,3 | −27,1 |

Hasil harian ketiga mesin hanya mirip sebagian (korelasi 0,28 sampai 0,34), jadi menggabungkan A dan B meratakan hasil. Gabungan A dan B: +0,195R per trade, t 5,4, Sharpe 1,8.

## 3. SNR, indikator, atau yang lain?

Semua gaya memakai aturan keluar yang sama, tanpa filter tren:

| Gaya | 2018–2021 | 2022–2026 | Semua | t | Stres |
|---|---|---|---|---|---|
| SNR tembus (mesin B) | +0,307R | +0,197R | +0,244R | 4,8 | +0,172R |
| Enam indikator tren | +0,179R | +0,122R | +0,146R | 4,8 | +0,114R |
| Sesi New York (mesin A) | +0,102R | +0,178R | +0,143R | 3,8 | +0,105R |
| SNR retest | +0,128R | +0,096R | +0,110R | 2,1 | +0,076R |
| SNR pantulan | +0,064R | −0,106R | −0,032R | −0,7 | −0,050R |
| Bollinger + RSI | −0,119R | −0,066R | −0,089R | −3,0 | −0,090R |

Dengan TP 2R, SNR pantulan menjadi −0,111R (t −4,5). Di 7 dari 11 pasar broker yang diuji, pantulan rugi bahkan sebelum biaya.

Level SNR sendiri bukan omong kosong. Riset [Federal Reserve New York](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.html) pada forex menemukan gerak harga dalam sehari memang lebih sering berhenti di level yang diterbitkan perusahaan. Tapi penelitian itu mengukur ramalan, bukan keuntungan setelah biaya, dan di data ini keuntungannya ada di sisi sebaliknya.

## 4. Uji ketahanan

- **Angka aturan digeser.** Lebih dari 30 variasi mesin B (umur level, jarak tembus, jarak SL, lebar swing) semuanya untung di kedua masa, di BTC dan ETH. Mesin C untung dengan EMA 5/13 sampai 20/50 dan SL 1 sampai 4 ATR.
- **Hari diacak.** Entry pada jam yang sama tapi di hari lain hanya menghasilkan +0,03R sampai +0,06R. Sinyal aslinya +0,147R (A) dan +0,242R (B).
- **Tidak mengintip masa depan.** Data dipotong di banyak titik, dan sinyal sebelum titik potong tidak pernah berubah.
- **Dua sumber harga.** November 2026 dihitung dari Binance dan dari broker: 19 dari 20 sinyal A dan 24 dari 28 sinyal B jatuh di menit yang sama, dan arahnya selalu sama.
- **Slip tambahan setiap SL kena** (per 10.000 harga), untuk A dan B:

| 0 | 1 | 3 | 5 | 8 | 12 |
|---|---|---|---|---|---|
| +0,195R | +0,186R | +0,166R | +0,147R | +0,119R | +0,081R |

## 5. Koin yang belum pernah dilihat

BTC dan ETH dipakai untuk memilih aturan, jadi aturannya lalu diuji di delapan koin lain (LTC, XRP, BNB, SOL, ADA, DOGE, LINK, BCH). Angka sebelum biaya:

| Mesin | Rata-rata | t | Koin yang untung | 2019–2021 → 2022–2026 |
|---|---|---|---|---|
| B, dengan filter tren (syarat lulus ditulis sebelum diuji) | +0,133R | 3,3 | 8 dari 8 | |
| B, tanpa filter | +0,091R | 2,9 | 8 dari 8 | +0,175R → +0,048R |
| A | +0,077R | 2,3 | 8 dari 8 | +0,012R → +0,082R |
| C | +0,060R | 3,1 | 8 dari 8 | +0,128R → +0,027R |

Arahnya konsisten, tapi hasilnya jauh lebih kecil daripada di BTC, dan setelah biaya 5 per 10.000 harga hampir nol. Kesimpulannya: polanya nyata, tapi **hanya BTC yang cukup murah**, dan sebagian hasil bagus BTC adalah keberuntungan memilih. Itulah alasan semua rencana memakai setengah keunggulan.

## 6. Minggu nyata di broker

Aturan yang sama dihitung dari harga dan spread akun cent Exness, 27 Oktober sampai 18 Desember 2026:

| | A | B | C |
|---|---|---|---|
| BTC | 39 trade, +7,9R | 53 trade, +17,3R | 74 trade, +13,1R |
| ETH | −1,5R | −10,0R | −3,6R |

Jangan terlalu senang: dalam masa itu BTC jatuh dari sekitar $82.000 ke $47.000. Masa seperti itu memang memanjakan strategi yang mengikuti arah.

## 7. Yang gagal

| Ide | Hasil |
|---|---|
| **Versi pertama: momentum sesi di emas dan Nasdaq** | 36 variasi, semuanya untung di 2022–2024 dan 35 untung di 2025–2026. Di data 2018–2021 yang belum pernah dilihat: −0,010R. Di 2011–2017: nol. Dibuang |
| Filter hari tenang | tidak bertahan di data lama |
| Forex dan perak | spread memakan 14–33% dari ATR M15 |
| Turun ke M5 | biaya relatif membesar, hasil habis |
| Scalping, pegang 5 sampai 60 menit | 592 kombinasi di empat pasar, tidak satu pun lulus. Lihat [bagian 10](#10-scalping) |
| SNR pantulan dengan klaim cepat | 810 kombinasi, tidak satu pun lulus. Sering menang, tapi tetap rugi. Lihat [bagian 11](#11-snr-saja-dan-klaim-cepat) |
| Tren harian di 17 pasar | habis dimakan swap |
| Patokan sesi London dan Tokyo | tidak lebih baik dari kebetulan |
| TP 1R dan 2R | lihat [tabel cara keluar](STRATEGI.md#kenapa-tidak-ada-tp) |
| Entry akhir pekan | menurunkan rata-rata |
| Filter tren H1 | hasil per trade naik sedikit, tapi entry berkurang hampir separuh dan total keuntungan turun. Tidak dipakai |

Pelajaran terbesar ada di baris pertama. Puluhan variasi yang untung bersama-sama **bukan** bukti, karena semuanya memakan masa pasar yang sama. Yang membongkarnya hanya data yang belum pernah dilihat.

Hasil itu sejalan dengan [replikasi di blog MQL5](https://www.mql5.com/en/blogs/post/776235), yang menguji ulang makalah [opening range breakout di QQQ](https://papers.ssrn.com/abstract=4416622) pada lima indeks: hasil kotornya muncul lagi, tapi setelah spread CFD tinggal sekitar nol.

## 8. Batas riset ini

1. Uang asli hanya bertumpu pada **satu pasar**. Mesin A, B, dan C memakan fenomena yang sama, yaitu harga yang melanjutkan arahnya.
2. BTC adalah yang terbaik dari sepuluh koin yang diuji. Yang terbaik dari banyak pilihan hampir selalu dibantu keberuntungan ([Deflated Sharpe Ratio](https://papers.ssrn.com/abstract=2460551), [Probability of Backtest Overfitting](https://papers.ssrn.com/abstract=2326253)).
3. Versi tanpa filter tren dipilih setelah hasilnya terlihat.
4. Harga 9 tahun berasal dari Binance, bukan dari broker. Data broker yang diperiksa baru sekitar dua bulan.
5. Slip SL di broker baru sedikit diukur. Menurut tick broker, 39 SL dari 23 November sampai 23 Desember 2026 akan terisi rata-rata 0,014R lebih jelek (1,5 per 10.000 harga), terburuk 0,086R. Dua SL uang asli yang pertama: 0,13R karena harga jatuh 140 poin dalam 0,1 detik, dan tepat di harganya. Backtest sudah memotong 0,3 per 10.000, jadi hasil A dan B yang wajar sekitar +0,186R, bukan +0,195R.
6. Satu persen trade terbaik menyumbang 74% keuntungan. Trade terbesar +35,9R pada 2 April 2019. Melewatkan beberapa trade seperti itu mengubah hasil satu tahun.
7. Sebagian besar trader harian merugi. Pada kontrak berjangka Brasil, [97% orang yang bertahan lebih dari 300 hari rugi](https://econpapers.repec.org/paper/spawpaper/2019wpecon47.htm).

Yang menguatkan: mengikuti tren sudah untung lebih dari seratus tahun di banyak pasar ([AQR](https://www.aqr.com/insights/research/journal-article/a-century-of-evidence-on-trend-following-investing)), dan momentum dalam sehari di Bitcoin juga ditemukan peneliti lain ([Shen, Urquhart, dan Wang](https://centaur.reading.ac.uk/100181)).

## 9. Verifikasi AI

Diuji 24 Desember 2026 dengan `deepseek-v4.1-flash` pada 30 trade A dan B dari 20 September sampai 30 November 2026, dipilih merata tanpa melihat hasilnya. Tabelnya di `research/results/ai_check_awal.csv` dan `ai_check_ulang.csv`.

| Putaran pertama | Trade | Hasil menurut aturan |
|---|---|---|
| AI setuju | 20 | +1,58R |
| AI menolak | 9 | **+2,75R** |
| Tidak menjawab | 1 | +0,61R |

Penolakannya justru membuang untung. Sebabnya ketemu: posisi penutupan bar dikirim sebagai persen, dan AI membaca "98%" pada sinyal **jual** sebagai "tutup di atas, melawan arah", padahal artinya tutup di ujung terbaik untuk jual. Datanya diubah menjadi kata-kata, lalu sembilan sinyal yang ditolak ditanyakan lagi: semuanya disetujui, dengan alasan yang benar.

Setup buatan yang sengaja jelek, dengan break yang sudah berbalik dan semua tren melawan, ditolak untuk beli maupun jual.

Yang bisa disimpulkan: AI sekarang membaca data dengan benar, dan jarang menolak. Yang **tidak** bisa disimpulkan: bahwa AI menambah untung. Tiga puluh trade terlalu sedikit, dan sesudah perbaikan hanya sembilan sinyal itu yang diuji lagi.

## 10. Scalping

Diuji 25 Desember 2026 dengan `research/scalping.py`. Syarat lulusnya ditulis sebelum hasilnya dilihat. Idenya: putuskan di setiap tutup M1 atau M5, pegang 5, 15, 30, atau 60 menit, ikut arah sinyal atau melawannya. Yang dicoba: tembus rentang, lonjakan harga, silang EMA, kembali ke tren, RSI, Bollinger, dan VWAP.

| Pasar | Kombinasi | Lulus | t terbaik, butuh 3 |
|---|---|---|---|
| BTC | 168 | 0 | 2,8 |
| ETH | 168 | 0 | 0,2 |
| Emas | 128 | 0 | 0,2 |
| Nasdaq | 128 | 0 | 1,8 |

Biaya sekali jalan di BTC 2,04 per 10.000 harga. Gerak rata-rata sesudah sinyal lebih kecil dari biaya itu di 142 dari 168 kombinasi, dan di 161 kalau hanya 2022–2026 yang dihitung. SL dan TP tidak menolong, karena keduanya hanya mengatur kapan trade berakhir.

Yang paling dekat: ikut arah lonjakan 5 menit yang lebih dari 6 kali gerak biasa, pegang 60 menit. Geraknya +9,6 per 10.000 dan untung di kedua masa, tapi t baru 2,2 dan sinyalnya hanya sekitar tiga kali seminggu.

Entry bot sendiri memberi jawaban yang sama. `research/holding.py` menutup 5.488 trade A dan B menurut jam, dengan SL yang tetap:

| Ditutup sesudah | Rata-rata per trade | 12 bulan terakhir |
|---|---|---|
| 15 menit | +0,001R | −0,006R |
| 30 menit | +0,017R | +0,021R |
| 1 jam | +0,047R | +0,068R |
| 2 jam | +0,072R | +0,098R |
| 4 jam | +0,117R | +0,095R |
| 8 jam | +0,174R | +0,118R |
| **jam tutup sesi** | **+0,195R** | **+0,120R** |

Jadi keputusan yang cepat tidak masalah, tapi keuntungannya datang dari posisi yang dibiarkan jalan berjam-jam.

## 11. SNR saja dan klaim cepat

Diuji 25 Desember 2026 dengan `research/snr_claim.py`. Idenya dari pemilik: fokus di SNR, langsung masuk saat levelnya bagus dan harga mau balik, lalu klaim begitu sudah untung. Syarat lulusnya ditulis sebelum hasilnya dilihat.

Ada 1.134 kombinasi: tiga jenis level (biasa, yang sudah pernah menahan, dan swing H4), tujuh cara masuk, dua jarak SL, sembilan cara klaim, dan tiga saringan tren. Hasil di BTC setelah biaya:

| Cara masuk | Kombinasi yang untung | t terbaik, butuh 3,5 |
|---|---|---|
| Order menunggu tepat di level | 0 dari 162 | −0,5 |
| Candle ditolak level, M15 | 0 dari 162 | −0,5 |
| Candle ditolak level, M5 | 1 dari 162 | 0,3 |
| Ditolak, lalu menunggu konfirmasi, M5 | 7 dari 162 | 1,0 |
| Ditolak, lalu menunggu konfirmasi, M15 | 45 dari 162 | 1,7 |
| **Level ditembus, harga balik ke situ, lalu ditolak**, M15 | 144 dari 162 | 2,2 |
| **Level ditembus, harga balik ke situ, lalu ditolak**, M5 | 156 dari 162 | **3,9** |

### Kenapa sering menang tapi rugi

Ini ide aslinya: candle M15 ditolak level, langsung masuk, lalu klaim.

| Klaim di | Menang | Rata-rata per trade di BTC | Sembilan koin lain, sebelum biaya |
|---|---|---|---|
| 0,3R | 73% | −0,045R | −0,012R |
| 0,5R | 61% | −0,078R | −0,014R |
| 1R | 44% | −0,120R | −0,029R |

Klaim di 0,3R berarti satu SL menghapus lebih dari tiga kali menang, jadi butuh menang 77% hanya untuk impas. Di koin lain pantulan ini rugi bahkan sebelum biaya dihitung, jadi masalahnya bukan spread.

### Satu yang lulus

Level biasa yang ditembus, harga balik ke level itu di M5 lalu ditolak, ikut arah tembusannya, SL dua kali lebih jauh, klaim di 0,5R, dan hanya saat EMA50 dan EMA200 di H1 berdekatan. Aturan persisnya di [STRATEGI.md](STRATEGI.md#mesin-d-retest-snr-dicatat-saja).

| | BTC, setelah biaya | Sembilan koin lain, sebelum biaya |
|---|---|---|
| Trade | 708 | 5.981 |
| Menang | 69% | 66% |
| Rata-rata per trade | +0,090R | +0,040R |
| t | 3,9 | 4,4 |
| Untung di | 9 dari 9 tahun | 9 dari 9 koin |

Jangan terlalu senang. Kombinasi ini dipilih dari 1.134, dan di koin lain keunggulannya kurang dari separuh. Harapan yang wajar ada di antara 0,04R dan 0,09R per trade, dengan sekitar 1,5 trade seminggu.

### Kalau bot hanya memakai SNR

| Yang dijalankan | R per tahun | Penurunan terdalam | 12 bulan terakhir |
|---|---|---|---|
| **A dan B, bot sekarang** | **+121** | 34R | +79R |
| B saja, SNR tembus | +78 | 32R | +51R |
| Pantulan M15, klaim 0,3R | −15 | 148R | −27R |
| Retest M5, klaim 0,5R | +7 | 10R | +12R |
| A, B, dan retest M5 klaim 0,5R | +128 | 33R | +91R |

Mesin B sudah merupakan mesin SNR. Mematikan A supaya bot fokus di SNR membuang sepertiga hasilnya, sementara penurunan terdalamnya hampir sama. Retest dengan klaim cepat hanya cocok sebagai tambahan kecil, jadi sesuai aturan ia dicatat dulu tanpa uang sebagai mesin D.

Retest yang ditahan sampai jam tutup paling dekat dengan lulus: +0,182R per trade, tapi t 3,4 dari syarat 3,5. Hasilnya sering searah dengan A dan B (korelasi 0,55), dan kalau digabung, penurunan terdalam naik dari 34R menjadi 68R.

## 12. Antrean

| Ide | Keadaan |
|---|---|
| Ikut lonjakan 5 menit di BTC, pegang satu jam | t 2,2 dari syarat 3. Uji lagi kalau datanya bertambah, dengan aturan yang sama persis |
| ETH uang asli | menunggu spread di bawah 4 per 10.000 harga |
| Mesin C uang asli | menunggu 6 bulan hasil hitungan yang positif |
| Mesin D uang asli | dicatat sejak 25 Desember 2026. Syaratnya di [PLAN.md bagian 9](PLAN.md#9-tahap) |
| Retest M5 ditahan sampai jam tutup | t 3,4 dari syarat 3,5. Uji lagi kalau datanya bertambah, dengan aturan yang sama persis |
| Beli saat indeks AS turun beberapa hari | menang 71%, t 3,3, tapi butuh modal sekitar 10.600 USC, dan pada tujuh indeks sekaligus sedikit di bawah syarat lulus |
| Emas, sesi New York | butuh sekitar 3.640 USC, dan harus lulus ulang dengan aturan mesin A yang sekarang |

## 13. Mengulang sendiri

```
.venv\Scripts\python -m pip install -e ".[research,dev]"
.venv\Scripts\sal download BTCUSDT 2018-01 2021-12
.venv\Scripts\sal download BTCUSDT 2022-01 2026-11

rem backtest lengkap, sekitar 15 detik
.venv\Scripts\sal backtest data\minutes\BTCUSDT-2018-01-2021-12.parquet data\minutes\BTCUSDT-2022-01-2026-11.parquet --spread-bps 1.358 --balance 100000

rem bandingkan mesin bot dengan mesin pembanding, trade demi trade
.venv\Scripts\python research\check_parity.py BTC

rem tanya AI tentang 30 sinyal lama, sekitar Rp30 sampai Rp100. Butuh NUSAGATE_KEY
.venv\Scripts\python research\ai_check.py 30

rem tabel modal, simulasi 12 bulan, dan garis berhenti
.venv\Scripts\python research\money.py AB

rem scalping, dan entry bot yang ditutup menurut jam
.venv\Scripts\python research\scalping.py BTC
.venv\Scripts\python research\holding.py

rem SNR saja dengan klaim cepat, lalu perbandingannya dengan mesin A dan B
.venv\Scripts\python research\snr_claim.py BTC
.venv\Scripts\python research\snr_claim.py BUKU
```

Angka `sal backtest` sedikit berbeda dari tabel di atas karena ikut menghitung Januari 2018.
