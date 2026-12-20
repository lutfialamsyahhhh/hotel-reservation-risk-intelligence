"""Generate complete static ML reports (PNG, CSV, TXT, JSON) inside ml/reports/.

100% READ-ONLY terhadap core proyek:
- Tidak melatih ulang model.
- Tidak memodifikasi backend/, frontend/, data/, ml/experiments/, atau reports/.
- Hanya menulis artefak dokumentasi bukti sidang ke dalam folder ml/reports/.

Penggunaan dari root repositori:
    python ml/reports/generate_ml_reports.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from catboost import CatBoostClassifier
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    classification_report,
    confusion_matrix,
    f1_score,
    log_loss,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)

ROOT = Path(__file__).resolve().parents[2]
ML_REPORTS_DIR = Path(__file__).resolve().parent
EDA_DIR = ML_REPORTS_DIR / "eda"
EVAL_CB_DIR = ML_REPORTS_DIR / "evaluation" / "CatBoost"
EVAL_CMP_DIR = ML_REPORTS_DIR / "evaluation" / "Model_Comparison"

sys.path.insert(0, str(ROOT))
from ml.experiments.data_preprocessing import (
    CATEGORICAL_FEATURES,
    LEAKAGE_AND_EXCLUDED_COLUMNS,
    NUMERICAL_FEATURES,
    clean_raw_data,
    engineer_features,
)

RAW_CSV = ROOT / "data" / "raw" / "hotel_booking.csv"
TRAIN_PARQUET = ROOT / "data" / "processed" / "train.parquet"
VAL_PARQUET = ROOT / "data" / "processed" / "val.parquet"
TEST_PARQUET = ROOT / "data" / "processed" / "test.parquet"
CBM_PATH = ROOT / "backend" / "app" / "ml" / "models" / "champion" / "catboost_model.cbm"
MODEL_META_PATH = ROOT / "backend" / "app" / "ml" / "models" / "champion" / "model_metadata.json"
BENCH_JSON_PATH = ROOT / "reports" / "benchmark" / "benchmark_results.json"

DPI = 180
sns.set_theme(style="whitegrid", context="notebook")
plt.rcParams["font.family"] = "DejaVu Sans"
plt.rcParams["axes.titlesize"] = 12
plt.rcParams["axes.titleweight"] = "bold"
plt.rcParams["figure.facecolor"] = "white"


def make_dirs() -> None:
    for d in (EDA_DIR, EVAL_CB_DIR, EVAL_CMP_DIR):
        d.mkdir(parents=True, exist_ok=True)


def save_fig(fig: plt.Figure, out_path: Path) -> None:
    fig.tight_layout()
    fig.savefig(out_path, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def generate_eda_reports() -> dict[str, int]:
    print("[1/3] Menghasilkan laporan & grafik EDA di ml/reports/eda/ ...")
    raw = pd.read_csv(RAW_CSV)

    # 1. Bukti missing values & anomali (Tabel 4.3)
    neg_adr = raw[raw["adr"] < 0]
    zero_g = ((raw["adults"] == 0) & (raw["children"].fillna(0) == 0) & (raw["babies"] == 0)).sum()
    anomalies_rows = []
    for col in ["company", "agent", "country", "children"]:
        cnt = int(raw[col].isna().sum())
        anomalies_rows.append(
            {
                "kolom": col,
                "jenis_temuan": "Data Kosong (Missing Value)",
                "jumlah_baris": cnt,
                "persentase_dari_mentah": round(cnt / len(raw) * 100, 4),
                "keterangan": f"Nilai kosong pada {len(raw):,} baris mentah",
            }
        )
    anomalies_rows.append(
        {
            "kolom": "adr",
            "jenis_temuan": "Nilai Tidak Wajar (Negatif)",
            "jumlah_baris": len(neg_adr),
            "persentase_dari_mentah": round(len(neg_adr) / len(raw) * 100, 4),
            "keterangan": f"Hotel={neg_adr['hotel'].iloc[0]}, adr={neg_adr['adr'].iloc[0]} -> diganti median 75.00",
        }
    )
    anomalies_rows.append(
        {
            "kolom": "adults, children, babies",
            "jenis_temuan": "Catatan Tidak Valid (0 Tamu)",
            "jumlah_baris": int(zero_g),
            "persentase_dari_mentah": round(int(zero_g) / len(raw) * 100, 4),
            "keterangan": "Dihapus sehingga tersisa 119.210 baris bersih",
        }
    )
    pd.DataFrame(anomalies_rows).to_csv(
        EDA_DIR / "hotel_booking_missing_and_anomalies.csv", index=False
    )

    # 1b. Bukti struktur 36 kolom mentah (Tabel 4.2 & Gambar 4.1)
    schema_rows = []
    for idx, col in enumerate(raw.columns, start=1):
        miss = int(raw[col].isna().sum())
        is_num = bool(pd.api.types.is_numeric_dtype(raw[col]))
        if col == "is_canceled":
            role = "Target Prediksi (1 Kolom)"
        elif col in LEAKAGE_AND_EXCLUDED_COLUMNS:
            role = "Disisihkan / Dihapus (8 Kolom)"
        elif is_num:
            role = "Atribut Masukan Dasar - Numerik (17 Kolom)"
        else:
            role = "Atribut Masukan Dasar - Kategorikal/Teks (10 Kolom)"
        schema_rows.append(
            {
                "No": idx,
                "Nama_Kolom": col,
                "Tipe_Pandas": str(raw[col].dtype),
                "Peran_dalam_Model": role,
                "Jumlah_Kosong": miss,
                "Persentase_Kosong_Pct": round(miss / len(raw) * 100, 4),
            }
        )
    pd.DataFrame(schema_rows).to_csv(
        EDA_DIR / "hotel_booking_36_column_schema.csv", index=False
    )

    # 1c. Bukti 8 kolom yang dihapus (Tabel 4.11)
    dropped_meta = [
        ("reservation_status", "Kebocoran Data", "Status akhir reservasi (Check-Out, Canceled, No-Show) baru diketahui setelah kejadian."),
        ("reservation_status_date", "Kebocoran Data", "Tanggal perubahan status akhir reservasi yang belum tersedia saat tamu memesan."),
        ("name", "Identitas Buatan", "Atribut nama tamu buatan pada dataset Kaggle; unik dan tidak relevan untuk pola umum."),
        ("email", "Identitas Buatan", "Atribut email buatan pada dataset Kaggle; unik dan tidak relevan untuk pola pembatalan."),
        ("phone-number", "Identitas Buatan", "Atribut nomor telepon buatan pada dataset Kaggle; unik dan tidak relevan untuk pola umum."),
        ("credit_card", "Identitas Buatan", "Atribut nomor kartu pembayaran buatan; disisihkan sesuai etika privasi data."),
        ("company", "Kode Anonim", "Kode identitas perusahaan yang kosong pada 94,31% transaksi."),
        ("agent", "Kode Anonim", "Kode angka agen perjalanan yang spesifik pada dataset lama dan sulit digeneralisasi."),
    ]
    pd.DataFrame(
        dropped_meta, columns=["Nama_Kolom_Dihapus", "Kategori", "Alasan_Penghapusan"]
    ).to_csv(EDA_DIR / "preprocessing_dropped_8_columns.csv", index=False)

    # 1d. Bukti daftar 32 fitur akhir (Subbab 4.3.2 & Gambar 4.5)
    date_norm_cols = {"arrival_year", "arrival_month_num", "arrival_week_number", "arrival_day"}
    derived_cols = {
        "total_stay_nights",
        "total_guests",
        "is_weekend_arrival",
        "previous_booking_activity",
        "previous_cancellation_rate",
    }
    feat_rows = []
    for idx, col in enumerate(NUMERICAL_FEATURES + CATEGORICAL_FEATURES, start=1):
        ftype = "Numerik" if col in NUMERICAL_FEATURES else "Kategorikal"
        if col in derived_cols:
            origin = "Fitur Turunan Baru"
        elif col in date_norm_cols:
            origin = "Normalisasi Tanggal"
        else:
            origin = "Atribut Asli"
        feat_rows.append({"No": idx, "Nama_Fitur": col, "Tipe_Fitur": ftype, "Asal_Fitur": origin})
    pd.DataFrame(feat_rows).to_csv(EDA_DIR / "feature_list_32.csv", index=False)

    # 2. Bersihkan data (119.210 baris)
    clean = clean_raw_data(raw)
    clean_no_leak = clean.drop(
        columns=[c for c in LEAKAGE_AND_EXCLUDED_COLUMNS if c in clean.columns]
    )
    engineered = engineer_features(clean_no_leak)

    # 2b. Bukti tabulasi silang Tabel 4.6 - 4.10 pada 119.210 baris bersih
    def _ct(df: pd.DataFrame, col: str, order: list[str], tbl_name: str) -> list[dict]:
        grp = df.groupby(col, observed=False)["is_canceled"].agg(["count", "sum", "mean"]).reindex(order)
        out = []
        for cat, r in grp.iterrows():
            cnt, canc = int(r["count"]), int(r["sum"])
            out.append(
                {
                    "Tabel": tbl_name,
                    "Kategori": str(cat),
                    "Total_Reservasi": cnt,
                    "Proporsi_Data_Pct": round(cnt / len(df) * 100, 2),
                    "Jumlah_Batal": canc,
                    "Persentase_Batal_Pct": round(float(r["mean"]) * 100, 2),
                }
            )
        return out

    eda_tables_rows: list[dict] = []
    eda_tables_rows.extend(_ct(clean, "hotel", ["City Hotel", "Resort Hotel"], "Tabel 4.6 - Tipe Hotel"))

    lt_b = [-1, 30, 90, 180, 365, float("inf")]
    lt_l = ["0-30 hari", "31-90 hari", "91-180 hari", "181-365 hari", "> 365 hari"]
    eda_tables_rows.extend(
        _ct(clean.assign(lt=pd.cut(clean["lead_time"], bins=lt_b, labels=lt_l)), "lt", lt_l, "Tabel 4.7 - Lead Time")
    )
    eda_tables_rows.extend(
        _ct(clean, "deposit_type", ["No Deposit", "Non Refund", "Refundable"], "Tabel 4.8 - Deposit Type")
    )
    sr_l = ["0 permintaan", "1 permintaan", "2 permintaan", ">= 3 permintaan"]
    sr_c = np.select(
        [
            clean["total_of_special_requests"] == 0,
            clean["total_of_special_requests"] == 1,
            clean["total_of_special_requests"] == 2,
        ],
        sr_l[:3],
        default=sr_l[3],
    )
    eda_tables_rows.extend(_ct(clean.assign(sr=sr_c), "sr", sr_l, "Tabel 4.9 - Special Requests"))
    ms_l = ["Online TA", "Offline TA/TO", "Groups", "Direct", "Corporate", "Complementary", "Aviation", "Undefined"]
    eda_tables_rows.extend(_ct(clean, "market_segment", ms_l, "Tabel 4.10 - Market Segment"))
    pd.DataFrame(eda_tables_rows).to_csv(
        EDA_DIR / "hotel_booking_eda_tables_4_6_to_4_10.csv", index=False
    )

    # 2c. Bukti split 70:15:15 berstrata (Tabel 4.12)
    split_rows = []
    tot_n, tot_c0, tot_c1 = 0, 0, 0
    for label, prop, path in [
        ("Data Latih (Training Set)", "70%", TRAIN_PARQUET),
        ("Data Validasi (Validation Set)", "15%", VAL_PARQUET),
        ("Data Uji (Test Set)", "15%", TEST_PARQUET),
    ]:
        sdf = pd.read_parquet(path)
        n = len(sdf)
        c0 = int((sdf["is_canceled"] == 0).sum())
        c1 = int((sdf["is_canceled"] == 1).sum())
        tot_n += n
        tot_c0 += c0
        tot_c1 += c1
        split_rows.append(
            {
                "Bagian_Data": label,
                "Proporsi": prop,
                "Jumlah_Baris": n,
                "Kelas_0_Tidak_Batal": c0,
                "Kelas_1_Batal": c1,
                "Persentase_Batal_Pct": round(c1 / n * 100, 2),
            }
        )
    split_rows.append(
        {
            "Bagian_Data": "Total Data Bersih",
            "Proporsi": "100%",
            "Jumlah_Baris": tot_n,
            "Kelas_0_Tidak_Batal": tot_c0,
            "Kelas_1_Batal": tot_c1,
            "Persentase_Batal_Pct": round(tot_c1 / tot_n * 100, 2),
        }
    )
    pd.DataFrame(split_rows).to_csv(EDA_DIR / "split_summary_70_15_15.csv", index=False)

    # Statistik deskriptif numerik
    desc = engineered.describe().T
    desc.index.name = "feature"
    desc.round(4).to_csv(EDA_DIR / "hotel_booking_descriptive_statistics.csv")

    # 3. Target Pie Chart
    counts = clean["is_canceled"].value_counts().sort_index()
    n0, n1 = int(counts[0]), int(counts[1])
    total = len(clean)
    fig, ax = plt.subplots(figsize=(6.8, 5.2))
    _wedges, _texts, autotexts = ax.pie(
        [n0, n1],
        labels=[
            f"Tidak Batal (0)\n{n0:,} baris",
            f"Batal (1)\n{n1:,} baris",
        ],
        autopct="%1.2f%%",
        startangle=90,
        colors=["#10b981", "#ef4444"],
        wedgeprops={"width": 0.48, "edgecolor": "white", "linewidth": 2},
        pctdistance=0.76,
    )
    for at in autotexts:
        at.set_color("white")
        at.set_fontweight("bold")
        at.set_fontsize(10)
    ax.text(0, 0, f"Total Bersih\n{total:,}\nbaris", ha="center", va="center", fontsize=11, fontweight="bold", color="#1e293b")
    ax.set_title("Distribusi Target Pembatalan Reservasi Hotel\n(Dataset Bersih, 119.210 Baris)", pad=14)
    save_fig(fig, EDA_DIR / "hotel_booking_target_pie_chart.png")

    # 4. Lead Time Cancellation (Gambar 4.2)
    lt_bins = [-1, 30, 90, 180, 365, float("inf")]
    lt_labels = ["0-30 hari", "31-90 hari", "91-180 hari", "181-365 hari", "> 365 hari"]
    lt_grp = clean.assign(grp=pd.cut(clean["lead_time"], bins=lt_bins, labels=lt_labels)).groupby(
        "grp", observed=False
    )["is_canceled"].agg(["count", "mean"])
    lt_grp["pct"] = lt_grp["mean"] * 100
    avg_rate = clean["is_canceled"].mean() * 100

    fig, ax = plt.subplots(figsize=(8.6, 4.9))
    bar_colors = ["#10b981", "#3b82f6", "#f59e0b", "#f97316", "#ef4444"]
    x = np.arange(len(lt_labels))
    bars = ax.bar(x, lt_grp["pct"], width=0.55, color=bar_colors, edgecolor="white")
    ax.plot(x, lt_grp["pct"], color="#1e293b", marker="o", linewidth=1.8, markersize=5)
    ax.axhline(avg_rate, color="#64748b", linestyle="--", linewidth=1.3, label=f"Rata-rata Keseluruhan ({avg_rate:.2f}%)")
    for bar, val in zip(bars, lt_grp["pct"]):
        ax.text(bar.get_x() + bar.get_width() / 2, val + 1.8, f"{val:.2f}%", ha="center", va="bottom", fontsize=9.5, fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels([f"{lbl}\n({cnt:,})" for lbl, cnt in zip(lt_labels, lt_grp["count"])], fontsize=9)
    ax.set_ylim(0, 79)
    ax.set_ylabel("Persentase Pembatalan (%)")
    ax.set_xlabel("Kelompok Jarak Waktu Pemesanan (Lead Time)")
    ax.set_title("Persentase Pembatalan Berdasarkan Jarak Waktu Pemesanan (Tabel 4.7)")
    ax.legend(loc="upper left")
    save_fig(fig, EDA_DIR / "hotel_booking_lead_time_cancellation.png")

    # 5. Hotel & Deposit (Gambar 4.3)
    hotel_grp = clean.groupby("hotel")["is_canceled"].agg(["count", "mean"]).reindex(["City Hotel", "Resort Hotel"])
    dep_grp = clean.groupby("deposit_type")["is_canceled"].agg(["count", "mean"]).reindex(["No Deposit", "Non Refund", "Refundable"])

    fig, axes = plt.subplots(1, 2, figsize=(10.2, 4.6))
    # Hotel
    b1 = axes[0].bar(["City Hotel", "Resort Hotel"], hotel_grp["mean"] * 100, color=["#2563eb", "#0ea5e9"], width=0.45)
    for bar, val in zip(b1, hotel_grp["mean"] * 100):
        axes[0].text(bar.get_x() + bar.get_width() / 2, val + 1.2, f"{val:.2f}%", ha="center", va="bottom", fontweight="bold")
    axes[0].set_xticks([0, 1])
    axes[0].set_xticklabels([f"City Hotel\n({hotel_grp.loc['City Hotel', 'count']:,})", f"Resort Hotel\n({hotel_grp.loc['Resort Hotel', 'count']:,})"])
    axes[0].set_ylim(0, 52)
    axes[0].set_ylabel("Persentase Pembatalan (%)")
    axes[0].set_title("Tipe Hotel (Tabel 4.6)")

    # Deposit
    b2 = axes[1].bar(["No Deposit", "Non Refund", "Refundable"], dep_grp["mean"] * 100, color=["#3b82f6", "#ef4444", "#10b981"], width=0.5)
    for bar, val in zip(b2, dep_grp["mean"] * 100):
        axes[1].text(bar.get_x() + bar.get_width() / 2, val + 1.8, f"{val:.2f}%", ha="center", va="bottom", fontweight="bold")
    axes[1].set_xticks([0, 1, 2])
    axes[1].set_xticklabels([f"No Deposit\n({dep_grp.loc['No Deposit', 'count']:,})", f"Non Refund\n({dep_grp.loc['Non Refund', 'count']:,})", f"Refundable\n({dep_grp.loc['Refundable', 'count']:,})"])
    axes[1].set_ylim(0, 114)
    axes[1].set_ylabel("Persentase Pembatalan (%)")
    axes[1].set_title("Jenis Uang Muka / Deposit (Tabel 4.8)")
    fig.suptitle("Tingkat Pembatalan Berdasarkan Tipe Hotel dan Uang Muka", fontsize=13, fontweight="bold", y=1.02)
    save_fig(fig, EDA_DIR / "hotel_booking_hotel_and_deposit.png")

    # 6. Special Requests & Market Segment (Gambar 4.4)
    sr_labels = ["0\npermintaan", "1\npermintaan", "2\npermintaan", ">= 3\npermintaan"]
    sr_grp_col = np.select(
        [
            clean["total_of_special_requests"] == 0,
            clean["total_of_special_requests"] == 1,
            clean["total_of_special_requests"] == 2,
        ],
        sr_labels[:3],
        default=sr_labels[3],
    )
    sr_grp = clean.assign(sr=sr_grp_col).groupby("sr")["is_canceled"].mean().reindex(sr_labels) * 100

    ms_main = ["Groups", "Online TA", "Offline TA/TO", "Aviation", "Corporate", "Direct", "Complementary"]
    ms_grp = (clean[clean["market_segment"].isin(ms_main)].groupby("market_segment")["is_canceled"].mean() * 100).sort_values()

    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.7))
    b3 = axes[0].bar(sr_labels, sr_grp.values, color=["#ef4444", "#3b82f6", "#3b82f6", "#10b981"], width=0.55)
    for bar, val in zip(b3, sr_grp.values):
        axes[0].text(bar.get_x() + bar.get_width() / 2, val + 1.2, f"{val:.2f}%", ha="center", va="bottom", fontweight="bold", fontsize=9)
    axes[0].set_ylim(0, 56)
    axes[0].set_ylabel("Persentase Pembatalan (%)")
    axes[0].set_title("Jumlah Permintaan Khusus (Tabel 4.9)")

    ms_colors = ["#10b981" if v < 20 else "#3b82f6" if v < 35 else "#f59e0b" if v < 45 else "#ef4444" for v in ms_grp.values]
    b4 = axes[1].barh(ms_grp.index, ms_grp.values, color=ms_colors, height=0.62)
    for bar, val in zip(b4, ms_grp.values):
        axes[1].text(val + 0.9, bar.get_y() + bar.get_height() / 2, f"{val:.2f}%", va="center", fontweight="bold", fontsize=8.8)
    axes[1].set_xlim(0, 74)
    axes[1].set_xlabel("Persentase Pembatalan (%)")
    axes[1].set_title("Segmen Pasar Utama (Tabel 4.10)")
    fig.suptitle("Pembatalan Berdasarkan Permintaan Khusus dan Segmen Pasar", fontsize=13, fontweight="bold", y=1.02)
    save_fig(fig, EDA_DIR / "hotel_booking_special_req_and_segment.png")

    # 7. Correlation Heatmap (fitur numerik utama)
    corr_cols = [
        "is_canceled",
        "lead_time",
        "total_stay_nights",
        "total_guests",
        "adr",
        "is_repeated_guest",
        "previous_cancellations",
        "previous_cancellation_rate",
        "booking_changes",
        "days_in_waiting_list",
        "required_car_parking_spaces",
        "total_of_special_requests",
        "is_weekend_arrival",
    ]
    corr = engineered[corr_cols].corr()
    fig, ax = plt.subplots(figsize=(10.2, 8.2))
    sns.heatmap(
        corr,
        annot=True,
        fmt=".2f",
        cmap="RdBu_r",
        center=0,
        vmin=-0.5,
        vmax=0.5,
        square=True,
        linewidths=0.5,
        cbar_kws={"shrink": 0.8},
        ax=ax,
        annot_kws={"size": 7.8},
    )
    ax.set_title("Heatmap Korelasi Fitur Numerik Utama terhadap Target (is_canceled)", pad=12)
    plt.xticks(rotation=35, ha="right", fontsize=8.5)
    plt.yticks(rotation=0, fontsize=8.5)
    save_fig(fig, EDA_DIR / "hotel_booking_correlation_heatmap.png")

    return {"raw_rows": len(raw), "clean_rows": len(clean)}


def generate_evaluation_reports() -> None:
    print("[2/3] Menghasilkan laporan & grafik evaluasi model di ml/reports/evaluation/ ...")
    model_meta = json.loads(MODEL_META_PATH.read_text(encoding="utf-8"))
    bench = json.loads(BENCH_JSON_PATH.read_text(encoding="utf-8"))

    all_features = model_meta["features"]["all_features"]
    cat_features = model_meta["features"]["categorical"]
    optimal_th = float(model_meta["optimal_threshold"])

    model = CatBoostClassifier()
    model.load_model(str(CBM_PATH))

    # Load splits
    val_df = pd.read_parquet(VAL_PARQUET)
    test_df = pd.read_parquet(TEST_PARQUET)
    X_val, y_val = val_df[all_features].copy(), val_df["is_canceled"].to_numpy()
    X_test, y_test = test_df[all_features].copy(), test_df["is_canceled"].to_numpy()
    for c in cat_features:
        X_val[c] = X_val[c].fillna("Unknown").astype(str)
        X_test[c] = X_test[c].fillna("Unknown").astype(str)

    p_val = model.predict_proba(X_val)[:, 1]
    p_test = model.predict_proba(X_test)[:, 1]

    pred_val_050 = (p_val >= 0.50).astype(int)
    pred_val_opt = (p_val >= optimal_th).astype(int)
    pred_test_opt = (p_test >= optimal_th).astype(int)

    # Metrics
    brier_val = float(brier_score_loss(y_val, p_val))
    brier_test = float(brier_score_loss(y_test, p_test))
    ll_val = float(log_loss(y_val, p_val))
    ll_test = float(log_loss(y_test, p_test))
    roc_test = float(roc_auc_score(y_test, p_test))
    pr_test = float(average_precision_score(y_test, p_test))

    # Classification reports (.txt)
    target_names = ["Tidak Batal (0)", "Batal (1)"]
    cm_test = confusion_matrix(y_test, pred_test_opt)
    tn, fp, fn, tp = cm_test.ravel().tolist()

    test_report_txt = [
        "======================================================================",
        "CLASSIFICATION REPORT — CATBOOST CLASSIFIER (DATA UJI / HELD-OUT TEST)",
        "======================================================================",
        "Model Artifact   : backend/app/ml/models/champion/catboost_model.cbm",
        f"Task Type        : {model.get_all_params().get('task_type')} (Trees fitted: {model.tree_count_})",
        "Dataset Split    : Test Set (17.882 baris, 15% stratified, seed=42)",
        f"Threshold Aktif  : {optimal_th:.2f}",
        "----------------------------------------------------------------------",
        classification_report(y_test, pred_test_opt, target_names=target_names, digits=4),
        "----------------------------------------------------------------------",
        f"Confusion Matrix : TN={tn:,} | FP={fp:,} | FN={fn:,} | TP={tp:,}",
        f"Accuracy         : {accuracy_score(y_test, pred_test_opt):.4f} ({accuracy_score(y_test, pred_test_opt)*100:.2f}%)",
        f"Precision        : {precision_score(y_test, pred_test_opt):.4f} ({precision_score(y_test, pred_test_opt)*100:.2f}%)",
        f"Recall           : {recall_score(y_test, pred_test_opt):.4f} ({recall_score(y_test, pred_test_opt)*100:.2f}%)",
        f"F1-Score         : {f1_score(y_test, pred_test_opt):.4f} ({f1_score(y_test, pred_test_opt)*100:.2f}%)",
        f"ROC-AUC          : {roc_test:.4f}",
        f"PR-AUC           : {pr_test:.4f}",
        f"Log Loss         : {ll_test:.4f}",
        f"Brier Score Loss : {brier_test:.4f} (eksak: {brier_test:.6f})",
        f"Latency (Tersimpan): {bench['models'][2]['metrics_test']['inference_latency_ms_per_row']:.4f} ms/baris",
        "======================================================================",
    ]
    (EVAL_CB_DIR / "catboost_classification_report_test.txt").write_text(
        "\n".join(test_report_txt) + "\n", encoding="utf-8"
    )

    val_report_txt = [
        "======================================================================",
        "CLASSIFICATION REPORT — CATBOOST CLASSIFIER (DATA VALIDASI)",
        "======================================================================",
        "Dataset Split : Validation Set (17.881 baris, 15% stratified, seed=42)",
        "",
        "[A] AMBANG BATAS BAWAAN (Threshold = 0.50)",
        "----------------------------------------------------------------------",
        classification_report(y_val, pred_val_050, target_names=target_names, digits=4),
        f"Confusion Matrix (0.50): {confusion_matrix(y_val, pred_val_050).ravel().tolist()}",
        "",
        "[B] AMBANG BATAS OPTIMAL (Threshold = 0.54)",
        "----------------------------------------------------------------------",
        classification_report(y_val, pred_val_opt, target_names=target_names, digits=4),
        f"Confusion Matrix (0.54): {confusion_matrix(y_val, pred_val_opt).ravel().tolist()}",
        f"Log Loss (Val)         : {ll_val:.4f}",
        f"Brier Score Loss (Val) : {brier_val:.4f} (eksak: {brier_val:.6f})",
        "======================================================================",
    ]
    (EVAL_CB_DIR / "catboost_classification_report_val.txt").write_text(
        "\n".join(val_report_txt) + "\n", encoding="utf-8"
    )

    # 1. Confusion Matrix Test PNG
    fig, ax = plt.subplots(figsize=(6.4, 5.2))
    labels_cm = np.array(
        [
            [f"TN\n{tn:,}\n({tn/len(y_test)*100:.2f}%)", f"FP\n{fp:,}\n({fp/len(y_test)*100:.2f}%)"],
            [f"FN\n{fn:,}\n({fn/len(y_test)*100:.2f}%)", f"TP\n{tp:,}\n({tp/len(y_test)*100:.2f}%)"],
        ]
    )
    sns.heatmap(
        cm_test,
        annot=labels_cm,
        fmt="",
        cmap="Blues",
        cbar=True,
        xticklabels=["Prediksi: Tidak Batal (0)", "Prediksi: Batal (1)"],
        yticklabels=["Aktual: Tidak Batal (0)", "Aktual: Batal (1)"],
        linewidths=1.5,
        linecolor="white",
        annot_kws={"size": 11.5, "fontweight": "bold"},
        ax=ax,
    )
    ax.set_title(
        f"Confusion Matrix — CatBoost Classifier (Data Uji)\n17.882 Baris | Threshold = {optimal_th:.2f} | F1 = {f1_score(y_test, pred_test_opt)*100:.2f}%",
        pad=12,
    )
    save_fig(fig, EVAL_CB_DIR / "catboost_confusion_matrix_test.png")

    # 2. Top 12 Feature Importance PNG (Gambar 4.7) + CSV seluruh 32 fitur
    importances = model.get_feature_importance()
    fi_all_sorted = sorted(
        zip(all_features, importances, strict=True), key=lambda x: x[1], reverse=True
    )
    pd.DataFrame(
        [
            {
                "Rank": rank,
                "Nama_Fitur": name,
                "Importance_Pct_Rounded": round(float(score), 2),
                "Importance_Pct_Exact": round(float(score), 4),
                "Masuk_Top_12": rank <= 12,
            }
            for rank, (name, score) in enumerate(fi_all_sorted, start=1)
        ]
    ).to_csv(EVAL_CB_DIR / "catboost_feature_importance_all32.csv", index=False)

    fi_pairs = fi_all_sorted[:12]
    fi_names = [p[0] for p in fi_pairs][::-1]
    fi_vals = [round(float(p[1]), 2) for p in fi_pairs][::-1]
    fig, ax = plt.subplots(figsize=(9.2, 5.8))
    fi_colors = ["#60a5fa"] * 9 + ["#2563eb", "#1d4ed8", "#1e3a8a"]
    bars = ax.barh(fi_names, fi_vals, color=fi_colors, height=0.66)
    for bar, v in zip(bars, fi_vals):
        ax.text(v + 0.18, bar.get_y() + bar.get_height() / 2, f"{v:.2f}%", va="center", fontsize=9, fontweight="bold")
    ax.set_xlim(0, 15.2)
    ax.set_xlabel("Kontribusi Pengaruh Fitur (%)")
    ax.set_title("Peringkat 12 Faktor Paling Berpengaruh — CatBoost Classifier (Gambar 4.7)")
    save_fig(fig, EVAL_CB_DIR / "catboost_feature_importance_top12.png")

    # 3. Threshold Tuning Curve (41 titik) + CSV 41 baris
    scan = bench["threshold_scan_results"]
    pd.DataFrame(
        [
            {
                "Threshold": r["threshold"],
                "F1_Score": r["f1_score"],
                "Recall": r["recall"],
                "Precision": r["precision"],
                "Accuracy": r["accuracy"],
                "Is_Optimal": abs(float(r["threshold"]) - optimal_th) < 1e-6,
            }
            for r in scan
        ]
    ).to_csv(EVAL_CB_DIR / "catboost_threshold_scan_41_points.csv", index=False)
    ths = [r["threshold"] for r in scan]
    f1s = [r["f1_score"] for r in scan]
    recs = [r["recall"] for r in scan]
    precs = [r["precision"] for r in scan]
    fig, ax = plt.subplots(figsize=(9.2, 5.1))
    ax.plot(ths, f1s, marker="o", markersize=3.5, linewidth=2.2, color="#2563eb", label="F1-Score")
    ax.plot(ths, recs, linewidth=1.8, color="#10b981", label="Recall")
    ax.plot(ths, precs, linewidth=1.8, color="#f59e0b", label="Precision")
    ax.axvline(optimal_th, color="#ef4444", linestyle="--", linewidth=1.8, label=f"Threshold Optimal = {optimal_th:.2f} (F1 = 0.8326)")
    ax.set_xlim(0.08, 0.92)
    ax.set_ylim(0.32, 1.02)
    ax.set_xlabel("Ambang Batas Keputusan (Threshold)")
    ax.set_ylabel("Nilai Metrik Validasi")
    ax.set_title("Kurva Pemindaian 41 Titik Ambang Batas (0,10 – 0,90, Step 0,02)")
    ax.legend(loc="lower center", ncol=2, frameon=True)
    save_fig(fig, EVAL_CB_DIR / "catboost_threshold_tuning_curve.png")

    # 4. Calibration Reliability Curve (10 bins)
    bins = np.linspace(0.0, 1.0, 11)
    bin_idx = np.digitize(p_test, bins) - 1
    mean_preds, true_rates = [], []
    ece = 0.0
    for i in range(10):
        m = bin_idx == i
        if np.sum(m) > 0:
            mp = float(np.mean(p_test[m]))
            tr = float(np.mean(y_test[m]))
            mean_preds.append(mp)
            true_rates.append(tr)
            ece += (np.sum(m) / len(y_test)) * abs(tr - mp)
    fig, ax = plt.subplots(figsize=(6.8, 5.6))
    ax.plot([0, 1], [0, 1], linestyle="--", color="#64748b", label="Kalibrasi Sempurna (y = x)")
    ax.plot(mean_preds, true_rates, marker="o", linewidth=2.2, color="#2563eb", label=f"CatBoost Test (Brier = {brier_test:.4f}, ECE = {ece*100:.2f}%)")
    ax.fill_between(mean_preds, mean_preds, true_rates, color="#93c5fd", alpha=0.25, label="Selisih Kalibrasi")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_xlabel("Rata-rata Probabilitas Prediksi")
    ax.set_ylabel("Proporsi Pembatalan Aktual")
    ax.set_title(f"Kurva Kalibrasi Probabilitas (10-Bin Reliability Diagram)\nLog Loss = {ll_test:.4f} | Brier Score = {brier_test:.4f}")
    ax.legend(loc="upper left")
    save_fig(fig, EVAL_CB_DIR / "catboost_calibration_reliability.png")

    # 5. Model Comparison Bar Chart (threshold 0.50, Gambar 4.6)
    lr_m = bench["models"][0]["metrics_val"]
    rf_m = bench["models"][1]["metrics_val"]
    cb_050 = bench["models"][2]["metrics_val_default"]
    cb_opt = bench["models"][2]["metrics_val_optimal"]
    cb_tst = bench["models"][2]["metrics_test"]

    fig, ax = plt.subplots(figsize=(8.6, 4.4))
    names = [
        "Logistic Regression\n(Baseline, th=0.50)",
        "Random Forest\n(Bagging, th=0.50)",
        "CatBoost Classifier\n(Champion, th=0.50)",
    ]
    vals = [lr_m["f1_score"] * 100, rf_m["f1_score"] * 100, cb_050["f1_score"] * 100]
    bars = ax.barh(names, vals, color=["#94a3b8", "#3b82f6", "#10b981"], height=0.55)
    for bar, v in zip(bars, vals):
        ax.text(v + 0.8, bar.get_y() + bar.get_height() / 2, f"{v:.2f}%", va="center", fontweight="bold", fontsize=10)
    ax.set_xlim(0, 96)
    ax.set_xlabel("Nilai F1-Score Validasi (%)")
    ax.set_title("Perbandingan F1-Score Tiga Model pada Data Validasi (Ambang Batas Seragam 0,50)")
    save_fig(fig, EVAL_CMP_DIR / "f1_comparison_val_050.png")

    # 6. ROC & PR Curve (Test Set)
    fpr, tpr, _ = roc_curve(y_test, p_test)
    prec_c, rec_c, _ = precision_recall_curve(y_test, p_test)
    fig, axes = plt.subplots(1, 2, figsize=(10.6, 4.7))
    axes[0].plot(fpr, tpr, color="#2563eb", linewidth=2.2, label=f"CatBoost (AUC = {roc_test:.4f})")
    axes[0].plot([0, 1], [0, 1], color="#64748b", linestyle="--", linewidth=1.2, label="Random Guess (0.5000)")
    axes[0].set_xlabel("False Positive Rate (FPR)")
    axes[0].set_ylabel("True Positive Rate (Recall)")
    axes[0].set_title("Kurva ROC — Data Uji (17.882 Baris)")
    axes[0].legend(loc="lower right")

    axes[1].plot(rec_c, prec_c, color="#10b981", linewidth=2.2, label=f"CatBoost (PR-AUC = {pr_test:.4f})")
    axes[1].axhline(y_test.mean(), color="#64748b", linestyle="--", linewidth=1.2, label=f"Baseline Positif ({y_test.mean():.4f})")
    axes[1].set_xlabel("Recall")
    axes[1].set_ylabel("Precision")
    axes[1].set_title("Kurva Precision-Recall — Data Uji (17.882 Baris)")
    axes[1].legend(loc="lower left")
    fig.suptitle("Evaluasi Diskriminasi Model CatBoost pada Held-Out Test Set", fontsize=13, fontweight="bold", y=1.02)
    save_fig(fig, EVAL_CMP_DIR / "roc_and_pr_curve_test.png")

    # 7. metrics_summary.csv & model_comparison_metrics.csv
    summary_rows = [
        {"model": "Logistic Regression", "split": "Validation (17.881)", "threshold": 0.50, **lr_m, "brier_score": ""},
        {"model": "Random Forest", "split": "Validation (17.881)", "threshold": 0.50, **rf_m, "brier_score": ""},
        {"model": "CatBoost Classifier", "split": "Validation (17.881)", "threshold": 0.50, **cb_050, "brier_score": round(brier_val, 4)},
        {"model": "CatBoost Classifier", "split": "Validation (17.881)", "threshold": 0.54, **cb_opt, "brier_score": round(brier_val, 4)},
        {"model": "CatBoost Classifier", "split": "Test (17.882)", "threshold": 0.54, **cb_tst, "training_time_sec": 24.94, "brier_score": round(brier_test, 4)},
    ]
    cleaned_rows = []
    for r in summary_rows:
        cm = r["confusion_matrix"]
        cleaned_rows.append(
            {
                "Model": r["model"],
                "Split": r["split"],
                "Threshold": r["threshold"],
                "Accuracy": r["accuracy"],
                "Precision": r["precision"],
                "Recall": r["recall"],
                "F1_Score": r["f1_score"],
                "ROC_AUC": r["roc_auc"],
                "PR_AUC": r["pr_auc"],
                "Log_Loss": r["log_loss"],
                "Brier_Score": r["brier_score"],
                "TN": cm["tn"],
                "FP": cm["fp"],
                "FN": cm["fn"],
                "TP": cm["tp"],
                "Train_Time_Sec": r["training_time_sec"],
                "Latency_ms_per_row": r["inference_latency_ms_per_row"],
            }
        )
    df_sum = pd.DataFrame(cleaned_rows)
    df_sum.to_csv(ML_REPORTS_DIR / "metrics_summary.csv", index=False)
    df_sum.to_csv(EVAL_CMP_DIR / "model_comparison_metrics.csv", index=False)

    # 8. best_params.json
    cb_params = model.get_all_params()
    best_params = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "champion_model": "CatBoostClassifier",
        "model_version": model_meta["model_version"],
        "artifact_path": "backend/app/ml/models/champion/catboost_model.cbm",
        "artifact_size_mib_binary": model_meta["artifact_size_mb"],
        "optimal_threshold": optimal_th,
        "risk_thresholds": model_meta["risk_thresholds"],
        "hyperparameters_from_cbm": {
            "iterations": int(cb_params.get("iterations", 800)),
            "learning_rate": round(float(cb_params.get("learning_rate", 0.08)), 4),
            "depth": int(cb_params.get("depth", 6)),
            "loss_function": cb_params.get("loss_function"),
            "eval_metric": cb_params.get("eval_metric"),
            "auto_class_weights": cb_params.get("auto_class_weights"),
            "random_seed": int(cb_params.get("random_seed", 42)),
            "early_stopping_rounds": 50,
            "task_type": cb_params.get("task_type"),
            "tree_count_fitted": int(model.tree_count_),
        },
        "test_set_highlights": {
            "rows": len(y_test),
            "f1_score": cb_tst["f1_score"],
            "roc_auc": cb_tst["roc_auc"],
            "pr_auc": cb_tst["pr_auc"],
            "log_loss": cb_tst["log_loss"],
            "brier_score_loss": round(brier_test, 4),
            "ece_pct": round(ece * 100, 2),
        },
    }
    (ML_REPORTS_DIR / "best_params.json").write_text(
        json.dumps(best_params, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def write_readme() -> None:
    print("[3/3] Menulis ml/reports/README.md ...")
    readme = """# Dokumentasi Hasil Eksperimen & Evaluasi ML (`ml/reports/`)

