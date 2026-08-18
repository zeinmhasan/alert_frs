"""
FRS Slot Alert Bot - myITS Academics
=====================================
Polling endpoint kuota kelas di mia.its.ac.id, kirim notif Telegram
kalau kelas yang dipantau punya slot kosong.

WAJIB DIISI SEBELUM JALAN:
1. COOKIE_STRING      -> dari DevTools > Network > request headers > Cookie
                         (copy ulang kalau expired / mulai gagal)
2. TARGET_CLASSES      -> daftar (nama_mk, kelas) yang mau dipantau
3. TELEGRAM_TOKEN, CHAT_ID
"""

import requests
import time
import sys
from datetime import datetime

# ==================== KONFIGURASI (WAJIB DIISI) ====================

QUOTA_URL = "https://mia.its.ac.id/api/frs/kelas-ditawarkan"
QUOTA_PARAMS = {
    "mhs_id": "cf35a7a5-2403-4e7d-95b2-bfe47085dd93",
    "smt_id": "20261",
    "active_role_id": "mhs",
}

# Copy full string dari DevTools > Network > request > Headers > Cookie
# GANTI TIAP KALI EXPIRED (biasanya session logout / lama nggak aktif)
COOKIE_STRING = "myits_academics_session=99c39ef5-b5a2-42af-912d-e313e72960d4; CSRF-TOKEN=566e9438-a927-43f3-9ed2-e8d5cc4f61c2"

# Matkul + kelas yang mau dipantau: list of (nama_mk, kelas, nama_display)
# nama_mk harus persis sama kayak yang tampil di myITS (gak case-sensitive,
# tapi kalau salah ketik/typo gak bakal ketemu).
TARGET_CLASSES = [
    ("Teknologi Smartcity", "B", "Teknologi Smartcity (B)"),
    ("Manajemen Proyek", "A", "Manajemen Proyek (A)"),
    ("Manajemen Proyek", "B", "Manajemen Proyek (B)"),
    ("Forensik Digital", "A", "Forensik Digital (A)"),
    ("Strategi Optimasi Komputasi Awan", "B", "Strategi Optimasi Komputasi Awan (B)"),
    ("Keamanan Web dan Aplikasi", "B", "Keamanan Web dan Aplikasi (B)"),
    ("Kriptografi", "B", "Kriptografi (B)"),
    ("Pemrograman Mobile", "B", "Pemrograman Mobile (B)"),
    ("Quantum Computing untuk Cybersecurity", "A", "Quantum Computing untuk Cybersecurity (A)"),
]

TELEGRAM_TOKEN = "8373466159:AAG1pMbrzsETaSgcR09HvC2IxgSaZ4QynR0"
# Semua tujuan yang mau nerima notif: chat_id personal kamu + chat_id channel.
# Tambahin chat_id lain di sini kalau mau nambah tujuan lagi.
CHAT_IDS = [
    "5442227676",       # personal - kamu
    "-1004306259322",   # channel "channel frs oon" (@frsOonz)
]

POLL_INTERVAL_SECONDS = 20  # jangan terlalu kecil, jaga2 rate-limit
SLEEP_GAP_THRESHOLD_SECONDS = POLL_INTERVAL_SECONDS * 3  # gap lebih dari ini = kemungkinan sempat sleep

# ======================================================================

HEADERS = {
    "Cookie": COOKIE_STRING,
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
}


def send_telegram(message: str):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    for chat_id in CHAT_IDS:
        try:
            requests.post(url, data={"chat_id": chat_id, "text": message}, timeout=10)
        except Exception as e:
            print(f"Gagal kirim Telegram ke {chat_id}: {e}")


def check_quota():
    """Return (result_dict, error_reason). error_reason None kalau sukses."""
    resp = requests.get(QUOTA_URL, params=QUOTA_PARAMS, headers=HEADERS, timeout=15)

    if resp.status_code != 200:
        return None, f"status_code={resp.status_code}"

    try:
        data = resp.json()
    except Exception:
        return None, "response bukan JSON (kemungkinan halaman login -- cookie expired)"

    # Response berbentuk dict dengan beberapa kategori: mku, prodi, pengayaan, mbkm.
    # Kelas prodi (kelas reguler A/B/C dst) ada di key 'prodi'.
    # Gabungin semua kategori biar script tetap jalan walau kamu ganti target
    # ke matkul yang kategorinya beda.
    result = {}
    for category, items in data.items():
        if not isinstance(items, list):
            continue
        for item in items:
            nama = (item.get("nama_mk") or "").strip().lower()
            key = (nama, item.get("kelas"))
            result[key] = (item.get("jumlah_peserta"), item.get("daya_tampung"))
    return result, None


