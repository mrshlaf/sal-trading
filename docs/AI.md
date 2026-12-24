# Verifikasi AI

Tepat sebelum mengirim order, bot meminta pendapat kedua dari sebuah model AI lewat NusaGate. AI hanya bisa menjawab **setuju** atau **menolak**. SL, lot, dan jam tutup tetap dari aturan di [STRATEGI.md](STRATEGI.md).

Aktif di profil `live` sejak 24 Desember 2026. Profil `demo` dan `simulasi` tidak memakainya.

## Alurnya

1. Mesin A atau B memberi sinyal saat bar M15 tutup.
2. Semua aturan diperiksa dulu: jam, posisi ganda, rem akun, spread, jarak SL, dan ukuran lot. Sinyal yang gugur di sini tidak ditanyakan, jadi tidak ada biaya.
3. Angka pasarnya dikirim ke AI. Biasanya dijawab dalam 1 sampai 2 detik. Kalau 12 detik tidak ada jawaban, ditanya lagi, paling banyak 3 kali.
4. **Setuju:** semua aturan diperiksa sekali lagi dengan harga terbaru, lalu order dikirim. Alasannya muncul di kartu OPEN POSITION.
5. **Menolak:** tidak ada order. Telegram mengirim kartu AI MENOLAK SINYAL beserta alasannya.
6. **Tidak menjawab, atau batas biaya habis:** sinyal dilewati, dan Telegram memberi tahu. Ini bisa diubah, lihat `without_answer`.

Pertanyaan berjalan di jalur terpisah. Selama menunggu, bot tetap menjaga posisi, SL, dan jam tutup setiap detik.

## Yang dikirim ke AI

Hanya angka pasar: nama simbol, arah, jenis sinyal, jam New York, sisa jam sampai tutup, jarak SL, spread, tren H1, EMA9 terhadap EMA21, bentuk bar terakhir, gerak 1, 4, dan 24 jam, dan jarak ke level berikutnya.

Yang **tidak** dikirim: nomor akun, saldo, lot, nama, dan hasil trading.

## Biaya

- Modelnya `deepseek-v4.1-flash`, sekitar **Rp1 per pertanyaan** yang langsung dijawab.
- Batasnya **Rp200 per hari**. Harinya memakai UTC, jadi hitungan mulai lagi jam 07.00 WIB.
- Pertanyaan yang tidak dijawab dihitung Rp5, karena mungkin tetap ditagih. Sebelum bertanya bot menyisihkan Rp15, jadi catatannya tidak pernah melewati batas.
- Dengan 1 sampai 3 sinyal per hari, pemakaian biasa hanya beberapa rupiah.
- Pemakaian hari ini terlihat di 📊 Status Akun.

Batas ini milik bot, bukan milik akun NusaGate. Program lain yang memakai API key yang sama tidak ikut dihitung, begitu juga `sal check` dan `research/ai_check.py`.

## Pengaturan

Bagian `[ai]` di `config/live.toml`. Untuk mengubahnya di satu komputer saja, tulis di `config/live.local.toml`.

| Nama | Bawaan di live | Artinya |
|---|---|---|
| `enabled` | `true` | nyala atau mati |
| `model` | `deepseek-v4.1-flash` | model di NusaGate |
| `url` | alamat NusaGate | alamat lain yang memakai format chat completions juga bisa |
| `daily_limit_idr` | `200` | batas rupiah per hari UTC |
| `timeout_s` | `12` | batas tunggu tiap percobaan, dalam detik |
| `without_answer` | `"skip"` | kalau AI tidak menjawab: `"skip"` melewati sinyal, `"trade"` tetap masuk menurut aturan |

API key-nya `NUSAGATE_KEY` di `.env.live`. Key itu tidak pernah ditulis ke log, Telegram, atau GitHub.

Mematikan AI: tulis ini di `config/live.local.toml`, lalu jalankan ulang bot.

```toml
[ai]
enabled = false
```

## Menilai apakah AI membantu

Belum ada bukti AI menambah untung. Strateginya hidup dari sedikit trade yang untung besar, jadi satu penolakan yang salah bisa mahal. Karena itu setiap jawaban dicatat bersama hasil sinyal itu menurut aturan, termasuk sinyal yang ditolak.

Laporan harian, mingguan, dan 🏆 Kinerja menampilkan baris seperti ini (angka contoh):

```
🤖 AI setuju 28 (+6,40R), tolak 5 (-2,10R), biaya Rp35
```

- Angka R di **tolak minus:** AI menghindarkan rugi. Bagus.
- Angka R di **tolak plus:** AI membuang untung. Kalau tetap begitu setelah sekitar 30 penolakan, matikan saja.

Hasil sinyal hari ini baru dihitung besok pagi, jadi sebelum itu angka R-nya belum muncul. Rinciannya ada di `ai.csv` dari 📈 Audit CSV.

## Sudah diuji

Uji pada 30 sinyal lama menemukan satu kesalahan yang sudah diperbaiki: AI salah membaca sinyal jual. Sekarang ia jarang menolak, dan itu memang tujuannya: menahan sinyal yang jelas bermasalah, bukan memilih-milih. Rinciannya di [RISET.md bagian 9](RISET.md#9-verifikasi-ai).

Kodenya di `sal/runtime/advisor.py`, pertanyaannya ada di `PROMPT` di file yang sama, dan tesnya di `tests/test_ai.py`.
