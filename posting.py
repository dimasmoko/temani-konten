"""Posting reel terjadwal ke Instagram @temani.rintisan lewat Instagram Graph API.

Dijalankan oleh GitHub Actions. Token dibaca dari secret IG_TOKEN (tidak pernah dicetak).
Jadwal ada di jadwal.json: setiap item yang statusnya "menunggu" dan waktunya sudah lewat
akan diunggah (resumable upload), ditunggu sampai selesai diproses, lalu diterbitkan.
"""
import json, os, sys, time, datetime, urllib.request, urllib.parse, urllib.error

API = "https://graph.facebook.com/v23.0"
TOKEN = os.environ.get("IG_TOKEN", "").strip()
PAGE_ID = os.environ.get("PAGE_ID", "1561023130420112")
FILE = "jadwal.json"


def req(method, url, data=None, headers=None, body=None):
    h = {"Authorization": "Bearer " + TOKEN}
    h.update(headers or {})
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded"
    r = urllib.request.Request(url, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=300) as resp:
            return json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        txt = e.read().decode(errors="replace")
        raise RuntimeError(f"HTTP {e.code} {url.split('?')[0]}: {txt[:600]}")


def ig_user_id():
    if os.environ.get("IG_USER_ID"):
        return os.environ["IG_USER_ID"]
    try:
        d = req("GET", f"{API}/me/accounts?fields=name,instagram_business_account")
        for p in d.get("data", []):
            if p.get("instagram_business_account"):
                print("Halaman:", p.get("name"))
                return p["instagram_business_account"]["id"]
    except Exception as e:
        print("me/accounts gagal:", e)
    d = req("GET", f"{API}/{PAGE_ID}?fields=name,instagram_business_account")
    return d["instagram_business_account"]["id"]


RAW = os.environ.get("RAW_BASE", "https://raw.githubusercontent.com/dimasmoko/temani-konten/main/")


def tunggu_dan_terbitkan(ig, cid):
    for _ in range(60):
        s = req("GET", f"{API}/{cid}?fields=status_code,status")
        st = s.get("status_code")
        print("Status proses:", st)
        if st == "FINISHED":
            break
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError("Proses video gagal: " + json.dumps(s))
        time.sleep(10)
    else:
        raise RuntimeError("Proses video terlalu lama")
    try:
        mid = req("POST", f"{API}/{ig}/media_publish", data={"creation_id": cid})["id"]
    except Exception:
        # Jawaban galat belum tentu gagal. Kalau wadahnya sudah PUBLISHED, jangan dianggap gagal,
        # supaya reel yang sama tidak terposting dua kali.
        if req("GET", f"{API}/{cid}?fields=status_code").get("status_code") != "PUBLISHED":
            raise
        mid = req("GET", f"{API}/{ig}/media?fields=id&limit=1")["data"][0]["id"]
    try:
        link = req("GET", f"{API}/{mid}?fields=permalink").get("permalink", "")
    except Exception as e:  # sudah tayang, hanya link-nya yang belum terbaca
        print("Link belum terbaca:", e)
        link = ""
    return mid, link


def sampul(item):
    """Gambar sampul reel: milidetik di video (opsional, isi "sampul_ms" di jadwal.json)."""
    return {"thumb_offset": str(int(item["sampul_ms"]))} if item.get("sampul_ms") else {}


def unggah_url(ig, item):
    url = item.get("link_video") or RAW + item["video"]
    print("Unggah lewat link", url)
    c = req("POST", f"{API}/{ig}/media", data={
        "media_type": "REELS", "video_url": url,
        "caption": item["caption"], "share_to_feed": "true", **sampul(item)})
    print("Wadah dibuat:", c["id"])
    return tunggu_dan_terbitkan(ig, c["id"])


def unggah(ig, item):
    if item.get("link_video"):  # video tidak disimpan di repo ini, hanya dititipkan sebentar
        return unggah_url(ig, item)
    try:
        return unggah_file(ig, item)
    except Exception as e:
        print("Unggah langsung gagal:", e)
        return unggah_url(ig, item)


def unggah_file(ig, item):
    path = item["video"]
    size = os.path.getsize(path)
    c = req("POST", f"{API}/{ig}/media", data={
        "media_type": "REELS", "upload_type": "resumable",
        "caption": item["caption"], "share_to_feed": "true", **sampul(item)})
    cid = c["id"]
    print("Wadah dibuat:", cid)
    with open(path, "rb") as f:
        data = f.read()
    req("POST", f"https://rupload.facebook.com/ig-api-upload/v23.0/{cid}", body=data,
        headers={"Authorization": "OAuth " + TOKEN, "offset": "0", "file_size": str(size),
                 "Content-Type": "application/octet-stream"})
    print("Video terunggah:", size, "byte")
    return tunggu_dan_terbitkan(ig, cid)


def main():
    if not TOKEN:
        sys.exit("Secret IG_TOKEN belum diisi")
    jadwal = json.load(open(FILE, encoding="utf-8"))
    now = datetime.datetime.now(datetime.timezone.utc)
    due = [i for i in jadwal if i.get("status") == "menunggu"
           and datetime.datetime.fromisoformat(i["waktu"]) <= now]
    if not due and os.environ.get("CEK") != "1":
        print("Tidak ada yang jatuh tempo.")
        return
    ig = ig_user_id()
    print("ID Instagram:", ig)
    if os.environ.get("CEK") == "1":
        print("Cek koneksi selesai, tidak ada yang diposting.")
        return
    gagal = False
    for item in due[:1]:  # satu reel per jalan, supaya jarak antar-posting tetap rapi
        print("Memproses:", item["id"])
        try:
            mid, link = unggah(ig, item)
            item.update(status="tayang", media_id=mid, link=link,
                        tayang_pada=datetime.datetime.now(datetime.timezone.utc).isoformat())
            print("TAYANG:", link)
        except Exception as e:
            item["percobaan"] = item.get("percobaan", 0) + 1
            item["error_terakhir"] = str(e)[:500]
            if item["percobaan"] >= 3:
                item["status"] = "gagal"
            print("GAGAL:", e)
            gagal = True
    json.dump(jadwal, open(FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    if gagal:
        sys.exit(1)


if __name__ == "__main__":
    main()
