# KasaBarkod

**İndir:** https://python-expert.itch.io/kasabarkod

Kamerayla barkod okuyan kasa uygulaması (Windows, Python).

## Çalıştırma
`baslat.bat` dosyasına çift tıklayın. İlk açılışta gerekli kütüphaneler kurulur.
Elle kurmak için: `pip install -r requirements.txt` ve ardından `python kasabarkod.py`

## Özellikler
- Açılışta kamera seçimi
- Kameraya tutulan barkodu otomatik okur, ürünü sepete ekler
- Kayıtlı olmayan barkodda eşya adı ve fiyat sorar, sonraki okutmalarda hatırlar
- Sepet: adet artır/azalt, sil, boşalt
- İndirim kodu (yüzde veya TL). Varsayılan kodlar: INDIRIM10, INDIRIM20, 50TL
- Satış geçmişi ve toplam ciro
- Barkod çizgileri okunamazsa altındaki rakamları kameradan okur (Python 3.12 gerekir)
- Kayıtlı olmayan barkodun adını ve fiyatını marketfiyati.org.tr üzerinden bulur
- Kamera yoksa barkod elle ya da USB barkod okuyucuyla girilebilir

Veriler uygulama klasöründe `urunler.json`, `indirimler.json` ve `satislar.json` dosyalarında tutulur.

## Android (APK)
`android/` klasöründe tablet için Kivy sürümü var. GitHub her yüklemede APK'yı otomatik derler
(Actions > "APK Derle"). Bitince APK, repodaki **Releases** bölümünden indirilebilir.
