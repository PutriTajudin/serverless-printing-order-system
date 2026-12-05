# Deployment Plan Week 14

## Prasyarat

- Python 3.11, pip, dan PowerShell dari root repository untuk packaging.
- Sesi aktif AWS Academy Sandbox di `us-east-1` dengan akses AWS Console dan izin menggunakan `LabRole`.
- Postman serta dokumen PDF dummy untuk demonstrasi.

## Paket Lambda

Gunakan `build/week14_order_api.zip` dan `build/week14_pdf_processor.zip`.
Kedua ZIP memuat handler dan SDK pada root ZIP, serta modul bersama di
`backend/order_rules.py`. Paket processor juga memuat pypdf. SDK dipaketkan
untuk memastikan dukungan `IfMatch` dan `IfNoneMatch` pada operasi S3.

Untuk membangun ulang dari root proyek di PowerShell dengan Python 3.11,
gunakan folder staging baru agar dependency lama tidak ikut terbawa.

```powershell
$stage = Join-Path (Resolve-Path .) ("build/week14-" + [guid]::NewGuid())
foreach ($name in @("order_api", "pdf_processor")) {
    $target = Join-Path $stage $name
    New-Item -ItemType Directory -Force (Join-Path $target "backend") | Out-Null
    python -m pip install -r "backend/$name/requirements.txt" -t $target
    if ($LASTEXITCODE -ne 0) { throw "Dependency packaging failed for $name" }
    Copy-Item "backend/$name/lambda_function.py" $target
    Copy-Item "backend/order_rules.py" (Join-Path $target "backend")
    Compress-Archive -Path "$target/*" -DestinationPath "build/week14_$name.zip" -Force
}
```

## Konfigurasi manual AWS Console

1. Di `us-east-1`, buat bucket S3 General Purpose dengan Block Public Access
   aktif, Bucket owner enforced, SSE-S3, dan versioning nonaktif. Gunakan
   bucket yang sama untuk `orders/` dan `uploads/`.
2. Buat Lambda `OrderAPI` dan `PDFProcessor` dengan Python 3.11, x86_64,
   handler `lambda_function.lambda_handler`, dan execution role `LabRole`.
   Upload ZIP yang sesuai. Gunakan 128 MB dan timeout 10 detik untuk
   `OrderAPI`, serta 256 MB dan timeout 30 detik untuk `PDFProcessor`.
3. Tetapkan `BUCKET_NAME` pada kedua Lambda. Tetapkan `API_KEY` hanya pada
   `OrderAPI`. Simpan nilai key di konfigurasi privat Postman dan Lambda.
   Izin efektif `LabRole` perlu mencakup `s3:ListBucket`, operasi objek
   `s3:GetObject`, `s3:PutObject`, `s3:DeleteObject`, dan penulisan CloudWatch
   Logs. `s3:ListBucket` juga diperlukan agar S3 dapat mengembalikan
   `404` untuk objek yang hilang.
4. Buat Function URL `OrderAPI` dengan auth type `NONE` dan mode `BUFFERED`.
   Pastikan resource policy URL mengizinkan invokasi melalui Function URL
   (`lambda:InvokeFunctionUrl` dan `lambda:InvokeFunction`). Header
   `x-api-key` diverifikasi oleh kode Lambda. Postman tidak memerlukan CORS.
5. Tambahkan S3 Event Notification `s3:ObjectCreated:*` dengan prefix
   `uploads/`, suffix `.pdf`, dan tujuan `PDFProcessor`. Pastikan resource
   policy Lambda memberi S3 izin memanggil processor dari bucket proyek.
6. Periksa log group `/aws/lambda/OrderAPI` dan
   `/aws/lambda/PDFProcessor` di CloudWatch. Akses untuk mengatur trigger,
   Resource Policy, dan `LabRole` bergantung pada izin sesi Sandbox.