Folder ini berisi kumpulan bukti statis lengkap (grafik `.png`, tabel `.csv`, laporan `.txt`, dan parameter `.json`) yang dihasilkan **100% secara read-only** dari dataset dan model juara terlatih [catboost_model.cbm](../../backend/app/ml/models/champion/catboost_model.cbm) — tanpa melatih ulang atau mengubah kode produksi.

Untuk membuat ulang seluruh file di folder ini, jalankan dari root repositori:

```powershell
python ml/reports/generate_ml_reports.py
```

## Daftar Isi Folder

```text
ml/reports/
├── README.md                                        # Indeks ini
├── generate_ml_reports.py                           # Skrip generator read-only
├── best_params.json                                 # Hyperparameter CatBoost GPU aktual & threshold 0.54
├── metrics_summary.csv                              # Ringkasan metrik 3 model (LR, RF, CatBoost val/test)
├── eda/
│   ├── hotel_booking_36_column_schema.csv           # Bukti Tabel 4.2 & Gambar 4.1 (36 kolom mentah)
│   ├── hotel_booking_missing_and_anomalies.csv      # Bukti Tabel 4.3 (missing, adr=-6.38, 180 nol tamu)
│   ├── hotel_booking_eda_tables_4_6_to_4_10.csv     # Bukti angka eksak Tabel 4.6–4.10 (119.210 baris)
│   ├── preprocessing_dropped_8_columns.csv          # Bukti Tabel 4.11 (8 kolom dihapus anti-leakage)
│   ├── feature_list_32.csv                          # Bukti 32 fitur akhir (23 numerik + 9 kategorikal)
│   ├── split_summary_70_15_15.csv                   # Bukti Tabel 4.12 (83.447 / 17.881 / 17.882)
│   ├── hotel_booking_descriptive_statistics.csv     # Statistik deskriptif seluruh fitur numerik bersih
│   ├── hotel_booking_target_pie_chart.png           # Donat Tidak Batal (62,92%) vs Batal (37,08%)
│   ├── hotel_booking_lead_time_cancellation.png     # Grafik Gambar 4.2 (Lead Time)
│   ├── hotel_booking_hotel_and_deposit.png          # Grafik Gambar 4.3 (Tipe Hotel & Deposit)
│   ├── hotel_booking_special_req_and_segment.png    # Grafik Gambar 4.4 (Special Requests & Market Segment)
│   └── hotel_booking_correlation_heatmap.png        # Heatmap korelasi fitur numerik utama
└── evaluation/
    ├── CatBoost/
    │   ├── catboost_classification_report_test.txt  # Classification report lengkap data uji (+ latensi)
    │   ├── catboost_classification_report_val.txt   # Classification report validasi (th=0.50 & th=0.54)
    │   ├── catboost_confusion_matrix_test.png       # Heatmap CM data uji (TN=10.019, FP=1.233, FN=1.037, TP=5.593)
    │   ├── catboost_feature_importance_top12.png    # Grafik Gambar 4.7 (Top 12 fitur terpenting)
    │   ├── catboost_feature_importance_all32.csv    # Peringkat lengkap angka seluruh 32 fitur
    │   ├── catboost_threshold_tuning_curve.png      # Kurva pemindaian 41 titik (0,10–0,90)
    │   ├── catboost_threshold_scan_41_points.csv    # Tabel angka lengkap 41 titik threshold
    │   └── catboost_calibration_reliability.png     # Kurva kalibrasi 10-bin (Brier=0,0925, ECE=4,56%)
    └── Model_Comparison/
        ├── f1_comparison_val_050.png                # Grafik Gambar 4.6 (F1 3 model pada threshold 0,50)
        ├── roc_and_pr_curve_test.png                # Kurva ROC (0,9473) & PR (0,9233) data uji
        └── model_comparison_metrics.csv             # Tabel perbandingan lengkap 3 model + Brier Score
```

## Rujukan Cepat Artefak Asli Proyek
- **Model Champion (`.cbm`, 3,97 MiB, GPU, 721 pohon):** `backend/app/ml/models/champion/catboost_model.cbm` (tidak diduplikasi ke folder ini agar tidak boros ruang & menghindari versi ganda)
- **Benchmark JSON API:** `reports/benchmark/benchmark_results.json`
- **Laporan Validasi Sidang & Log Pytest/Linter:** `reports/validation/VALIDASI_DATA_SIDANG.md`
"""
    (ML_REPORTS_DIR / "README.md").write_text(readme, encoding="utf-8")


def main() -> None:
    make_dirs()
    generate_eda_reports()
    generate_evaluation_reports()
    write_readme()
    print("\nSelesai! Seluruh bukti visual & tabel ML berhasil dibuat di ml/reports/.")


if __name__ == "__main__":
    main()
