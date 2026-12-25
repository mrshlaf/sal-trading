# Operasi

1. [Yang dibutuhkan](#1-yang-dibutuhkan)
2. [Buat akun demo](#2-buat-akun-demo)
3. [Pasang di Windows](#3-pasang-di-windows)
4. [Hubungkan Telegram](#4-hubungkan-telegram)
5. [Periksa dan jalankan](#5-periksa-dan-jalankan)
6. [Kebiasaan harian](#6-kebiasaan-harian)
7. [Halaman pantau](#7-halaman-pantau)
8. [Pasang di VPS Ubuntu](#8-pasang-di-vps-ubuntu)
   - [Pantauan server](#pantauan-server)
   - [Simulasi di terminal bot lain](#simulasi-di-terminal-bot-lain)
9. [Pindah ke uang asli](#9-pindah-ke-uang-asli)
10. [Memperbarui dan cadangan](#10-memperbarui-dan-cadangan)
11. [Kalau ada masalah](#11-kalau-ada-masalah)

## 1. Yang dibutuhkan

- Komputer Windows yang **menyala terus**, atau VPS. Matikan mode tidur di Settings → System → Power.
- [Python](https://www.python.org/downloads/) 3.11 atau lebih baru.
- MetaTrader 5 dari Exness.
- Akun Telegram.

Kalau komputer mati, SL tetap dijaga server broker. Tapi posisi tidak ditutup pada jam tutup sampai bot hidup lagi, dan sinyal yang terlewat tidak dikejar.

## 2. Buat akun demo

[Menurut Exness](https://get.exness.help/hc/en-us/articles/360010683800-Are-demo-accounts-available-for-all-account-types), akun Standard Cent tidak punya versi demo. Jadi latihannya memakai demo **Standard** dengan saldo yang disamakan:

1. Masuk ke Personal Area Exness, buka tab Demo, lalu buat akun baru.
2. Pilih **Standard**, **MT5**, mata uang **USD**.
3. Isi saldo awal **1500**. Lot 0,01 di akun demo 1.500 USD punya risiko yang sama persis, dalam persen, dengan lot 0,01 di akun cent 1.500 USC.
4. Login ke akun itu di MT5: File → Login to Trade Account.

Simbolnya bernama `BTCUSDm`, sedangkan di akun cent `BTCUSDc`. Bot mencarinya sendiri. Rupiah di laporan demo sengaja dihitung seolah-olah saldonya USC.

## 3. Pasang di Windows

```
git clone https://github.com/mrshlaf/sal-trading.git
cd sal-trading
install.bat
```

Tidak punya git? Unduh ZIP dari halaman GitHub, ekstrak, lalu klik dua kali `install.bat`.

Di MT5, nyalakan tombol **Algo Trading** di bagian atas. Di Tools → Options → Expert Advisors, pastikan pilihan yang mematikan trading lewat Python **tidak** dicentang.

Kalau di komputer yang sama ada bot lain, pasang **terminal MT5 kedua** di folder lain dan isi `MT5_PATH` di `.env.demo`. Satu terminal hanya bisa login ke satu akun.

## 4. Hubungkan Telegram

1. Buka [@BotFather](https://t.me/BotFather), ketik `/newbot`, dan ikuti langkahnya. Pakai bot **baru**: satu token tidak bisa dipakai dua program.
2. Jalankan `.venv\Scripts\sal telegram`, lalu tempel tokennya. Tokennya tidak akan terlihat di layar.
3. Kirim angka enam digit yang muncul ke bot barumu.

Setelah itu bot hanya menuruti akun Telegram-mu. Pesan dari orang lain diabaikan. Untuk mencoba lagi kapan saja: `.venv\Scripts\sal telegram --test`

## 5. Periksa dan jalankan

```
.venv\Scripts\sal check
```

Perintah ini memeriksa pengaturan, Telegram, akun, tombol Algo Trading, riwayat harga, spread, dan ukuran lot. Ia tidak pernah mengirim order. Kalau semua baris OK, klik dua kali `start.bat`.

Supaya bot jalan sendiri setiap Windows menyala: tekan Win+R, ketik `shell:startup`, lalu taruh shortcut MT5 dan `start.bat` di folder itu.

`start.bat` menghidupkan lagi bot yang mati karena error. Menghentikannya dengan benar: tekan Ctrl+C di jendelanya.

## 6. Kebiasaan harian

| Kapan | Yang dilihat |
|---|---|
| Setiap pagi, laporan 06.00 WIB | "Sinyal bot cocok dengan hitung ulang" harus ✓, "Catatan error" harus "tidak ada" |
| Hari kerja 22.45 WIB, Kabar malam | entry hari ini, yang sedang ditunggu, sisa batas rugi, dan keadaan server |
| Sabtu pagi, rekap mingguan | "Masih wajar?", dan selisih nyata dengan hitungan |
| Awal bulan | rekap bulanan. Tekan 📈 Audit CSV kalau mau mengolahnya di Excel |

Kalau Kabar malam **dan** laporan pagi sama-sama tidak datang, berarti VPS atau komputernya mati. Itu satu-satunya hal yang tidak bisa dikabari bot sendiri. SL tetap dijaga broker.

Selain itu, biarkan bot bekerja. Menutup posisi untung lebih awal terasa enak, tapi justru membuang trade yang menghasilkan hampir semua keuntungan.

Isi folder `runtime/<profil>/`:

| File | Isinya |
|---|---|
| `journal.sqlite` | semua sinyal, trade, dan hitungan. Jangan dihapus |
| `logs/sal.log`, `logs/error.log` | catatan jalan dan catatan error |
| `backups/` | salinan jurnal harian, 30 hari terakhir |
| `exports/` | hasil `sal export`, termasuk `ai.csv` berisi semua jawaban AI |
| `heartbeat.json` | tanda bot masih hidup |
| `server-check.json` | hasil terakhir [pantauan server](#pantauan-server) |

## 7. Halaman pantau

```
.venv\Scripts\sal dashboard
```

Buka http://127.0.0.1:8787. Isinya: ekuitas, hasil hari ini, posisi terbuka, yang sedang ditunggu bot, grafik, trade, sinyal beserta jawaban AI, dan catatan error. Halaman ini hanya bisa dilihat. Tidak ada tombol yang mengubah bot, dan ia diperbarui sendiri tiap 15 detik.

Tanpa pengaturan tambahan, halaman hanya bisa dibuka dari komputer itu sendiri.

### Dari HP, lewat internet

Halaman bot di VPS bisa dibuka dari mana saja lewat HTTPS dan sandi. Domain tidak wajib, karena Let's Encrypt juga memberi sertifikat untuk alamat IP. Jalankan di VPS, dan ganti `ALAMAT` dengan IP atau domainnya:

```bash
# 1. Sertifikat gratis. Berlaku 6 hari dan diperpanjang otomatis. Port 80 harus terbuka.
sudo apt install -y nginx && sudo rm -f /etc/nginx/sites-enabled/*
sudo snap install --classic certbot
sudo mkdir -p /var/www/sal-acme
echo 'server { listen 80 default_server; root /var/www/sal-acme; }' | sudo tee /etc/nginx/sites-enabled/sal-web
sudo systemctl reload nginx
sudo certbot certonly --webroot -w /var/www/sal-acme --cert-name sal-web \
  --ip-address ALAMAT --preferred-profile shortlived --deploy-hook "systemctl reload nginx"
# Untuk domain: ganti baris terakhir dengan  -d ALAMAT --deploy-hook "systemctl reload nginx"

# 2. Sandi baru, dikirim ke chat Telegram bot
python3 -m sal.cli web-password --profile live --send https://ALAMAT:80

# 3. Halaman dan nginx
sudo cp deploy/sal-web@.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now sal-web@live
sed 's/ALAMAT/IP_ATAU_DOMAIN/' deploy/nginx-halaman.conf | sudo tee /etc/nginx/sites-available/sal-web >/dev/null
sudo ln -sf /etc/nginx/sites-available/sal-web /etc/nginx/sites-enabled/sal-web
sudo nginx -t && sudo systemctl reload nginx
sudo certbot renew --dry-run        # perpanjangan otomatisnya jalan?
```

`sudo rm -f /etc/nginx/sites-enabled/*` menutup situs lain di nginx itu. Lewati kalau ada situs yang masih dipakai.

- **Alamat:** `https://ALAMAT:80`. Kalau port 443 dibuka di firewall VPS, `https://ALAMAT` juga jalan.
- **Sandi:** dibuat acak, dan yang disimpan di VPS hanya sidiknya. Sekali masuk berlaku 30 hari. Lima kali salah dari alamat yang sama, harus menunggu 15 menit.
- **Ganti sandi:** jalankan lagi langkah 2. Sandi lama dan semua yang sedang masuk langsung tidak berlaku.
- **Menutup halaman:** `sudo systemctl disable --now sal-web@live`. Bot tidak terpengaruh.

## 8. Pasang di VPS Ubuntu

> Yang sudah dicoba di VPS sungguhan baru [simulasi](#simulasi-di-terminal-bot-lain). Pemasangan Wine dan terminal baru di bawah ini **belum pernah dicoba**. Skripnya sudah diperiksa, tapi siapkan waktu untuk memperbaiki hal kecil. Kalau VPS itu juga menjalankan bot lain, jangan memakai terminal atau Wine prefix milik bot itu.

MT5 adalah program Windows, jadi di Linux ia jalan di dalam Wine. Contoh ini memakai pengguna `ubuntu`, folder `/home/ubuntu/sal-trading`, dan Wine prefix sendiri di `~/.wine-sal`.

```bash
# 1. Wine dan layar virtual. Lewati yang sudah ada. Cek memori: butuh sekitar 1 GB kosong.
free -h
sudo apt install -y wine xvfb
export DISPLAY=:99 WINEPREFIX=~/.wine-sal WINEDEBUG=-all
pgrep Xvfb || (Xvfb :99 -screen 0 1280x800x24 &)

# 2. Kode
git clone https://github.com/mrshlaf/sal-trading.git ~/sal-trading && cd ~/sal-trading

# 3. Python 3.12 untuk Windows (unduh "Windows installer 64-bit" dari python.org) dan paketnya
wine ~/python-3.12.*-amd64.exe /quiet InstallAllUsers=0
PY=$(ls ~/.wine-sal/drive_c/users/*/AppData/Local/Programs/Python/Python312/python.exe)
wine "$PY" -m pip install MetaTrader5 tzdata truststore

# 4. MT5 dari Exness (unduh pemasangnya dari Personal Area)
wine ~/exness5setup.exe /auto

# 5. Pengaturan
cp .env.example .env.demo && chmod 600 .env.demo && nano .env.demo
```

Isi `.env.demo` di VPS:

```
MT5_LOGIN=...
MT5_PASSWORD=...
MT5_SERVER=Exness-MT5Trial...
MT5_PATH=C:\Program Files\MetaTrader 5 EXNESS\terminal64.exe
MT5_DEDICATED=1
```

`MT5_DEDICATED=1` mengizinkan bot login sendiri di terminal itu. Bot tetap menolak mengganti akun yang masih punya posisi terbuka. Cek lokasi `terminal64.exe` yang sebenarnya, karena nama foldernya bisa berbeda.

```bash
# 6. Coba dulu
deploy/run.sh demo check
deploy/run.sh demo telegram        # kalau ketikan token tidak terbaca di Wine, simpan dulu di file,
                                   # tambahkan --token-file NAMA_FILE, lalu hapus file itu

# 7. Pasang sebagai layanan, lengkap dengan penjaganya
sudo cp deploy/*.service deploy/*.timer /etc/systemd/system/
sudo install -m 755 deploy/watchdog.sh /usr/local/sbin/sal-watchdog
sudo systemctl daemon-reload
sudo systemctl enable --now sal-trading@demo sal-watchdog@demo.timer
journalctl -u sal-trading@demo -f
```

`sal-server-check` belum dinyalakan di sini, karena perlu diisi dulu. Lihat [pantauan server](#pantauan-server).

Layar virtual harus hidup lagi setelah VPS dinyalakan ulang. File layanan menunggu `mt5-display.service`; kalau layanan layarmu bernama lain, ganti di `sal-trading@.service`.

### Pantauan server

Bot mengabari semua yang ia lakukan, tapi tidak bisa mengabari kalau ia sendiri yang macet. Karena itu ada pemeriksa terpisah di VPS. Ia jalan tiap 10 menit, tidak bergantung pada bot, dan tidak butuh komputer di rumah menyala.

| Yang diperiksa | Kapan dikabari |
|---|---|
| Bot | diam lebih dari 10 menit, padahal penjaganya sudah menghidupkan ulang di menit ke-5 |
| Layanan | ada yang tidak jalan atau gagal. Yang sengaja dimatikan dengan `systemctl disable` tidak dihitung |
| Halaman pantau | tidak menjawab, atau sertifikatnya habis kurang dari 36 jam lagi |
| Disk dan memori | disk tersisa di bawah 10%, memori di bawah 200 MB |
| Jam server | tidak tersinkron |
| Cadangan jurnal | yang terbaru lebih tua dari 30 jam |

```bash
sudo cp deploy/sal-server-check@.* /etc/systemd/system/
sudo systemctl edit sal-server-check@live.service      # isi seperti di bawah
sudo systemctl enable --now sal-server-check@live.timer
```

```
[Service]
Environment="SAL_UNITS=sal-trading@live sal-web@live sal-watchdog@live.timer mt5-display mt5-terminal nginx fail2ban"
Environment="SAL_PAGE=https://ALAMAT:80"
```

- Pesan pertamanya "Pantauan server aktif". Sesudah itu ia hanya bicara kalau ada yang rusak, mengulang tiap 12 jam selama belum beres, dan memberi tahu kalau sudah beres. Gangguan yang hilang sendiri dalam 10 menit tidak dikabari.
- Ia hanya membaca. Yang menghidupkan ulang tetap systemd dan penjaga bot.
- Bot balik menjaga pemeriksa ini: baris "Server" di Kabar malam memberi tahu kalau ia berhenti.
- Lihat kapan saja, tanpa mengirim pesan: `python3 -m sal.cli server-check --profile live`

### Simulasi di terminal bot lain

Kalau terminal di VPS sudah dipakai bot lain, juga yang login ke akun uang asli, bot ini bisa ikut **membaca** harga dari terminal itu tanpa password. Posisi dan saldonya virtual: entry, SL, jam tutup, laporan, dan semua tombol Telegram bekerja seperti biasa, tapi tidak ada order yang dikirim. Setiap transaksi virtual membayar spread asli dan slip yang sama dengan backtest. Selain itu, semua perintah order ditolak di sambungan MT5-nya.

Ini satu-satunya keadaan di mana Wine prefix bot lain boleh dipakai, karena Python harus satu prefix dengan terminalnya. Isi `.env.simulasi`:

```
TELEGRAM_TOKEN=...
TELEGRAM_CHAT_ID=...
MT5_LOGIN=...        # nomor akun yang sedang login, sebagai pengaman
MT5_PATH=C:\Program Files\MetaTrader 5 EXNESS\terminal64.exe
```

Jangan isi `MT5_PASSWORD` atau `MT5_DEDICATED`. Lalu:

```bash
SAL_WINEPREFIX=~/.wine-mt5 deploy/run.sh simulasi check
sudo cp deploy/sal-simulasi.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now sal-simulasi
```

Saldo dan posisi virtual disimpan di `runtime/simulasi/paper.json`. Yang **tidak** diukur simulasi: slip order sungguhan, slip SL di broker, dan order yang ditolak. Jadi sebelum uang asli tetap perlu akun demo.

## 9. Pindah ke uang asli

Hanya setelah semua syarat di [PLAN.md bagian 9](PLAN.md#9-tahap) terpenuhi.

1. Pakai akun **Standard Cent** sendiri untuk bot ini, dengan modal 1.200 sampai 1.800 USC.
2. Pasang terminal MT5 terpisah, login ke akun itu, dan isi `MT5_PATH` serta `MT5_LOGIN` di `.env.live`. Telegram juga perlu diisi lagi: `sal telegram --profile live`. Pakai token yang berbeda dari demo kalau keduanya jalan bersamaan.
3. `sal check --profile live`. Di tahap ini bot masih terkunci dan hanya mencatat sinyal. Biarkan jalan begitu beberapa hari.
4. Buka kunci pertama: tulis `armed = true` di `config/live.local.toml`. File `.local.toml` menimpa file aslinya dan tidak ikut ke GitHub.
5. Buka kunci kedua: `LIVE_CONFIRM=<nomor akun>` di `.env.live`.
6. Jalankan ulang: `start.bat live`

### Menyalakan verifikasi AI

Di `config/live.toml` AI sudah menyala, jadi `NUSAGATE_KEY=<API key NusaGate>` wajib ada di `.env.live`. Tanpa itu bot menolak jalan. `sal check --profile live` mengirim satu pertanyaan percobaan, sekitar Rp1. Mematikan, mengganti batas biaya, dan semua pengaturan lain dijelaskan di [AI.md](AI.md).

### Berbagi akun dan terminal dengan bot lain

Bisa, karena tiap bot hanya mengurus posisi dengan nomor magic miliknya. Tapi risikonya bertumpuk, dan dua hal perlu diatur:

- `shared_account = true` di `config/live.local.toml`: batas rugi harian hanya menghitung posisi bot ini. Rem drawdown 15% tetap melihat seluruh akun.
- Di VPS, layanannya harus ikut terminal bersama itu:

```bash
sudo install -Dm 644 deploy/terminal-bersama.conf /etc/systemd/system/sal-trading@live.service.d/terminal-bersama.conf
sudo systemctl daemon-reload
sudo systemctl enable --now sal-trading@live sal-watchdog@live.timer
sudo systemctl add-wants mt5-terminal.service sal-trading@live.service
```

Mengunci lagi cukup dengan salah satu kunci. Posisi yang sudah terbuka tetap dijaga sampai ditutup.

## 10. Memperbarui dan cadangan

- **Memperbarui di Windows:** hentikan bot, klik dua kali `update.bat`, lalu `start.bat`. Skrip itu menolak lanjut kalau ada tes yang gagal.
- **Memperbarui di VPS:** `git pull`, lalu `sudo systemctl restart sal-trading@demo`. Kalau file di `deploy/` berubah, salin lagi ke `/etc/systemd/system/` dan jalankan `sudo systemctl daemon-reload`.
- **Cadangan:** jurnal disalin setiap pagi ke `backups/`. Sesekali salin folder itu ke tempat lain.
- **Pindah komputer:** hentikan bot lama, salin folder `runtime/` dan file `.env.*`, lalu jalankan di tempat baru. Jangan pernah menjalankan dua bot untuk akun yang sama.

## 11. Kalau ada masalah

| Pesan | Artinya dan obatnya |
|---|---|
| `MetaTrader 5 x64 not found` | MT5 belum terpasang, atau `MT5_PATH` salah |
| `Algo Trading mati` | tekan tombol Algo Trading di MT5 sampai hijau |
| `Terminal ini sedang login ke akun …` | `MT5_LOGIN` berbeda dengan akun di terminal. Login ke akun yang benar, atau pakai terminal terpisah |
| `Profil ini hanya untuk akun DEMO` | terminal sedang login ke akun uang asli. Bot sengaja menolak |
| `riwayat M15 baru … hari` | buka chart M15 simbol itu, tahan tombol Home sampai riwayatnya termuat, lalu coba lagi |
| `Simbol … tidak ada` | simbol itu tidak tersedia di akun ini. Cek Market Watch, atau hapus dari `config/` |
| `Jurnal ini milik akun …` | akun diganti. Pindahkan `runtime/<profil>` ke tempat lain supaya bot mulai dengan jurnal baru |
| `Bot dengan profil ini sudah jalan` | ada jendela bot lain yang masih terbuka |
| `token ini sedang dipakai program lain` | dua program memakai token Telegram yang sama. Buat bot baru di @BotFather |
| Telegram `jaringan: …` terus-menerus | internet, atau antivirus yang mengganti sertifikat. Isi `SAL_CA_BUNDLE` dengan file sertifikatnya |
| `Jam server broker lebih maju …` | jam komputer salah. Nyalakan sinkronisasi waktu di Windows |
| `NUSAGATE_KEY belum ada` | isi `NUSAGATE_KEY` di `.env.<profil>`, atau tulis `[ai] enabled = false` di `config/<profil>.local.toml` |
| `AI TIDAK MENJAWAB` terus-menerus | NusaGate sedang gangguan, saldonya habis, atau API key salah (`HTTP 401`). Coba `sal check`. Kalau mau tetap trading tanpa AI, lihat [AI.md](AI.md#pengaturan) |
| `⚠️ Layanan … tidak jalan` atau `Layanan gagal …` | dari [pantauan server](#pantauan-server). Sebabnya ada di `journalctl -u NAMA_LAYANAN -n 50` |
| `⏭️ Sinyal tidak jadi entry` | ada sinyal, tapi entry dibatalkan. Alasannya tertulis. Kalau "spread terlalu lebar" sering muncul, cek `sal census` |
| Tidak ada entry seharian | tekan 🔎 Cek Kenapa Ga Entry. Hari tanpa entry sama sekali memang jarang, sekitar 1 dari 100 |
| Bot mati, posisi masih terbuka | `sal panic` menutup semua posisi bot langsung ke MT5. Kalau itu pun gagal, tutup dari aplikasi MT5 di HP |
