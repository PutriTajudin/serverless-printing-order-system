# Arsip Week 12

Rancangan, feasibility test, dan konfigurasi awal berikut dicatat sebagai riwayat proyek. Gunakan [README Week 14](../README.md) dan [panduan deployment final](deployment-plan.md) untuk pengumpulan.

Artefak historis yang tetap tersedia meliputi [diagram Week 12](architecture-diagram.png), [CORS browser](../infrastructure/cors.json), [Hello World](../tests/hello_world.py), dan [uji koneksi S3](../tests/test_s3_connection.py).

## Deskripsi

Serverless Printing Order System adalah aplikasi web untuk memesan jasa percetakan. Pengguna mengunggah dokumen PDF, memilih spesifikasi cetak, memperoleh estimasi biaya yang dihitung otomatis dari jumlah halaman, dan memantau status pesanan.

Pada Week 12, repository ini berisi rancangan arsitektur, starter code, kode feasibility test, dan deployment plan. Aplikasi lengkap belum diimplementasikan.

## Tujuan dan use case

- **Use case:** Simple Orders, dengan entitas utama `PrintOrder`.
- **Tujuan:** membangun sistem pemesanan cetak berbasis layanan serverless. AWS Lambda menjalankan logika aplikasi, dan Amazon S3 menyimpan dokumen serta data pesanan.
- **Di luar scope versi awal:** payment gateway, integrasi printer fisik, OCR, dan sistem multi-role.

## Arsitektur

Diagram berikut adalah rancangan arsitektur target yang akan diimplementasikan, bukan kondisi aplikasi saat ini.

![Architecture diagram](architecture-diagram.png)

1. Frontend memanggil `OrderAPI` melalui Lambda Function URL (HTTPS).
2. `OrderAPI` mengelola data pesanan di S3 (`orders/{orderId}.json`) dan memberikan presigned URL kepada frontend.
3. Frontend mengunggah dan mengunduh PDF langsung ke dan dari S3 (`uploads/{orderId}.pdf`) dengan presigned URL.
4. Upload PDF ke `uploads/` memicu `PDFProcessor` melalui S3 Event Notification.
5. `PDFProcessor` memvalidasi PDF, menghitung jumlah halaman dan estimasi biaya, lalu menyimpan hasilnya ke S3.
6. Kedua Lambda memakai IAM `LabRole` dan mencatat log ke CloudWatch.

