# -*- coding: utf-8 -*-
"""Barkoddan urun adi ve fiyati bulma (internet).
1) marketfiyati.org.tr (TUBITAK) - zincir market fiyatlari
2) Open Food Facts - sadece urun adi
"""
import json
import os
import ssl
import time
import urllib.error
import urllib.request

KAYIT_DOSYASI = None   # kasabarkod.py ayarlar


def _kaydet(metin):
    if not KAYIT_DOSYASI:
        return
    try:
        with open(KAYIT_DOSYASI, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + metin[:600] + "\n")
    except Exception:
        pass

def _ssl_baglami():
    # 1) Windows/macOS sertifika deposu (eksik ara sertifikalari da bulur)
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        pass
    # 2) certifi
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


_SSL = _ssl_baglami()


_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/138.0 Safari/537.36")
MF_API = "https://api.marketfiyati.org.tr/api/v2"


def _post(url, veri, sure=8):
    try:
        cevap = _post_ham(url, veri, sure)
    except Exception as e:
        _kaydet(f"POST {url} {json.dumps({k: v for k, v in veri.items() if k != 'depots'}, ensure_ascii=False)} -> HATA {e!r}")
        raise
    ozet = (f"{len(cevap)} kayit" if isinstance(cevap, list)
            else f"{len((cevap or {}).get('content') or [])} urun, anahtarlar={list((cevap or {}).keys())[:6]}")
    _kaydet(f"POST {url} {json.dumps({k: v for k, v in veri.items() if k != 'depots'}, ensure_ascii=False)}"
            f" depo={len(veri.get('depots') or [])} -> {ozet}")
    if isinstance(cevap, dict) and cevap.get("content"):
        u = cevap["content"][0]
        _kaydet(f"   ilk: id={u.get('id')} {u.get('brand')} {u.get('title')} fiyat_sayisi={len(u.get('productDepotInfoList') or [])}")
    return cevap


def _post_ham(url, veri, sure=8):
    istek = urllib.request.Request(
        url, data=json.dumps(veri).encode("utf-8"), method="POST",
        headers={"content-type": "application/json", "user-agent": _UA,
                 "origin": "https://marketfiyati.org.tr",
                 "referer": "https://marketfiyati.org.tr/"})
    with urllib.request.urlopen(istek, timeout=sure, context=_SSL) as c:
        return json.loads(c.read().decode("utf-8"))


def _get(url, sure=8):
    istek = urllib.request.Request(url, headers={"user-agent": "KasaBarkod/1.0"})
    try:
        with urllib.request.urlopen(istek, timeout=sure, context=_SSL) as c:
            v = json.loads(c.read().decode("utf-8"))
    except Exception as e:
        _kaydet(f"GET {url} -> HATA {e!r}")
        raise
    _kaydet(f"GET {url} -> status={v.get('status')} ad={(v.get('product') or {}).get('product_name')}")
    return v


# Fiyatlar konuma gore verilir. Varsayilan: Istanbul. ayarlar.json ile degistirilebilir:
# {"enlem": 39.92, "boylam": 32.85, "mesafe": 10}
KONUM = {"enlem": 41.0082, "boylam": 28.9784, "mesafe": 10}


def konum_ayarla(enlem, boylam, mesafe=10):
    KONUM.update(enlem=float(enlem), boylam=float(boylam), mesafe=int(mesafe))


def _depolar():
    try:
        cevap = _post(f"{MF_API}/nearest", {"latitude": KONUM["enlem"], "longitude": KONUM["boylam"],
                                             "distance": KONUM["mesafe"]})
        return [d.get("id") for d in cevap if d.get("id")]
    except Exception:
        return []


_TR = str.maketrans("çğıöşüâîûÇĞİÖŞÜ", "cgiosuaiucgiosu")
_GEREKSIZ = {"x", "g", "gr", "kg", "ml", "lt", "l", "pack", "paket", "adet", "li", "lu", "lı", "lü"}


def _sade(metin):
    return metin.lower().translate(_TR)


def _kelimeler(metin, turkce=False):
    sonuc, gorulen = [], set()
    for k in metin.replace(",", " ").replace("/", " ").split():
        sade = _sade(k)
        if any(ch.isdigit() for ch in k) or sade in _GEREKSIZ or len(k) < 2:
            continue
        if sade in gorulen:          # Ulker / Ülker gibi tekrarlar
            continue
        gorulen.add(sade)
        sonuc.append(k.lower() if turkce else sade)
    return sonuc


def _benzerlik(aranan, aday):
    a = set(_kelimeler(aranan))
    b = set(_kelimeler(aday))
    return len(a & b) / max(1, len(a))