def main():
    print("Mulai monitoring kuota FRS...")
    send_telegram("🤖 FRS Alert Bot aktif, mulai memantau kuota kelas.")

    last_state = {}
    last_loop_time = time.time()
    auth_error_alerted = False  # biar alert cookie-expired cuma dikirim sekali, gak spam

    try:
        while True:
            now = time.time()

            # Deteksi gap waktu gede -- indikasi laptop sempat sleep/pause
            gap = now - last_loop_time
            if gap > SLEEP_GAP_THRESHOLD_SECONDS:
                send_telegram(
                    f"⚠️ Bot sempat berhenti sekitar {int(gap // 60)} menit "
                    f"(kemungkinan laptop sleep). Sekarang lanjut monitoring lagi."
                )
                print(f"[WARN] Gap terdeteksi: {gap:.0f} detik, kemungkinan sleep.")

            last_loop_time = now

            try:
                current, error_reason = check_quota()

                if error_reason is not None:
                    print(f"[WARN] {error_reason}")
                    if not auth_error_alerted:
                        send_telegram(
                            f"🔴 GAGAL AMBIL DATA: {error_reason}\n"
                            f"Kemungkinan cookie session expired.\n"
                            f"Login ulang di browser, copy cookie baru, "
                            f"update COOKIE_STRING, lalu restart script."
                        )
                        auth_error_alerted = True

                elif current is not None:
                    if auth_error_alerted:
                        # sempat error, sekarang pulih -- kabarin juga
                        send_telegram("✅ Koneksi/cookie pulih, monitoring normal lagi.")
                        auth_error_alerted = False

                    status_parts = []
                    for nama_mk, kelas, nama in TARGET_CLASSES:
                        key = (nama_mk.strip().lower(), kelas)
                        if key not in current:
                            print(f"[{datetime.now().strftime('%H:%M:%S')}] {nama} tidak ditemukan di response.")
                            continue

                        terisi, kapasitas = current[key]
                        sisa = kapasitas - terisi
                        prev = last_state.get(key)

                        if sisa > 0:
                            # cuma alert kalau ini pertama kali kedeteksi kosong
                            # (biar gak spam tiap 20 detik selama masih kosong)
                            was_full = prev is None or prev[0] >= prev[1]
                            if was_full:
                                send_telegram(
                                    f"🚨 SLOT KOSONG!\n"
                                    f"{nama}\n"
                                    f"Sisa: {sisa} dari {kapasitas}\n"
                                    f"⏰ {datetime.now().strftime('%H:%M:%S')}\n"
                                    f"Buruan ambil di myITS Academics!"
                                )
                                print(f"[ALERT] {nama} sisa {sisa}")

                        last_state[key] = (terisi, kapasitas)
                        status_parts.append(f"{nama}: {terisi}/{kapasitas}")

                    print(f"[{datetime.now().strftime('%H:%M:%S')}] checked -- {', '.join(status_parts)}")

            except Exception as e:
                # Error non-fatal (misal timeout sesekali) -- log aja, lanjut terus
                print(f"[ERROR] {e}")

            time.sleep(POLL_INTERVAL_SECONDS)

    except KeyboardInterrupt:
        print("Dihentikan manual (Ctrl+C).")
        send_telegram("⏹️ Bot dihentikan manual.")

    except Exception as e:
        # Error fatal yang bikin loop utama berhenti total -- kabarin sebelum mati
        print(f"[FATAL] Bot berhenti total: {e}")
        send_telegram(f"🔴 Bot BERHENTI karena error fatal:\n{e}\n\nCek terminal & jalanin ulang.")
        sys.exit(1)


if __name__ == "__main__":
    main()
