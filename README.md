# Serverless Printing Order System

- **Nama:** Putri Tajudin
- **NIM:** 24/535824/TK/59469
- **Mata kuliah:** Cloud Computing (individual project)
- **Tahap:** Week 14 (Final Submission)
- **Track:** Track C — Serverless Architecture
- **Use case:** Simple Orders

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

## Dependensi, deployment, dan pengujian

Gunakan Python 3.11. Kedua Lambda memakai `boto3==1.44.11` dan `botocore==1.44.11`. PDFProcessor juga memakai `pypdf==7.1.1`. Build ulang ZIP dari source menggunakan [panduan packaging dan AWS Console](docs/deployment-plan.md#paket-lambda). Sesi AWS Academy Sandbox dan Postman diperlukan untuk demonstrasi deployment.

Jalankan dari root repository di environment Python lokal.

```powershell
python -m pip install -r backend/pdf_processor/requirements.txt
python -B -m unittest discover -s tests -p test_order_api.py -v
```

Suite lokal memakai pengganti S3 dan tidak mengakses AWS. Screenshot dan video pengujian AWS Sandbox disimpan terpisah dari repository.

## Keamanan

Function URL menggunakan auth type `NONE`, dan OrderAPI memeriksa shared API key dari environment variable `API_KEY`. Bucket S3 tetap privat. Postman mengirim API key hanya ke Function URL dan menggunakan presigned request untuk transfer langsung ke S3. Simpan nilai konfigurasi dan kredensial di Sandbox atau environment privat Postman. Sensor header dan field bertanda tangan pada evidence yang akan dibagikan.

## Trade-off dan keterbatasan

- Lambda mengurangi pengelolaan server, dengan konsekuensi cold start dan batas waktu eksekusi. Function URL menyediakan HTTPS sederhana dengan fitur pengelolaan API yang lebih terbatas dibanding API Gateway.
- S3 menyimpan JSON dan PDF secara persisten selama resource tersedia. Kemampuan query-nya terbatas dibanding database khusus. `GET /orders` membaca setiap JSON yang ditemukan, sehingga biaya dan latensi meningkat seiring jumlah pesanan.
- S3 Event Notification menjalankan pemrosesan secara asinkron. Setelah upload sukses, client perlu memeriksa status pesanan secara berkala.
- Shared API key sederhana untuk demonstrasi dan tidak menyediakan isolasi pengguna. Presigned POST berlaku 300 detik dan dapat digunakan kembali selama masih berlaku. Upload ulang setelah DELETE dapat menghasilkan PDF tanpa pesanan.

## Cleanup

Simpan screenshot dan video sebelum mengikuti [langkah cleanup manual](docs/deployment-plan.md#cleanup-resource).
