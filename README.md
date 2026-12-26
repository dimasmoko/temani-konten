# temani-konten

Antrean posting otomatis Instagram @temani.rintisan.

- `video/` : file video reel
- `jadwal.json` : daftar reel, caption, waktu tayang (zona waktu ditulis jelas, mis. +08:00 = WITA), dan status (`menunggu` / `tayang` / `gagal`)
- `posting.py` : skrip yang mengunggah dan menerbitkan reel lewat Instagram Graph API
- `.github/workflows/posting.yml` : menjalankan skrip setiap 10 menit

Token disimpan sebagai secret `IG_TOKEN`, tidak pernah ditulis di repo ini.
