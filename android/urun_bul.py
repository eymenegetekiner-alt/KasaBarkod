# -*- coding: utf-8 -*-
"""Barkoddan urun adi ve fiyati bulma (internet).
1) marketfiyati.org.tr (TUBITAK) - zincir market fiyatlari
2) Open Food Facts - sadece urun adi
"""
import json
import ssl
import urllib.request

try:
    import certifi
    _SSL = ssl.create_default_context(cafile=certifi.where())
except Exception:
    _SSL = ssl.create_default_context()

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/138.0 Safari/537.36")
MF_API = "https://api.marketfiyati.org.tr/api/v2"


def _post(url, veri, sure=8):
    istek = urllib.request.Request(
        url, data=json.dumps(veri).encode("utf-8"), method="POST",
        headers={"content-type": "application/json", "user-agent": _UA,
                 "origin": "https://marketfiyati.org.tr",
                 "referer": "https://marketfiyati.org.tr/"})
    with urllib.request.urlopen(istek, timeout=sure, context=_SSL) as c:
        return json.loads(c.read().decode("utf-8"))


def _get(url, sure=8):
    istek = urllib.request.Request(url, headers={"user-agent": "KasaBarkod/1.0"})
    with urllib.request.urlopen(istek, timeout=sure, context=_SSL) as c:
        return json.loads(c.read().decode("utf-8"))


def _marketfiyati(kod):
    for uc, veri in (("searchByIdentity", {"identity": kod, "identityType": "id"}),
                     ("search", {"keywords": kod})):
        try:
            cevap = _post(f"{MF_API}/{uc}", veri)
        except Exception:
            continue
        icerik = (cevap or {}).get("content") or []
        # once barkodu birebir eslesen urunu sec
        secilen = None
        for u in icerik:
            if str(u.get("id", "")).strip() == kod:
                secilen = u
                break
        if secilen is None and uc == "searchByIdentity" and icerik:
            secilen = icerik[0]
        if secilen is None and len(icerik) == 1:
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
        if ad:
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


def urun_bul(kod):
    """{"ad": str, "fiyat": float|None, "en_az": float, "en_cok": float, "kaynak": str} veya None"""
    for kaynak, fonk in (("marketfiyati.org.tr", _marketfiyati), ("Open Food Facts", _openfoodfacts)):
        try:
            sonuc = fonk(kod)
        except Exception:
            sonuc = None
        if sonuc:
            ad, fiyatlar = sonuc
            if fiyatlar:
                fiyatlar.sort()
                orta = fiyatlar[len(fiyatlar) // 2]
                return {"ad": ad[:80], "fiyat": round(orta, 2), "en_az": fiyatlar[0],
                        "en_cok": fiyatlar[-1], "kaynak": kaynak}
            return {"ad": ad[:80], "fiyat": None, "en_az": 0, "en_cok": 0, "kaynak": kaynak}
    return None


if __name__ == "__main__":
    import sys
    print(urun_bul(sys.argv[1] if len(sys.argv) > 1 else "8690123792047"))