Komponen yang sudah diuji pada Week 12 tercantum di [Hasil pengujian Week 12](#hasil-pengujian-week-12).

## AWS services dan technology stack

| Komponen | Teknologi |
|---|---|
| Compute | AWS Lambda: `OrderAPI` dan `PDFProcessor` (Python 3.11, x86_64) |
| HTTPS endpoint | Lambda Function URL |
| Storage | Amazon S3 (satu private bucket), S3 Event Notification, S3 CORS |
| Access | AWS IAM (existing `LabRole`) |
| Monitoring | Amazon CloudWatch Logs |
| Library | Boto3, pypdf 7.1.1 |
| Frontend (planned) | HTML, CSS, vanilla JavaScript |
| Environment | AWS Academy Cloud Foundations Sandbox, `us-east-1` |

## Fitur

### Sudah dikerjakan (Week 12)

- Starter `OrderAPI` yang mengembalikan respons JSON `"Printing Order API is running"`.
- Feasibility test `PDFProcessor` dengan pypdf:
  - membaca PDF dari S3;
  - memeriksa batas ukuran 10 MB dan PDF terenkripsi;
  - menghitung jumlah halaman (maksimal 200);
  - menghitung estimasi biaya dengan konfigurasi dummy (A4, BW, 1 salinan, Rp500 per halaman).
- Pengujian koneksi Lambda–S3.
- Konfigurasi S3 CORS, Function URL CORS, dan S3 Event Notification.

### Direncanakan

- CRUD pesanan: membuat, melihat riwayat dan detail, mengubah spesifikasi, serta menghapus atau membatalkan pesanan.
- Upload dan download PDF melalui S3 presigned POST/GET.
- Spesifikasi cetak: ukuran A4/F4, hitam putih/warna, dan jumlah salinan.
- Estimasi biaya di backend: jumlah halaman × jumlah salinan × tarif per halaman.
- Pembaruan `orders/{orderId}.json` setelah PDF diproses (`Processed` atau `Rejected`).
- Pemantauan dan pembaruan status pesanan: Pending, Processing, Ready, Completed, Cancelled.
- Dashboard ringkasan pesanan.
- Frontend web.

Rencana endpoint `OrderAPI`: `POST /orders`, `GET /orders`, `GET /orders/{id}`, `PATCH /orders/{id}`, `DELETE /orders/{id}`, `PATCH /orders/{id}/status`, `GET /orders/{id}/download`, dan `GET /dashboard`.

## Struktur repository

```text
.
├── backend/
│   ├── order_api/
│   │   └── lambda_function.py      Starter OrderAPI
│   └── pdf_processor/
│       ├── lambda_function.py      Feasibility test validasi PDF, halaman, dan biaya
│       └── requirements.txt        Dependency PDFProcessor (pypdf)
├── docs/
│   ├── architecture-diagram.png    Diagram arsitektur
│   └── deployment-plan.md          Konfigurasi AWS dan langkah deployment
├── infrastructure/
│   └── cors.json                   Konfigurasi CORS bucket S3
├── tests/
│   ├── hello_world.py              Hello World test Lambda
│   └── test_s3_connection.py       Pengujian koneksi Lambda–S3
├── .gitignore
└── README.md
```

## Hasil pengujian Week 12

Pengujian dilakukan di AWS Academy Cloud Foundations Sandbox dengan data dummy. Evidence dikumpulkan terpisah dari repository.

| Komponen | Hasil |
|---|---|
| S3 bucket dan prefix `uploads/`, `orders/` | Berhasil dibuat; upload dan akses PDF berhasil |
| `OrderAPI` | Invocation Hello World berhasil |
| Koneksi Lambda–S3 | Berhasil: HTTP 200, PDF terbaca, JSON berhasil ditulis dan dibaca kembali |
| Lambda Function URL | Berhasil diakses dari browser dengan respons starter `OrderAPI` |
| `PDFProcessor` dan S3 Event Trigger | Berhasil: upload PDF ke `uploads/` memicu `PDFProcessor`, terlihat di CloudWatch Logs |
| Deployment dependency pypdf | Berhasil |
| Penghitungan halaman | Berhasil: dokumen uji terdeteksi 8 halaman |
| Estimasi biaya | Perhitungan 8 halaman × Rp500 menghasilkan Rp4.000; output akhir belum terverifikasi sepenuhnya |
| S3 CORS dan Function URL CORS | Dikonfigurasi; belum diuji dengan frontend |

Fitur pada bagian [Direncanakan](#direncanakan), termasuk presigned POST/GET dan frontend, belum diuji.

## Deployment

Resource AWS Sandbox terhapus ketika sesi berakhir, sehingga deployment diulang secara manual melalui AWS Console. Konfigurasi dan langkahnya ada di [langkah deployment historis](#deployment-historis).

## Keamanan

- Repository tidak menyimpan AWS credentials, session token, Account ID, ARN, atau Function URL.
- Nama bucket dibaca dari environment variable `BUCKET_NAME`.
- Dokumen PDF tidak disimpan di repository.
- Function URL memakai auth type `NONE` dan hanya untuk pengujian awal dengan data dummy, bukan production endpoint.

## Deployment historis

Panduan deployment ulang di AWS Academy Cloud Foundations Sandbox (`us-east-1`). Resource Sandbox terhapus ketika sesi berakhir, sehingga langkah ini diulang setiap sesi melalui AWS Console.

Jangan menyimpan Account ID, ARN, Function URL, credentials, atau nilai environment variable di repository.

## Ringkasan konfigurasi Week 12

| Resource | Konfigurasi |
|---|---|
| S3 bucket | General Purpose; Block all public access aktif; ACL disabled (Bucket owner enforced); enkripsi SSE-S3; versioning nonaktif |
| Prefix S3 | `uploads/` untuk PDF, `orders/` untuk data JSON |
| `OrderAPI` | Python 3.11, x86_64, `LabRole`, memory 128 MB, timeout 3 detik, env `BUCKET_NAME` |
| `PDFProcessor` | Python 3.11, x86_64, `LabRole`, memory 256 MB, timeout 30 detik, env `BUCKET_NAME`, paket ZIP |
| Function URL | Untuk `OrderAPI`; auth type `NONE`; invoke mode `BUFFERED` |
| S3 Event Notification | `s3:ObjectCreated:*`, prefix `uploads/`, suffix `.pdf`, tujuan `PDFProcessor` |
| CloudWatch Logs | `/aws/lambda/OrderAPI`, `/aws/lambda/PDFProcessor` |

Semua Lambda memakai handler `lambda_function.lambda_handler`. Pengaturan lain dibiarkan default.

## 1. S3 bucket

1. Buat bucket General Purpose dengan nama unik.
2. Pastikan **Block all public access** aktif dan Object Ownership **Bucket owner enforced**.
3. Buat prefix `uploads/` dan `orders/`.
4. Di **Permissions > CORS**, tempel isi `infrastructure/cors.json`:
   - origin `http://localhost:8000`;
   - method GET dan POST;
   - semua header, dengan expose `ETag`;
   - max age 300 detik.
5. Unggah PDF dummy sebagai `uploads/test.pdf`. PDF tidak disimpan di repository.

## 2. Lambda OrderAPI

1. Buat function `OrderAPI`: Python 3.11, x86_64, existing role `LabRole`.
2. Atur memory 128 MB dan timeout 3 detik, lalu tambahkan environment variable `BUCKET_NAME`.
3. Uji secara bertahap. Untuk setiap kode, tempel ke editor Console, Deploy, lalu jalankan Test.

   | Kode | Event test | Hasil yang diharapkan |
   |---|---|---|
   | `tests/hello_world.py` | `{}` | Status 200 |
   | `tests/test_s3_connection.py` | `{}` | Status 200, dengan `pdfRead`, `jsonWritten`, dan `jsonRead` bernilai `true` |
   | `backend/order_api/lambda_function.py` (starter) | — | Respons `"Printing Order API is running"` |

`test_s3_connection.py` membaca `uploads/test.pdf` serta menulis dan membaca `orders/test-001.json`.

## 3. Lambda Function URL

1. Buka **OrderAPI > Configuration > Function URL**, lalu buat dengan auth type `NONE` dan invoke mode `BUFFERED`.
2. Aktifkan CORS:
   - origin `http://localhost:8000`;
   - method GET dan POST;
   - header `content-type`;
   - max age 300 detik;
   - allow credentials nonaktif.
3. Buka URL di browser. Respons yang diharapkan berisi `"Printing Order API is running"`.
4. **Hapus Function URL setelah pengujian selesai.** Endpoint ini publik dan tidak memiliki autentikasi.

## 4. Lambda PDFProcessor

1. Buat paket ZIP dari root repository (PowerShell). File dependency harus berada di root ZIP, sejajar dengan `lambda_function.py`, bukan di dalam subfolder:

   ```powershell
   Remove-Item -Recurse -Force build -ErrorAction SilentlyContinue
   New-Item -ItemType Directory -Force build/pdf_processor
   python -m pip install -r backend/pdf_processor/requirements.txt -t build/pdf_processor
   Copy-Item backend/pdf_processor/lambda_function.py build/pdf_processor/
   Compress-Archive -Path build/pdf_processor/* -DestinationPath build/pdf_processor.zip -Force
   ```

2. Buat function `PDFProcessor`: Python 3.11, x86_64, existing role `LabRole`.
3. Unggah `build/pdf_processor.zip`, atur memory 256 MB dan timeout 30 detik, lalu tambahkan environment variable `BUCKET_NAME`.
4. Buat ulang ZIP setiap kali kode berubah. Folder `build/` tidak masuk repository.

## 5. S3 Event Notification

1. Buka bucket, lalu **Properties > Event notifications > Create event notification**.
2. Pilih event **All object create events**, prefix `uploads/`, suffix `.pdf`, dan tujuan `PDFProcessor`.
3. Unggah PDF ke `uploads/`, lalu periksa log `PDFProcessor` di CloudWatch.

Data JSON disimpan di prefix `orders/`, sehingga tidak memicu event ini kembali.

## 6. CloudWatch Logs

Periksa log group `/aws/lambda/OrderAPI` dan `/aws/lambda/PDFProcessor`. `PDFProcessor` mencatat key objek, jumlah halaman, dan estimasi biaya.

## Batasan Week 12

- `PDFProcessor` masih feasibility test:
  - konfigurasi cetak dummy (A4, BW, 1 salinan, Rp500 per halaman);
  - hasil hanya dicatat ke log, belum memperbarui `orders/{orderId}.json`;
  - PDF tidak valid menghasilkan error, bukan status `Rejected`.
- S3 CORS dan Function URL CORS sudah dikonfigurasi, tetapi belum diuji dengan frontend.
- Presigned POST/GET, frontend, CRUD, dashboard, dan manajemen status pesanan ditunda ke tahap implementasi.

## Sebelum sesi berakhir

- Salin setiap perubahan kode dari Console ke repository lokal.
- Simpan evidence di luar repository, lalu sensor Account ID, ARN, Function URL, dan token.
- Hapus Function URL.
