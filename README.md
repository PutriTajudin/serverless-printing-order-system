# Serverless Printing Order System
 
- **Nama:** Putri Tajudin
- **NIM:** 24/535824/TK/59469
- **Mata kuliah:** Cloud Computing (individual project)
- **Tahap:** Week 14 (Final Submission)
- **Track:** Track C — Serverless Architecture
- **Use case:** Simple Orders
- **Video demo:** [Demo](https://drive.google.com/file/d/1xvwu2i7SC-zs0vfmZ3EM5r6uS0EU6O02/view?usp=sharing)
- **Bukti pengujian AWS:** dilampirkan pada paket pengumpulan (dokumen Testing Evidence). Ringkasannya ada di bagian [Hasil pengujian AWS](#hasil-pengujian-aws).
 
## Gambaran proyek
 
Serverless Printing Order System adalah REST API untuk mengelola pesanan cetak. Pengguna membuat pesanan, mengunggah PDF, memperoleh estimasi biaya berdasarkan jumlah halaman dan spesifikasi cetak, lalu memperbarui status pesanan. Postman digunakan sebagai client untuk pengujian dan demonstrasi.
 
## Arsitektur akhir
 
![Arsitektur as-built Week 14](docs/architecture-week14.png)
 
Postman mengirim request HTTPS dengan header `x-api-key` ke Function URL. OrderAPI menyimpan metadata di `orders/{orderId}.json` dan menerbitkan presigned POST atau GET untuk transfer PDF langsung dengan S3. Upload ke `uploads/{orderId}.pdf` memicu PDFProcessor secara asinkron. Processor membaca PDF dan menyimpan hasil validasi serta estimasi biaya pada JSON pesanan.
 
| Layanan atau komponen AWS | Fungsi |
|---|---|
| AWS Lambda — OrderAPI | Routing, validasi API key, CRUD, transisi status, dan penerbitan presigned request |
| AWS Lambda — PDFProcessor | Validasi PDF, penghitungan halaman dan biaya, serta penyimpanan hasil |
| Lambda Function URL | Endpoint HTTPS untuk OrderAPI |
| Amazon S3 | Penyimpanan privat untuk JSON pesanan dan dokumen PDF |
| S3 Event Notification | Memicu PDFProcessor setelah PDF dibuat di prefix `uploads/` |
| IAM LabRole | Execution role bawaan Sandbox untuk kedua Lambda |
| Amazon CloudWatch Logs | Log eksekusi dan diagnosis kedua Lambda |
 
## Fitur dan endpoint
 
API menyediakan CRUD pesanan, unggah dan unduh PDF, pemrosesan dokumen, estimasi biaya, perubahan status, dan pembatalan. Setiap request ke Function URL membutuhkan `x-api-key`.
 
| Method | Path | Respons sukses |
|---|---|---|
| GET | `/` | `200` dengan status layanan |
| POST | `/orders` | `201` dengan pesanan, form upload S3, dan header `Location` |
| GET | `/orders` | `200` dengan array pesanan |
| GET | `/orders/{id}` | `200` dengan detail pesanan |
| PATCH | `/orders/{id}` | `200` dengan pesanan setelah diedit |
| DELETE | `/orders/{id}` | `204` setelah penghapusan JSON dan PDF jika tersedia |
| PATCH | `/orders/{id}/status` | `200` dengan status pesanan terbaru |
| GET | `/orders/{id}/download` | `200` dengan presigned GET dan header `If-Match` |
 
Contoh body `POST /orders` dengan `Content-Type: application/json`
 
```json
{
  "customerName": "Pelanggan Uji",
  "fileName": "contoh.pdf",
  "paperSize": "A4",
  "printType": "BW",
  "copies": 1
}
```
 
`fileSize` dan `contentType` adalah metadata opsional saat membuat pesanan. Jika dikirim, `fileSize` harus dalam rentang 1–10.485.760 byte dan `contentType` harus `application/pdf`. Skenario Postman lengkap tersedia di [panduan demonstrasi](docs/deployment-plan.md#demonstrasi-postman).
 
## Aturan bisnis dan tarif
 
- Satu key PDF digunakan per pesanan. PDF harus dapat dibaca, tidak terenkripsi, berukuran 1 byte–10 MiB, dan memiliki 1–200 halaman. Status dokumen bergerak dari `WaitingUpload` ke `Processing`, kemudian `Processed` atau `Rejected`.
- Transisi pesanan adalah `Pending → Processing → Ready → Completed`. Masuk ke `Processing` memerlukan PDF yang berhasil diproses dan masih tersedia. Dari `Pending`, pesanan dapat dibatalkan ke `Cancelled` dengan data tetap tersimpan. `Completed` dan `Cancelled` adalah status akhir.
- Edit dan hapus hanya berlaku untuk pesanan `Pending`. Setelah PDF mulai diproses, metadata file tidak dapat diedit. Perubahan spesifikasi setelah PDF berhasil diproses menghitung ulang biaya. Jumlah salinan harus bilangan bulat positif.
- Total biaya = jumlah halaman × jumlah salinan × tarif per halaman.
 
| Ukuran | Hitam putih (`BW`) | Warna (`Color`) |
|---|---:|---:|
| A4 | Rp500 | Rp1.500 |
| F4 | Rp600 | Rp1.800 |
 
## Struktur repository
 
| Path | Isi |
|---|---|
| [backend/order_api/](backend/order_api/) | Handler OrderAPI dan daftar dependensi |
| [backend/pdf_processor/](backend/pdf_processor/) | Handler PDFProcessor dan daftar dependensi |
| [backend/order_rules.py](backend/order_rules.py) | Batas PDF, tarif, dan formula biaya bersama |
| [tests/test_order_api.py](tests/test_order_api.py) | Pengujian lokal dengan S3 dalam memori dan PDF sintetis |
| [docs/deployment-plan.md](docs/deployment-plan.md) | Packaging, deployment manual, Postman, dan cleanup |
| [docs/architecture-week14.png](docs/architecture-week14.png) | Diagram as-built |
| [docs/week12-archive.md](docs/week12-archive.md) | Rancangan dan pengujian awal, termasuk rujukan ke artefak Week 12 |
 
## Langkah deployment
 
Ringkasan langkah deployment di AWS Academy Sandbox (`us-east-1`). Perintah build ZIP dan konfigurasi lengkap ada di [panduan packaging dan AWS Console](docs/deployment-plan.md#paket-lambda).
 
1. **Build paket Lambda.** Bangun `week14_order_api.zip` dan `week14_pdf_processor.zip` dari source dengan Python 3.11 (dependensi dipaketkan bersama handler).
2. **Buat bucket S3.** Aktifkan Block Public Access, lalu buat prefix `orders/` dan `uploads/` pada bucket yang sama.
3. **Buat dua fungsi Lambda.** `OrderAPI` dan `PDFProcessor` dengan Python 3.11, x86_64, handler `lambda_function.lambda_handler`, execution role `LabRole`, lalu unggah ZIP masing-masing. `OrderAPI` memakai 128 MB dan timeout 10 detik, `PDFProcessor` memakai 256 MB dan timeout 30 detik.
4. **Atur environment variable.** `BUCKET_NAME` pada kedua Lambda dan `API_KEY` hanya pada `OrderAPI`.
5. **Buat Function URL** untuk `OrderAPI` dengan auth type `NONE`. API key diperiksa oleh kode Lambda melalui header `x-api-key`.
6. **Pasang S3 Event Notification** untuk `s3:ObjectCreated:*` dengan prefix `uploads/` dan suffix `.pdf`, dengan tujuan `PDFProcessor`.
7. **Uji dengan Postman** mengikuti [panduan demonstrasi](docs/deployment-plan.md#demonstrasi-postman).
 
## Dependensi, deployment, dan pengujian
 
Gunakan Python 3.11. Kedua Lambda memakai `boto3==1.44.11` dan `botocore==1.44.11`. PDFProcessor juga memakai `pypdf==7.1.1`. Build ulang ZIP dari source menggunakan [panduan packaging dan AWS Console](docs/deployment-plan.md#paket-lambda). Sesi AWS Academy Sandbox dan Postman diperlukan untuk demonstrasi deployment.
 
Jalankan dari root repository di environment Python lokal.
 
```powershell
python -m pip install -r backend/pdf_processor/requirements.txt
python -B -m unittest discover -s tests -p test_order_api.py -v
```
 
Suite lokal memakai pengganti S3 dan tidak mengakses AWS. Screenshot dan log pengujian AWS Sandbox tidak disimpan di repository. Keduanya dilampirkan pada dokumen Testing Evidence di paket pengumpulan, dan alur lengkapnya didemonstrasikan pada [video demo](https://drive.google.com/file/d/1xvwu2i7SC-zs0vfmZ3EM5r6uS0EU6O02/view?usp=sharing).
 
## Hasil pengujian AWS
 
Pengujian dilakukan pada deployment di AWS Academy Sandbox (`us-east-1`) dengan Postman. Bukti berupa screenshot dan log ada pada dokumen Testing Evidence.
 
| Kategori | Skenario | Hasil |
|---|---|---|
| Fungsi API | `GET /orders`, `GET /orders/{id}`, `PATCH /orders/{id}`, `GET /orders/{id}/download` | `200`; detail menampilkan PDF `Processed`, 5 halaman, dan biaya Rp5.000 (5 halaman × 2 salinan × Rp500) |
| Fungsi API | Edit pesanan `Pending` ke Color dan 3 salinan | Biaya dihitung ulang menjadi Rp22.500 (5 × 3 × Rp1.500) |
| Alur PDF | Upload melalui presigned POST ke `uploads/`, lalu unduh melalui presigned GET | Upload `204`; unduh `200`; PDFProcessor terpicu otomatis |
| Status | `Pending → Processing → Ready → Completed` | Semua transisi `200` |
| Hapus | `DELETE` pesanan `Pending`, lalu `GET` pesanan yang sama | `204`, kemudian `404` |
| Persistensi | Objek `orders/{id}.json` dan `uploads/{id}.pdf` di bucket S3 | Data pesanan dan PDF tersimpan sebagai objek di S3 |
| Keamanan | Request tanpa `x-api-key` | `401` dengan pesan `Invalid or missing API key` |
| Kegagalan | `DELETE` pesanan `Completed` | `409` karena hanya pesanan `Pending` yang dapat dihapus |
| Kegagalan | Upload PDF tidak valid | `pdfStatus` menjadi `Rejected` dengan `pdfError` "Invalid PDF header" |
| Pemulihan | Upload PDF valid pada pesanan baru setelah kegagalan | `pdfStatus` menjadi `Processed` (5 halaman, biaya Rp2.500) |
| Observabilitas | CloudWatch Logs untuk `OrderAPI` dan `PDFProcessor` | Log eksekusi kedua fungsi tercatat |
 
## Keamanan
 
Function URL menggunakan auth type `NONE`, dan OrderAPI memeriksa shared API key dari environment variable `API_KEY`. Bucket S3 tetap privat. Postman mengirim API key hanya ke Function URL dan menggunakan presigned request untuk transfer langsung ke S3. Simpan nilai konfigurasi dan kredensial di Sandbox atau environment privat Postman. Sensor header dan field bertanda tangan pada evidence yang akan dibagikan.
 
## Trade-off dan keterbatasan
 
- Lambda mengurangi pengelolaan server, dengan konsekuensi cold start dan batas waktu eksekusi. Function URL menyediakan HTTPS sederhana dengan fitur pengelolaan API yang lebih terbatas dibanding API Gateway.
- S3 menyimpan JSON dan PDF secara persisten selama resource tersedia. Kemampuan query-nya terbatas dibanding database khusus. `GET /orders` membaca setiap JSON yang ditemukan, sehingga biaya dan latensi meningkat seiring jumlah pesanan.
- S3 Event Notification menjalankan pemrosesan secara asinkron. Setelah upload sukses, client perlu memeriksa status pesanan secara berkala.
- Shared API key sederhana untuk demonstrasi dan tidak menyediakan isolasi pengguna. Presigned POST berlaku 300 detik dan dapat digunakan kembali selama masih berlaku. Upload ulang setelah DELETE dapat menghasilkan PDF tanpa pesanan.
 
## Cleanup
 
Simpan screenshot dan video sebelum mengikuti [langkah cleanup manual](docs/deployment-plan.md#cleanup-resource). Ringkasannya:
 
1. Hapus S3 Event Notification proyek.
2. Hapus Function URL `OrderAPI`, lalu hapus fungsi Lambda `OrderAPI` dan `PDFProcessor`.
3. Kosongkan bucket S3 proyek (`orders/` dan `uploads/`), lalu hapus bucket.
4. Hapus log group `/aws/lambda/OrderAPI` dan `/aws/lambda/PDFProcessor` jika diizinkan.
5. Hapus API key, Function URL, serta presigned URL dari variabel dan riwayat Postman.
6. Akhiri sesi AWS Sandbox.
 
Status akhir: setelah bukti pengujian dan video selesai direkam, sesi lab diakhiri. Pengecekan sesudahnya menunjukkan bucket S3, fungsi Lambda, dan log group proyek sudah tidak ada. Bukti pengecekannya ada pada bagian "Cleanup Resource" di dokumen Testing Evidence.
 
