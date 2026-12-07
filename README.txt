# Raw Material Purchase & Inventory Management System

Website sederhana menggunakan Streamlit dan MySQL/MariaDB untuk database `kelompok7`.

## 1. Persiapan
- Install Python.
- Install dan jalankan MySQL/MariaDB (misalnya melalui XAMPP).
- Import file SQL kelompok ke phpMyAdmin. Pastikan nama databasenya `kelompok7`.
- Buka folder project ini di VS Code.

## 2. Install library
Buka terminal VS Code di folder project, lalu jalankan:

```bash
python -m pip install -r requirements.txt
```

## 3. Atur koneksi database
Buka `app.py`, cari bagian `DB_CONFIG` di paling atas, lalu sesuaikan:
- host: biasanya `localhost`
- port: biasanya `3306`
- user: biasanya `root`
- password: password MySQL milikmu (XAMPP biasanya kosong jika belum diatur)
- database: `kelompok7`

## 4. Jalankan website
Pastikan MySQL/MariaDB sudah menyala, lalu jalankan:

```bash
python -m streamlit run app.py
```

Website biasanya terbuka di browser pada `http://localhost:8501`.

## 5. Alur penggunaan
1. Lihat data awal di Dashboard.
2. Tambah purchase di Purchase Management.
3. Catat barang yang benar-benar diterima di Inventory Receiving.
4. Lihat stok terkini di Inventory Management.
5. Kelola material dan supplier di Master Data.

## Catatan penting
- Stok dihitung dari total `Inventory_Quantity` pada `inventory_transaction`, bukan dari seluruh `Purchase_Quantity`.
- Penerimaan barang tidak boleh melebihi jumlah pembelian.
- Status purchase berubah otomatis menjadi `Partial` atau `Delivered` saat penerimaan dicatat/diubah/dihapus.
- Purchase yang sudah memiliki inventory transaction tidak dapat dihapus karena foreign key.
- Aplikasi ini berfokus pada alur pembelian dan penerimaan bahan baku. Belum mencatat pemakaian/pengeluaran bahan baku dari gudang.

UPDATE FITUR (versi revisi)
- Inventory Management sekarang memiliki filter material berdasarkan City supplier.
- Master Data > Supplier > Insert Supplier dapat memilih lokasi yang sudah ada atau memilih '+ Tambah City dan State Baru' untuk membuat lokasi baru saat menambahkan supplier.
- Master Data > Location sekarang mendukung Insert, Update State, dan Delete Location. City yang masih dipakai supplier tidak dapat dihapus karena foreign key.
- Filter City menampilkan material yang pernah dibeli dari supplier di kota tersebut. Nilai Current Stock tetap total penerimaan material dari semua kota, bukan stok terpisah per kota.