def _ad_aramalari(ad):
    """Hem Turkce harfli hem cevrilmis kisa aramalar:
    'Ülker Probis Sandwich 10 Pack' -> ['ülker probis sandwich', 'ulker probis sandwich', 'ülker probis', 'ulker probis']"""
    aramalar = []
    tr, ascii_ = _kelimeler(ad, turkce=True), _kelimeler(ad)
    for n in (3, 2):
        for k in (tr, ascii_):
            if len(k) >= n:
                q = " ".join(k[:n])
                if q not in aramalar:
                    aramalar.append(q)
    return aramalar or [ad]


def _urun_sec(icerik, kod, aranan_ad=None):
    for u in icerik:
        if str(u.get("id", "")).strip() == kod:
            return u
    if aranan_ad:
        def puan(u):
            return _benzerlik(aranan_ad, f"{u.get('brand', '')} {u.get('title', '')}")
        en_iyi = max(icerik, key=puan, default=None)
        if en_iyi and puan(en_iyi) >= 0.99:   # aranan kelimelerin hepsi gecmeli
            return en_iyi
    return None


def _marketfiyati(kod, aranan_ad=None):
    depolar = _depolar()
    ortak = {"latitude": KONUM["enlem"], "longitude": KONUM["boylam"], "distance": KONUM["mesafe"],
             "pages": 0, "size": 24}
    if depolar:
        ortak["depots"] = depolar
    denemeler = []
    if kod and kod != "-":
        denemeler += [("searchByIdentity", dict(ortak, identity=kod, identityType="id")),
                      ("search", dict(ortak, keywords=kod))]
    if aranan_ad:
        for q in _ad_aramalari(aranan_ad):
            denemeler.append(("search", dict(ortak, keywords=q)))
    for uc, veri in denemeler:
        try:
            cevap = _post(f"{MF_API}/{uc}", veri)
        except Exception:
            continue
        icerik = (cevap or {}).get("content") or []
        if not icerik:
            continue
        secilen = _urun_sec(icerik, kod, veri.get("keywords") if uc == "search" and aranan_ad else None)
        if secilen is None and uc == "searchByIdentity":
            secilen = icerik[0]
        if secilen is None:
            continue
        ad = (secilen.get("title") or "").strip()
        marka = (secilen.get("brand") or "").strip()
        if marka and marka.lower() not in ad.lower():
            ad = f"{marka} {ad}"
        fiyatlar = []
        for d in secilen.get("productDepotInfoList") or []:
            try:
                f = float(d.get("price"))
                if f > 0:
                    fiyatlar.append(f)
            except (TypeError, ValueError):
                pass
        if ad and fiyatlar:
            return ad, fiyatlar
    return None


def _openfoodfacts(kod):
    try:
        v = _get(f"https://world.openfoodfacts.org/api/v2/product/{kod}.json"
                 "?fields=product_name,product_name_tr,brands,quantity")
    except Exception:
        return None
    if v.get("status") != 1:
        return None
    p = v.get("product") or {}
    ad = (p.get("product_name_tr") or p.get("product_name") or "").strip()
    if not ad:
        return None
    marka = (p.get("brands") or "").split(",")[0].strip()
    if marka and marka.lower() not in ad.lower():
        ad = f"{marka} {ad}"
    if p.get("quantity"):
        ad = f"{ad} {p['quantity']}"
    return ad, []


def _sonuc(ad, fiyatlar, kaynak):
    if fiyatlar:
        fiyatlar = sorted(fiyatlar)
        return {"ad": ad[:80], "fiyat": round(fiyatlar[len(fiyatlar) // 2], 2), "en_az": fiyatlar[0],
                "en_cok": fiyatlar[-1], "kaynak": kaynak}
    return {"ad": ad[:80], "fiyat": None, "en_az": 0, "en_cok": 0, "kaynak": kaynak}


def urun_bul(kod):
    """{"ad", "fiyat" (veya None), "en_az", "en_cok", "kaynak"} ya da None"""
    try:
        mf = _marketfiyati(kod)
    except Exception:
        mf = None
    if mf:
        return _sonuc(mf[0], mf[1], "marketfiyati.org.tr")
    try:
        off = _openfoodfacts(kod)
    except Exception:
        off = None
    if off:
        # adi bulundu: ayni urunu adiyla market fiyatlarinda ara
        try:
            mf = _marketfiyati(kod, aranan_ad=off[0])
        except Exception:
            mf = None
        if mf:
            return _sonuc(mf[0], mf[1], "marketfiyati.org.tr")
        return _sonuc(off[0], [], "Open Food Facts")
    return None


def ada_gore_bul(ad):
    """Kullanicinin yazdigi adla market fiyatlarinda arar. Bulamazsa None."""
    ad = (ad or "").strip()
    if not ad:
        return None
    try:
        mf = _marketfiyati("-", aranan_ad=ad)
    except Exception:
        mf = None
    if mf:
        return _sonuc(mf[0], mf[1], "marketfiyati.org.tr")
    return None


if __name__ == "__main__":
    import sys
    print(urun_bul(sys.argv[1] if len(sys.argv) > 1 else "8690123792047"))
