# HotelRiskAI — Hotel Reservation Risk Intelligence

[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js](https://img.shields.io/badge/Next.js-14.1.3-000000?logo=next.js&logoColor=white)](https://nextjs.org/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.4.2-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![CatBoost](https://img.shields.io/badge/CatBoost-GPU%20(.cbm)-FFCC00?logo=catboost&logoColor=black)](https://catboost.ai/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-3.4.1-38B2AC?logo=tailwind-css&logoColor=white)](https://tailwindcss.com/)
[![Pytest](https://img.shields.io/badge/Pytest-22%2F22%20Passed-16A34A?logo=pytest&logoColor=white)](https://docs.pytest.org/)
[![SDG 8](https://img.shields.io/badge/SDG%208-Decent%20Work%20%26%20Economic%20Growth-A21942)](https://sdgs.un.org/goals/goal8)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Platform intelijen prediktif berbasis *Machine Learning* untuk memperkirakan risiko pembatalan reservasi hotel secara *real-time* maupun pemrosesan *batch* CSV. Dibangun dengan arsitektur **Decoupled Monorepo** yang mengintegrasikan model **CatBoost Classifier** (`.cbm`, 3,97 MiB) dengan layanan **REST API FastAPI** dan antarmuka web **Next.js 14**.

---

## Ringkasan Proyek & Dampak Bisnis

- **Permasalahan:** Pada dataset historis *Hotel Booking Demand* (119.210 reservasi valid, periode 1 Juli 2015 – 31 Agustus 2017), tingkat pembatalan mencapai **37,08%** (44.199 transaksi). Pembatalan mendadak mengakibatkan kehilangan pendapatan kamar kosong serta mendorong praktik *overbooking* spekulatif yang membebani staf *front-desk*.
- **Solusi:** Pipeline *machine learning* bebas kebocoran data mengolah **32 fitur** (23 numerik + 9 kategorikal) untuk menghasilkan probabilitas pembatalan terkalibrasi (`0,0–1,0`), menggunakan **ambang batas keputusan optimal `0,54`**, lalu memetakan setiap pemesanan ke dalam 3 zona operasional:
  - **Risiko Rendah (`< 35,00%`):** Konfirmasi reservasi standar dan prioritaskan preferensi kamar tamu.
  - **Risiko Sedang (`35,00% – 53,99%`):** Kirim pengingat kedatangan atau tawarkan layanan tambahan 3 hari sebelum *check-in*.
  - **Risiko Tinggi (`>= 54,00%`):** Prioritaskan konfirmasi ulang deposit/kartu jaminan dan siapkan cadangan kapasitas secara terukur.
- **Keselarasan SDG 8 (*Decent Work and Economic Growth*):**
  - **Target 8.2:** Menjaga efisiensi pengelolaan kamar dan pendapatan hotel.
  - **Target 8.8:** Mengurangi beban stres operasional staf meja depan akibat konflik penolakan tamu mendadak.

---

## Arsitektur Sistem

```text
┌──────────────────────────────────┐       HTTP / JSON / CSV       ┌──────────────────────────────────┐
│     FRONTEND (Next.js 14)        │ ◄───────────────────────────► │      BACKEND (FastAPI)           │
│ • App Router + TypeScript        │   GET  /health (15s poll)     │ • Singleton CatBoost (.cbm)      │
│ • Tailwind CSS (Dark/Light Mode) │   GET  /models/benchmark      │ • Pydantic V2 Schema Validation  │
│ • Recharts Visualizations        │   POST /predict               │ • CSV Guardrails (5 MB / 10k)    │
│ • Single & Batch CSV UI          │   POST /predict/bulk          │ • Async CSV Logger (asyncio.Lock)│
└──────────────────────────────────┘                               └──────────────────────────────────┘
                                                                                    │
                                                                                    ▼
                                                                   data/outputs/prediction_logs.csv
```

---

## Struktur Direktori Proyek

```text
hotel-booking-cancellation/
├── backend/                          # Layanan REST API FastAPI & pengujian otomatis
│   ├── app/
│   │   ├── api/endpoints.py          # Endpoint /health, /models/benchmark, /predict, /predict/bulk
│   │   ├── schemas/prediction.py     # Skema validasi Pydantic V2 (27 input + validasi tanggal)
│   │   ├── services/
│   │   │   ├── model_service.py      # Inferensi CatBoost, 32 fitur, & validasi kolom CSV
│   │   │   └── logging_service.py    # Logger CSV asinkron aman konkurensi (asyncio.Lock)
│   │   ├── ml/models/champion/
│   │   │   ├── catboost_model.cbm    # Artefak model juara (GPU, 721 pohon, 3,97 MiB)
│   │   │   └── model_metadata.json   # Threshold, zona risiko, 32 fitur, & metrik evaluasi
│   │   └── main.py                   # Entry-point FastAPI, lifespan load, & CORS
│   ├── tests/                        # 22 unit & integration tests (Pytest)
│   ├── pyproject.toml                # Konfigurasi Ruff & Pytest
│   └── requirements.txt              # Dependensi Python backend & ML
├── frontend/                         # Aplikasi Web Next.js 14 (TypeScript + Tailwind CSS)
│   ├── app/                          # Layout, global CSS, & halaman utama (polling /health 15 dtk)
│   ├── components/                   # Navbar, OverviewTab, BenchmarkTab, SinglePredictionTab,
│   │                                 # BulkPredictionTab, CustomChartTooltip, Footer
│   ├── lib/api.ts                    # Klien HTTP API (timeout healthcheck 4 dtk)
│   ├── types/index.ts                # Definisi tipe TypeScript
│   ├── public/                       # template_hotel_bookings_batch.csv (500 baris)
│   └── package.json                  # Dependensi & skrip npm
├── ml/                               # Eksperimen, notebook, & laporan evaluasi ML
│   ├── experiments/
│   │   ├── data_preprocessing.py     # Pembersihan data, anti-leakage 8 kolom, & split 70:15:15
│   │   ├── train_benchmark.py        # Benchmark 3 model, tuning 41 threshold, & ekspor .cbm
│   │   └── stress_test_model.py      # Uji monotonisitas, outlier, Brier Score, & ECE
│   ├── notebooks/
│   │   ├── 01_data_audit.ipynb       # Audit data mentah & verifikasi pra-pemrosesan
│   │   └── 02_model_benchmarking.ipynb # Visualisasi perbandingan model, CM, & Top 12 fitur
│   └── reports/                      # Bukti statis lengkap (PNG, CSV, TXT, JSON)
│       ├── generate_ml_reports.py    # Skrip generator read-only laporan ML
│       ├── best_params.json          # Hyperparameter CatBoost aktual & threshold optimal
│       ├── metrics_summary.csv       # Rekap metrik LR, RF, & CatBoost (val/test)
│       ├── eda/                      # Skema 36 kolom, anomali, Tabel 4.6–4.12, & grafik EDA
│       └── evaluation/               # Laporan klasifikasi, CM, ROC/PR, threshold, & kalibrasi
├── reports/
│   └── benchmark/benchmark_results.json # Sumber data JSON untuk endpoint /models/benchmark
├── data/
│   ├── raw/                          # Dataset mentah hotel_booking.csv (tidak di-track Git)
│   ├── processed/                    # Split Parquet/CSV (tidak di-track) & feature_metadata.json
│   ├── sample/                       # template_hotel_bookings_batch.csv (500 baris)
│   └── outputs/                      # prediction_logs.csv (append-only, tidak di-track)
├── setup_env.ps1 / setup_env.sh      # Skrip penyiapan environment otomatis
├── .env.example                      # Template variabel lingkungan
├── LICENSE                           # Lisensi MIT
└── README.md                         # Dokumentasi proyek
```

---

## Panduan Instalasi & Menjalankan

### Prasyarat
- **Python** `3.9+` (disarankan `3.10`–`3.12`)
- **Node.js** `18.x` atau `20.x` LTS beserta `npm`
- **Git**

### 1. Kloning Repositori

```bash
git clone https://github.com/lutfialamsyahhhh/hotel-reservation-risk-intelligence.git
cd hotel-reservation-risk-intelligence
```

### 2. Penyiapan Backend (FastAPI)

**Opsi Otomatis (Windows PowerShell):**
```powershell
.\setup_env.ps1
```

**Opsi Manual:**
```powershell
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# Linux / macOS
# source .venv/bin/activate

pip install --upgrade pip
pip install -r backend/requirements.txt
```

**Menjalankan Server Backend (dari root proyek):**
```powershell
python -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

- API aktif di: `http://127.0.0.1:8000`
- Dokumentasi interaktif (Swagger UI): `http://127.0.0.1:8000/docs`

### 3. Menjalankan Frontend (Next.js 14)

Buka terminal kedua dari root proyek:
```powershell
npm --prefix frontend install
npm --prefix frontend run dev
```

- Dashboard web aktif di: `http://localhost:3000`

---

## Dokumentasi Endpoint REST API

| Metode | Endpoint | Deskripsi | Masukan Utama | Keluaran Utama |
| :---: | --- | --- | --- | --- |
| `GET` | `/health` | Cek status server, pemuatan model, dan ambang batas aktif | — | `status`, `model_loaded`, `optimal_threshold` |
| `GET` | `/models/benchmark` | Data perbandingan 3 model, kurva threshold, & Top 12 fitur | — | Metrik validasi/uji, kurva 41 titik, `feature_importance` |
| `POST` | `/predict` | Prediksi risiko pembatalan untuk 1 reservasi secara *real-time* | JSON (27 atribut; `days_in_waiting_list` default `0`) | `request_id`, `probability`, `risk_label`, `is_canceled_prediction` |
| `POST` | `/predict/bulk` | Prediksi batch CSV (`.csv`, maks. **5 MB**, maks. **10.000 baris**) | Multipart file `.csv` | Ringkasan distribusi risiko, latensi `ms`, & hasil per baris |

---

## Reproduksibilitas Pipeline Machine Learning

Dataset mentah (`data/raw/hotel_booking.csv`, sumber: [Kaggle — Hotel Booking Demand](https://www.kaggle.com/datasets/mojtaba142/hotel-booking)) tidak ikut disimpan di Git karena ukurannya. Jika Anda ingin mereproduksi seluruh pipeline dari awal:

```powershell
# 1. Pra-pemrosesan, eliminasi 8 kolom leakage/PII, & split 70:15:15 berstrata
python ml/experiments/data_preprocessing.py

# 2. Pelatihan 3 model, tuning 41 threshold, evaluasi data uji, & ekspor .cbm
python ml/experiments/train_benchmark.py

# 3. Uji logika arah, ketahanan outlier, Brier Score Loss, & ECE
python ml/experiments/stress_test_model.py

# 4. (Opsional) Regenerasi grafik statis & tabel CSV di ml/reports/
#    Memerlukan pustaka tambahan: pip install matplotlib seaborn
python ml/reports/generate_ml_reports.py
```

---

## Hasil Evaluasi Model

### 1. Perbandingan Setara pada Validation Set (`17.881` baris, Threshold Seragam `0,50`)

| Model & Pendekatan | Penanganan Kategori | F1-Score | Recall | Precision | ROC-AUC | PR-AUC | Waktu Latih | Status |
| --- | --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Logistic Regression (*Linear*) | One-Hot Encoding | 75,26% | 78,10% | 72,61% | 0,8957 | 0,8587 | 2,43 dtk | Baseline |
| Random Forest (*Bagging*) | One-Hot Encoding | 80,57% | 80,32% | 80,82% | 0,9333 | 0,9070 | 3,63 dtk | Pembanding |
| **CatBoost Classifier** (*Boosting*) | **Native Categorical** | **82,95%** | **87,03%** | **79,24%** | **0,9469** | **0,9242** | 24,94 dtk | **Terpilih** |

### 2. Hasil *Threshold Tuning* CatBoost (`0,50` → `0,54`) pada Validation Set

- Pemindaian 41 titik (`0,10–0,90`, langkah `0,02`) menghasilkan ambang batas optimal **`0,54`**:
  - **F1-Score:** `82,95%` → **`83,26%`** (+0,31 pp)
  - **Accuracy:** `86,73%` → **`87,32%`**
  - **Precision:** `79,24%` → **`81,51%`** (*False Positive* turun dari `1.512` → `1.280`)
  - **Recall:** `87,03%` → **`85,10%`**

### 3. Generalisasi pada Held-Out Test Set (`17.882` baris, Threshold `0,54`)

| Metrik Evaluasi | Nilai | Keterangan |
| --- | :---: | --- |
| Accuracy | **87,31%** | Total tebakan benar (`TN + TP = 15.612`) |
| Precision | **81,94%** | Ketepatan tebakan pembatalan |
| Recall | **84,36%** | Cakupan deteksi dari `6.630` pembatalan aktual |
| F1-Score | **83,13%** | Keseimbangan harmonis *precision* & *recall* |
| ROC-AUC / PR-AUC | **0,9473 / 0,9233** | Kemampuan pemisahan kelas |
| Log Loss | **0,2879** | Kesalahan probabilitas rendah |
| Brier Score Loss / ECE | **0,0925 / 4,56%** | Kalibrasi probabilitas baik (`< 0,10` & `< 5%`) |
| Latensi Inferensi | **0,0031 ms/baris** | Rata-rata waktu prediksi model per data uji |

- **Confusion Matrix (`17.882` baris):** `TN = 10.019`, `FP = 1.233`, `FN = 1.037`, `TP = 5.593`.
- **Top 5 Fitur Terpenting:** `country` (12,98%), `deposit_type` (12,89%), `previous_cancellation_rate` (10,46%), `market_segment` (8,77%), `lead_time` (8,42%).
- **Bukti Visual & Tabel Lengkap:** tersedia di folder [`ml/reports/`](ml/reports/).

---

## Verifikasi Kualitas & Pengujian

```powershell
# 1. Pengujian otomatis backend (22 fungsi uji Pytest, log terisolasi di tmp_path)
python -m pytest backend/tests/ -v

# 2. Linter Python (backend & ml)
python -m ruff check backend/ ml/

# 3. Pemeriksaan tipe TypeScript & linter ESLint (frontend)
npm --prefix frontend run type-check
npm --prefix frontend run lint

# 4. Build produksi Next.js
npm --prefix frontend run build
```

| Pemeriksaan | Hasil |
| --- | --- |
| Pytest (`backend/tests/`) | **22/22 Lulus** (6 preprocessing, 5 artefak model, 10 API & guardrail, 1 konkurensi 25 req) |
| Ruff (`backend/` & `ml/`) | **0 error** (`All checks passed!`) |
| TypeScript (`tsc --noEmit`) | **0 error** |
| ESLint (`next lint`) | **0 error, 0 warning** |

---

## Keterbatasan & Protokol *Human-in-the-Loop*

1. **Cakupan Data Historis:** Model dilatih pada data transaksi 2015–2017 sehingga memerlukan *retraining* dengan data lokal terkini sebelum digunakan di lingkungan produksi.
2. **Prototipe Tanpa Autentikasi & Integrasi PMS:** Belum mencakup login/RBAC maupun integrasi otomatis ke *Property Management System* hotel.
3. **Penyimpanan Log Lokal:** Riwayat prediksi dicatat ke berkas CSV lokal (`data/outputs/prediction_logs.csv`); untuk skala produksi disarankan migrasi ke basis data relasional (mis. PostgreSQL).
4. **Pendukung Keputusan (*AI Recommends, Human Decides*):** Sistem tidak membatalkan reservasi secara otomatis—keputusan tindak lanjut dan batas *overbooking buffer* tetap berada di tangan staf hotel.

---

## Tim Pengembang & Lisensi

Dikembangkan dalam rangka **Program Magang Berbasis Proyek (Kerja Praktek) 2026** di **PT Vinix Seven Aurum (VINIX7)**, Divisi *Artificial Intelligence* — Kelompok 3:

- **Muhammad Lutfi Alamsyah** — Pengembangan Model *Machine Learning* & Aplikasi Web
- **Maudy Amalia** — Analisis Data & Pengujian Sistem

Hak Cipta © 2026 **PT Vinix Seven Aurum**. Dilisensikan di bawah [MIT License](LICENSE).