| Variabel | Lambda | Placeholder |
|---|---|---|
| `BUCKET_NAME` | OrderAPI dan PDFProcessor | `<nama-bucket-proyek>` |
| `API_KEY` | OrderAPI | `<api-key-privat>` |

## Demonstrasi Postman

1. Kirim `POST /orders` dengan `x-api-key` dan contoh JSON dari README.
   Catat `orderId`, `upload.url`, dan seluruh pasangan nama/nilai di
   `upload.fields`. Respons yang diharapkan adalah `201`.
2. Kirim request baru `POST` langsung ke `upload.url` dengan Body
   **form-data**. Masukkan seluruh `upload.fields` sebagai Text secara
   persis, lalu tambahkan field `file` sebagai File pada baris terakhir.
   Biarkan Postman mengatur header multipart. Gunakan PDF dummy dan jangan
   sertakan `x-api-key` pada request langsung ke S3. S3 umumnya merespons
   `204` jika upload berhasil.
3. Panggil `GET /orders/{id}` dengan API key sampai `pdfStatus` menjadi
   `Processed` atau `Rejected`. Verifikasi `pageCount` dan `totalCost`
   untuk PDF valid. Gunakan `PATCH /orders/{id}` untuk mengubah salinan
   dan memeriksa penghitungan ulang biaya.
4. Panggil `GET /orders/{id}/download` dengan API key. Jalankan request
   `GET` terpisah langsung ke `downloadUrl` dengan header `If-Match`
   persis dari objek `headers` pada respons, termasuk tanda kutip.
   Gunakan URL dalam waktu 300 detik. API key hanya dikirim ke Function URL.
5. Kirim `PATCH /orders/{id}/status` dengan `{"status":"Processing"}`,
   lalu `Ready` dan `Completed`. Gunakan pesanan Pending terpisah untuk
   mendemokan pembatalan atau `DELETE`. Setelah DELETE, cek `GET`
   mengembalikan `404` dan kedua objek tidak ada di bucket.
6. Untuk skenario gagal, coba API key salah, transisi melompati status,
   serta PDF rusak atau terenkripsi. Untuk `Rejected`, ulang unggah PDF
   yang benar dengan form yang sama selama masih berlaku. Setelah form
   kedaluwarsa, buat pesanan baru untuk pengujian.

## Pengujian lokal

Ikuti [instruksi pengujian lokal](../README.md#dependensi-deployment-dan-pengujian).
Suite menggunakan S3 dalam memori dan PDF sintetis, tanpa koneksi ke AWS.

## Cleanup resource

Simpan seluruh screenshot, log yang diperlukan, dan video demo sebelum
menghapus resource. Sensor API key, token, URL, dan field bertanda tangan pada
bukti yang dibagikan. Pastikan nama dan region resource sesuai dengan proyek.

1. Hapus S3 Event Notification proyek agar upload tidak lagi memanggil PDFProcessor.
2. Hapus Function URL OrderAPI, lalu hapus fungsi Lambda OrderAPI dan PDFProcessor.
3. Kosongkan bucket S3 proyek, termasuk objek pada `orders/` dan `uploads/`,
   lalu hapus bucket tersebut.
4. Jika diizinkan, hapus log group proyek `/aws/lambda/OrderAPI` dan
   `/aws/lambda/PDFProcessor` setelah menyimpan log yang dibutuhkan.
5. Hapus nilai API key, token, Function URL, serta presigned URL dan form dari
   variabel privat maupun request atau riwayat Postman yang digunakan untuk demo.
6. Akhiri sesi AWS Sandbox.

`LabRole` adalah role bawaan Sandbox dan tidak perlu dihapus. Jika lab
melakukan cleanup otomatis saat sesi berakhir, penghapusan tersebut dikelola
oleh Sandbox secara terpisah dari prosedur manual. Ikuti ketentuan sesi lab
dan simpan bukti sebelum mengakhiri sesi.

Rancangan dan langkah awal disimpan di [arsip Week 12](week12-archive.md).
