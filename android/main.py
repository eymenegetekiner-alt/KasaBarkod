# -*- coding: utf-8 -*-
"""KasaBarkod - Android (Kivy) surumu. Kamerayla barkod okuyan kasa."""
import os
import json
import time
from datetime import datetime
import threading

from urun_bul import urun_bul, ada_gore_bul

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.textinput import TextInput
from kivy.uix.popup import Popup
from kivy.uix.spinner import Spinner
from kivy.uix.screenmanager import ScreenManager, Screen, NoTransition
from kivy.graphics import Color, Rectangle, Line
from kivy.utils import platform, get_color_from_hex as hx

try:
    from PIL import Image, ImageOps, ImageFilter
    from pyzbar import pyzbar
    BARKOD_VAR = True
except Exception:  # masaustunde libzbar yoksa
    BARKOD_VAR = False

SIYAH = hx("#000000")
PANEL = hx("#111111")
KUTU = hx("#1c1c1c")
YAZI = hx("#f2f2f2")
SOLUK = hx("#9a9a9a")
YESIL = hx("#22c55e")
MAVI = hx("#3b82f6")
KIRMIZI = hx("#ef4444")
SARI = hx("#facc15")
GRI = hx("#2a2a2a")

BEKLEME = 2.5
VARSAYILAN_INDIRIMLER = {
    "INDIRIM10": {"tur": "yuzde", "deger": 10},
    "INDIRIM20": {"tur": "yuzde", "deger": 20},
    "50TL": {"tur": "tl", "deger": 50},
}

Window.clearcolor = SIYAH


# ------------------------------------------------------------- yardimcilar
def tl(sayi):
    s = f"{sayi:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return s + " TL"


def fiyat_coz(metin):
    metin = metin.strip().upper().replace("TL", "").replace(" ", "")
    if "," in metin:
        metin = metin.replace(".", "").replace(",", ".")
    deger = float(metin)
    if deger < 0:
        raise ValueError
    return round(deger, 2)


def arkaplan(widget, renk):
    with widget.canvas.before:
        Color(*renk)
        r = Rectangle(pos=widget.pos, size=widget.size)
    widget.bind(pos=lambda w, v: setattr(r, "pos", v), size=lambda w, v: setattr(r, "size", v))


def yazi(metin, boyut=15, renk=YAZI, kalin=False, hiza="left", **kw):
    l = Label(text=metin, font_size=sp(boyut), color=renk, bold=kalin, halign=hiza,
              valign="middle", **kw)
    l.bind(size=lambda w, v: setattr(w, "text_size", v))
    return l


def buton(metin, komut, renk=GRI, boyut=15, **kw):
    b = Button(text=metin, font_size=sp(boyut), bold=True, background_normal="",
               background_down="", background_color=renk, color=(1, 1, 1, 1), **kw)
    b.bind(on_release=lambda *_: komut())
    return b


def giris(ipucu="", **kw):
    return TextInput(hint_text=ipucu, multiline=False, font_size=sp(16),
                     background_normal="", background_active="",
                     background_color=KUTU, foreground_color=YAZI,
                     hint_text_color=SOLUK, cursor_color=YAZI,
                     padding=[dp(10), dp(10)], **kw)


def mesaj(baslik, metin):
    kutu = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(12))
    kutu.add_widget(yazi(metin, 16, hiza="center"))
    p = Popup(title=baslik, content=kutu, size_hint=(0.5, 0.35), separator_color=MAVI)
    kutu.add_widget(buton("Tamam", p.dismiss, MAVI, size_hint_y=None, height=dp(48)))
    p.open()


def onayla(baslik, metin, evet):
    kutu = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(12))
    kutu.add_widget(yazi(metin, 17, hiza="center"))
    satir = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(10))
    p = Popup(title=baslik, content=kutu, size_hint=(0.5, 0.38), separator_color=MAVI)

    def tamam():
        p.dismiss()
        evet()
    satir.add_widget(buton("Evet", tamam, YESIL))
    satir.add_widget(buton("Vazgeç", p.dismiss))
    kutu.add_widget(satir)
    p.open()


# ------------------------------------------------------------- kamera
class KameraAlani(FloatLayout):
    """Kamera goruntusu + barkod tarama."""

    def __init__(self, uygulama, index, **kw):
        super().__init__(**kw)
        self.uyg = uygulama
        self.kamera = None
        arkaplan(self, hx("#0a0a0a"))
        self.bilgi = yazi("Kamera açılıyor...", 16, SOLUK, hiza="center",
                          pos_hint={"x": 0, "y": 0}, size_hint=(1, 1))
        self.add_widget(self.bilgi)
        if index is None:
            self.bilgi.text = "Kamera kapalı - barkodu aşağıya yazın"
            return
        try:
            from kivy.uix.camera import Camera
            self.kamera = Camera(index=index, resolution=(1280, 720), play=True,
                                 allow_stretch=True, keep_ratio=True,
                                 pos_hint={"x": 0, "y": 0}, size_hint=(1, 1))
            self.add_widget(self.kamera)
            self.bilgi.text = ""
        except Exception as e:
            self.kamera = None
            self.bilgi.text = f"Kamera açılamadı.\n{e}"
            return
        # nisan cercevesi
        with self.canvas.after:
            Color(1, 1, 1, 0.6)
            self.nisan = Line(rectangle=(0, 0, 0, 0), width=1.2)
        self.bind(pos=self._nisan, size=self._nisan)
        if not BARKOD_VAR:
            self.bilgi.text = "Barkod kütüphanesi yüklenemedi"
        self.olay = Clock.schedule_interval(self.tara, 0.3)
        Clock.schedule_once(self.odakla, 1.5)

    def odakla(self, *_):
        """Android kamerada surekli otomatik odagi ac."""
        try:
            ac = self.kamera._camera._android_camera
            p = ac.getParameters()
            modlar = p.getSupportedFocusModes()
            for mod in ("continuous-picture", "continuous-video", "auto"):
                if modlar.contains(mod):
                    p.setFocusMode(mod)
                    break
            ac.setParameters(p)
        except Exception:
            pass

    def _nisan(self, *_):
        w, h = self.size
        self.nisan.rectangle = (self.x + w * 0.1, self.y + h * 0.2, w * 0.8, h * 0.6)

    def tara(self, _dt):
        if not BARKOD_VAR or self.kamera is None:
            return
        tex = self.kamera.texture
        if tex is None:
            return
        try:
            gorsel = Image.frombytes("RGBA", tex.size, tex.pixels).convert("L")
            sonuclar = pyzbar.decode(gorsel)
            if not sonuclar:
                # kotu kamera: ortayi kirp, buyut, kontrast ve netlik artir
                w, h = gorsel.size
                parca = gorsel.crop((int(w * 0.1), int(h * 0.2), int(w * 0.9), int(h * 0.8)))
                if parca.size[0] < 1400:
                    parca = parca.resize((parca.size[0] * 2, parca.size[1] * 2), Image.BICUBIC)
                parca = ImageOps.autocontrast(parca, cutoff=1)
                parca = parca.filter(ImageFilter.UnsharpMask(radius=3, percent=180, threshold=2))
                sonuclar = pyzbar.decode(parca)
        except Exception:
            return
        for s in sonuclar:
            kod = s.data.decode("utf-8", "ignore").strip()
            if kod:
                self.uyg.barkod_okundu(kod)

    def durdur(self):
        if getattr(self, "olay", None):
            self.olay.cancel()
        if self.kamera:
            self.kamera.play = False
            try:
                self.kamera._camera.stop()
            except Exception:
                pass
            self.kamera = None


# ------------------------------------------------------------- ekranlar
class BaslangicEkrani(Screen):
    def __init__(self, uyg, **kw):
        super().__init__(**kw)
        self.uyg = uyg
        kok = FloatLayout()
        kutu = BoxLayout(orientation="vertical", spacing=dp(16), size_hint=(None, None),
                         width=dp(460), height=dp(360), pos_hint={"center_x": 0.5, "center_y": 0.5})
        kutu.add_widget(yazi("KasaBarkod", 40, kalin=True, hiza="center", size_hint_y=None, height=dp(70)))
        kutu.add_widget(yazi("Hangi kamera kullanılsın?", 18, SOLUK, hiza="center",
                             size_hint_y=None, height=dp(30)))
        if platform == "android":
            secenekler = ["Arka kamera", "Ön kamera"]
        else:
            secenekler = ["Kamera 0", "Kamera 1", "Kamera 2"]
        self.secim = Spinner(text=secenekler[0], values=secenekler, size_hint_y=None, height=dp(54),
                             font_size=sp(18), background_normal="", background_color=KUTU,
                             color=YAZI)
        kutu.add_widget(self.secim)
        kutu.add_widget(buton("BAŞLAT", self.baslat, YESIL, 20, size_hint_y=None, height=dp(62)))
        kutu.add_widget(buton("Kamerasız devam et (elle barkod gir)", lambda: uyg.ana_ekrana(None),
                              SIYAH, 14, size_hint_y=None, height=dp(40)))
        kok.add_widget(kutu)
        self.add_widget(kok)

    def baslat(self):
        self.uyg.ana_ekrana(self.secim.values.index(self.secim.text))


class SepetSatiri(BoxLayout):
    def __init__(self, uyg, kalem, **kw):
        super().__init__(size_hint_y=None, height=dp(52), spacing=dp(6), padding=[dp(6), dp(4)], **kw)
        arkaplan(self, KUTU)
        self.add_widget(yazi(kalem["ad"], 15, shorten=True, shorten_from="right"))
        self.add_widget(yazi(f"x{kalem['adet']}", 15, SOLUK, hiza="center", size_hint_x=None, width=dp(44)))
        self.add_widget(yazi(tl(kalem["fiyat"] * kalem["adet"]), 15, hiza="right",
                             size_hint_x=None, width=dp(110)))
        b = kalem["barkod"]
        self.add_widget(buton("+", lambda: uyg.adet_degistir(b, 1), GRI, 18, size_hint_x=None, width=dp(42)))
        self.add_widget(buton("-", lambda: uyg.adet_degistir(b, -1), GRI, 18, size_hint_x=None, width=dp(42)))
        self.add_widget(buton("X", lambda: uyg.adet_degistir(b, -10 ** 6), KIRMIZI, 15,
                              size_hint_x=None, width=dp(42)))


class AnaEkran(Screen):
    def __init__(self, uyg, kamera_index, **kw):
        super().__init__(**kw)
        self.uyg = uyg
        kok = BoxLayout(orientation="horizontal", padding=dp(12), spacing=dp(12))

        # ---- sol
        sol = BoxLayout(orientation="vertical", spacing=dp(8))
        self.kamera = KameraAlani(uyg, kamera_index)
        sol.add_widget(self.kamera)
        self.durum = yazi("Barkodu çerçevenin içine, 10-20 cm uzaktan tutun", 17, SOLUK, size_hint_y=None, height=dp(34))
        sol.add_widget(self.durum)
        elle = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(8))
        self.elle = giris("Barkod numarası")
        self.elle.bind(on_text_validate=lambda *_: self.elle_ekle())
        elle.add_widget(self.elle)
        elle.add_widget(buton("Ekle", self.elle_ekle, MAVI, size_hint_x=None, width=dp(90)))
        sol.add_widget(elle)
        alt = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(8))
        alt.add_widget(buton("Ürünler", uyg.urunler_penceresi))
        alt.add_widget(buton("İndirim Kodları", uyg.indirim_penceresi))
        alt.add_widget(buton("Satış Geçmişi", uyg.gecmis_penceresi))
        alt.add_widget(buton("Kamera Değiştir", uyg.kamera_degistir))
        sol.add_widget(alt)
        kok.add_widget(sol)

        # ---- sag panel
        sag = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(430),
                        padding=dp(12), spacing=dp(8))
        arkaplan(sag, PANEL)
        sag.add_widget(yazi("SEPET", 22, kalin=True, size_hint_y=None, height=dp(38)))
        kaydir = ScrollView(do_scroll_x=False)
        self.liste = GridLayout(cols=1, spacing=dp(4), size_hint_y=None)
        self.liste.bind(minimum_height=self.liste.setter("height"))
        kaydir.add_widget(self.liste)
        sag.add_widget(kaydir)
        sag.add_widget(buton("Sepeti Boşalt", uyg.sepeti_bosalt, GRI, 14, size_hint_y=None, height=dp(40)))

        sag.add_widget(yazi("İndirim kodu", 13, SOLUK, size_hint_y=None, height=dp(22)))
        ind = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        self.indirim = giris("Kodu yazın")
        self.indirim.bind(on_text_validate=lambda *_: uyg.indirim_uygula())
        ind.add_widget(self.indirim)
        ind.add_widget(buton("Uygula", uyg.indirim_uygula, MAVI, size_hint_x=None, width=dp(100)))
        sag.add_widget(ind)
        self.indirim_bilgi = yazi("", 14, SOLUK, size_hint_y=None, height=dp(24))
        sag.add_widget(self.indirim_bilgi)

        tablo = GridLayout(cols=2, size_hint_y=None, height=dp(120))
        tablo.add_widget(yazi("Ara toplam", 16, SOLUK))
        self.ara = yazi(tl(0), 16, hiza="right")
        tablo.add_widget(self.ara)
        tablo.add_widget(yazi("İndirim", 16, SOLUK))
        self.ind_tutar = yazi("- " + tl(0), 16, SARI, hiza="right")
        tablo.add_widget(self.ind_tutar)
        tablo.add_widget(yazi("TOPLAM", 24, kalin=True))
        self.toplam = yazi(tl(0), 30, YESIL, kalin=True, hiza="right")
        tablo.add_widget(self.toplam)
        sag.add_widget(tablo)
        sag.add_widget(buton("SATIŞI TAMAMLA", uyg.satisi_tamamla, YESIL, 20, size_hint_y=None, height=dp(64)))
        kok.add_widget(sag)
        self.add_widget(kok)

    def elle_ekle(self):
        kod = self.elle.text.strip()
        self.elle.text = ""
        if kod:
            self.uyg.barkod_ekle(kod)


# ------------------------------------------------------------- uygulama
class KasaBarkodApp(App):
    title = "KasaBarkod"

    def build(self):
        self.klasor = self.user_data_dir
        self.urun_dosya = os.path.join(self.klasor, "urunler.json")
        self.indirim_dosya = os.path.join(self.klasor, "indirimler.json")
        self.satis_dosya = os.path.join(self.klasor, "satislar.json")
        self.urunler = self.oku(self.urun_dosya, {})
        self.indirimler = self.oku(self.indirim_dosya, None)
        if self.indirimler is None:
            self.indirimler = dict(VARSAYILAN_INDIRIMLER)
            self.yaz(self.indirim_dosya, self.indirimler)
        self.sepet = []
        self.aktif_indirim = None
        self.son_okunan = {}
        self.pencere_acik = False
        self.ana = None
        self.araniyor = set()
        self.internet_sonuclari = {}
        self.sorma_bitis = {}
        self.adaylar = {}

        self.sm = ScreenManager(transition=NoTransition())
        self.sm.add_widget(BaslangicEkrani(self, name="baslangic"))
        if platform == "android":
            try:
                from android.permissions import request_permissions, Permission
                request_permissions([Permission.CAMERA])
            except Exception:
                pass
        return self.sm

    # ---------------------------------------------------- dosya
    def oku(self, yol, varsayilan):
        try:
            with open(yol, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return varsayilan

    def yaz(self, yol, veri):
        gecici = yol + ".tmp"
        with open(gecici, "w", encoding="utf-8") as f:
            json.dump(veri, f, ensure_ascii=False, indent=2)
        os.replace(gecici, yol)

    # ---------------------------------------------------- ekran gecisleri
    def ana_ekrana(self, index):
        if platform == "android" and index is not None:
            try:
                from android.permissions import check_permission, Permission
                if not check_permission(Permission.CAMERA):
                    mesaj("Kamera izni", "Kamera izni verilmedi.\nAyarlardan izin verip tekrar deneyin.")
                    from android.permissions import request_permissions
                    request_permissions([Permission.CAMERA])
                    return
            except Exception:
                pass
        if self.sm.has_screen("ana"):
            self.sm.remove_widget(self.sm.get_screen("ana"))
        self.ana = AnaEkran(self, index, name="ana")
        self.sm.add_widget(self.ana)
        self.sm.current = "ana"
        self.sepeti_ciz()

    def kamera_degistir(self):
        if self.ana:
            self.ana.kamera.durdur()
        self.sm.current = "baslangic"

    def on_pause(self):
        return True

    def on_stop(self):
        if self.ana:
            self.ana.kamera.durdur()

    # ---------------------------------------------------- sepet
    def barkod_okundu(self, kod):
        if self.pencere_acik:
            return
        simdi = time.time()
        # yanlis okumalari ele: ayni numara 2 sn icinde en az 2 kez okunmali
        self.adaylar = {k: v for k, v in self.adaylar.items() if simdi - v[1] < 2.0}
        sayi = self.adaylar.get(kod, (0, 0))[0] + 1
        self.adaylar[kod] = (sayi, simdi)
        if sayi < 2:
            return
        onceki = self.son_okunan.get(kod, 0)
        self.son_okunan[kod] = simdi
        if simdi - onceki < BEKLEME:   # barkod hala kamerada, tekrar ekleme
            return
        self.barkod_ekle(kod)

    def barkod_ekle(self, kod):
        kod = "".join(kod.split())
        if not kod:
            return
        urun = self.urunler.get(kod)
        if urun is None:
            self.internette_ara(kod)
            return
        for k in self.sepet:
            if k["barkod"] == kod:
                k["adet"] += 1
                break
        else:
            self.sepet.append({"barkod": kod, "ad": urun["ad"], "fiyat": urun["fiyat"], "adet": 1})
        if self.ana:
            self.ana.durum.text = f"Eklendi: {urun['ad']}  -  {tl(urun['fiyat'])}"
            self.ana.durum.color = YESIL
        self.sepeti_ciz()

    def durum_yaz(self, metin, renk):
        if self.ana:
            self.ana.durum.text = metin
            self.ana.durum.color = renk

    def internette_ara(self, kod):
        if kod in self.araniyor:
            return
        if time.time() < self.sorma_bitis.get(kod, 0):   # yakin zamanda iptal edildi
            return
        if kod in self.internet_sonuclari:
            self.internet_sonucu(kod, self.internet_sonuclari[kod])
            return
        self.araniyor.add(kod)
        self.durum_yaz(f"{kod} internette aranıyor...", SARI)

        def ara():
            try:
                sonuc = urun_bul(kod)
            except Exception:
                sonuc = None
            Clock.schedule_once(lambda *_: self.internet_sonucu(kod, sonuc))
        threading.Thread(target=ara, daemon=True).start()

    def internet_sonucu(self, kod, sonuc):
        self.araniyor.discard(kod)
        self.internet_sonuclari[kod] = sonuc
        if kod in self.urunler:
            self.barkod_ekle(kod)
            return
        if sonuc and sonuc["fiyat"]:
            self.urunler[kod] = {"ad": sonuc["ad"], "fiyat": sonuc["fiyat"]}
            self.yaz(self.urun_dosya, self.urunler)
            self.barkod_ekle(kod)
            self.durum_yaz(f"İnternetten bulundu: {sonuc['ad']} - {tl(sonuc['fiyat'])}", YESIL)
            return
        if sonuc:
            self.durum_yaz(f"Adı bulundu, fiyatını yazın: {sonuc['ad']}", SARI)
        else:
            self.durum_yaz(f"{kod} internette bulunamadı, adını ve fiyatını yazın", SARI)
        if not self.pencere_acik:
            self.yeni_urun_sor(kod, sonuc["ad"] if sonuc else "")

    def adet_degistir(self, barkod, fark):
        for k in list(self.sepet):
            if k["barkod"] == barkod:
                k["adet"] += fark
                if k["adet"] <= 0:
                    self.sepet.remove(k)
        self.sepeti_ciz()

    def sepeti_bosalt(self):
        if not self.sepet:
            return

        def bosalt():
            self.sepet.clear()
            self.indirimi_kaldir()
            self.sepeti_ciz()
        onayla("Sepeti boşalt", "Sepetteki tüm ürünler silinsin mi?", bosalt)

    def hesapla(self):
        ara = round(sum(k["fiyat"] * k["adet"] for k in self.sepet), 2)
        indirim = 0.0
        if self.aktif_indirim in self.indirimler:
            d = self.indirimler[self.aktif_indirim]
            indirim = ara * d["deger"] / 100 if d["tur"] == "yuzde" else d["deger"]
        indirim = round(min(indirim, ara), 2)
        return ara, indirim, round(ara - indirim, 2)

    def sepeti_ciz(self):
        if not self.ana:
            return
        self.ana.liste.clear_widgets()
        for k in self.sepet:
            self.ana.liste.add_widget(SepetSatiri(self, k))
        ara, indirim, toplam = self.hesapla()
        self.ana.ara.text = tl(ara)
        self.ana.ind_tutar.text = "- " + tl(indirim)
        self.ana.toplam.text = tl(toplam)

    # ---------------------------------------------------- indirim
    def indirim_uygula(self):
        kod = self.ana.indirim.text.strip().upper()
        if not kod:
            self.indirimi_kaldir()
            return
        if kod not in self.indirimler:
            self.ana.indirim_bilgi.text = "Geçersiz indirim kodu"
            self.ana.indirim_bilgi.color = KIRMIZI
            return
        self.aktif_indirim = kod
        d = self.indirimler[kod]
        aciklama = f"%{d['deger']:g}" if d["tur"] == "yuzde" else tl(d["deger"])
        self.ana.indirim_bilgi.text = f"{kod} uygulandı ({aciklama} indirim)"
        self.ana.indirim_bilgi.color = YESIL
        self.sepeti_ciz()

    def indirimi_kaldir(self):
        self.aktif_indirim = None
        if self.ana:
            self.ana.indirim.text = ""
            self.ana.indirim_bilgi.text = ""
        self.sepeti_ciz()

    # ---------------------------------------------------- satis
    def satisi_tamamla(self):
        if not self.sepet:
            mesaj("Sepet boş", "Önce ürün okutun.")
            return
        ara, indirim, toplam = self.hesapla()

        def kaydet():
            satislar = self.oku(self.satis_dosya, [])
            satislar.append({
                "tarih": datetime.now().strftime("%d.%m.%Y %H:%M:%S"),
                "urunler": [dict(k) for k in self.sepet],
                "ara_toplam": ara, "indirim_kodu": self.aktif_indirim,
                "indirim": indirim, "toplam": toplam,
            })
            self.yaz(self.satis_dosya, satislar)
            self.sepet.clear()
            self.indirimi_kaldir()
            self.ana.durum.text = f"Satış kaydedildi: {tl(toplam)}"
            self.ana.durum.color = YESIL
        onayla("Satışı tamamla", f"Toplam: {tl(toplam)}\n\nSatış tamamlansın mı?", kaydet)

    # ---------------------------------------------------- pencereler
    def yeni_urun_sor(self, kod, onerilen_ad=""):
        self.pencere_acik = True
        kutu = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(10))
        kutu.add_widget(yazi("Bu barkod kayıtlı değil", 18, SARI, kalin=True, hiza="center",
                             size_hint_y=None, height=dp(30)))
        kutu.add_widget(yazi(kod, 14, SOLUK, hiza="center", size_hint_y=None, height=dp(24)))
        ad = giris("Eşya adı", size_hint_y=None, height=dp(50))
        fiyat = giris("Fiyat (TL)", size_hint_y=None, height=dp(50), input_type="number")
        ad.text = onerilen_ad
        kutu.add_widget(ad)
        kutu.add_widget(fiyat)
        hata = yazi("", 14, KIRMIZI, hiza="center", size_hint_y=None, height=dp(22))

        def internette_bul():
            yazilan = ad.text.strip()
            if not yazilan:
                hata.color = SARI
                hata.text = "Önce eşya adını yazın"
                return
            hata.color = SARI
            hata.text = "Aranıyor..."

            def ara():
                try:
                    sonuc = ada_gore_bul(yazilan)
                except Exception:
                    sonuc = None
                Clock.schedule_once(lambda *_: bulundu(sonuc))
            threading.Thread(target=ara, daemon=True).start()

        def bulundu(sonuc):
            if sonuc and sonuc["fiyat"]:
                fiyat.text = f"{sonuc['fiyat']:.2f}".replace(".", ",")
                hata.color = YESIL
                hata.text = f"Bulundu: {sonuc['ad']}"
            else:
                hata.color = KIRMIZI
                hata.text = "Bulunamadı, adı farklı yazın ya da fiyatı girin"

        kutu.add_widget(buton("Fiyatı internette bul", internette_bul, MAVI, 14,
                              size_hint_y=None, height=dp(44)))
        kutu.add_widget(hata)
        satir = BoxLayout(size_hint_y=None, height=dp(54), spacing=dp(10))
        p = Popup(title="Yeni ürün", content=kutu, size_hint=(0.6, 0.66), auto_dismiss=False,
                  separator_color=MAVI)

        def kapat(iptal=True):
            self.pencere_acik = False
            self.son_okunan[kod] = time.time()
            if iptal:
                self.sorma_bitis[kod] = time.time() + 60   # 1 dakika tekrar sorma
            p.dismiss()

        def kaydet():
            a = ad.text.strip()
            try:
                f = fiyat_coz(fiyat.text)
            except ValueError:
                hata.color = KIRMIZI
                hata.text = "Fiyatı sayı olarak yazın (örn. 12,50)"
                return
            if not a:
                hata.color = KIRMIZI
                hata.text = "Eşya adını yazın"
                return
            self.urunler[kod] = {"ad": a, "fiyat": f}
            self.yaz(self.urun_dosya, self.urunler)
            kapat(iptal=False)
            self.barkod_ekle(kod)

        ad.bind(on_text_validate=lambda *_: setattr(fiyat, "focus", True))
        fiyat.bind(on_text_validate=lambda *_: kaydet())
        satir.add_widget(buton("Kaydet ve Ekle", kaydet, YESIL))
        satir.add_widget(buton("İptal", kapat))
        kutu.add_widget(satir)
        p.open()
        Clock.schedule_once(lambda *_: setattr(fiyat if onerilen_ad else ad, "focus", True), 0.2)

    def _liste_penceresi(self, baslik):
        kutu = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        kaydir = ScrollView(do_scroll_x=False)
        liste = GridLayout(cols=1, spacing=dp(4), size_hint_y=None)
        liste.bind(minimum_height=liste.setter("height"))
        kaydir.add_widget(liste)
        kutu.add_widget(kaydir)
        p = Popup(title=baslik, content=kutu, size_hint=(0.8, 0.85), separator_color=MAVI)
        return p, kutu, liste

    def urunler_penceresi(self):
        p, kutu, liste = self._liste_penceresi("Ürünler")

        def doldur():
            liste.clear_widgets()
            for b, u in sorted(self.urunler.items(), key=lambda x: x[1]["ad"].lower()):
                s = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(6), padding=[dp(6), 0])
                arkaplan(s, KUTU)
                s.add_widget(yazi(b, 14, SOLUK, size_hint_x=0.35))
                s.add_widget(yazi(u["ad"], 15))
                s.add_widget(yazi(tl(u["fiyat"]), 15, hiza="right", size_hint_x=None, width=dp(120)))
                s.add_widget(buton("Düzenle", lambda b=b: sec(b), GRI, 13, size_hint_x=None, width=dp(90)))
                s.add_widget(buton("Sil", lambda b=b: sil(b), KIRMIZI, 13, size_hint_x=None, width=dp(60)))
                liste.add_widget(s)

        form = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(6))
        g_b, g_a, g_f = giris("Barkod"), giris("Eşya adı"), giris("Fiyat")
        for g in (g_b, g_a, g_f):
            form.add_widget(g)

        def sec(b):
            u = self.urunler[b]
            g_b.text, g_a.text, g_f.text = b, u["ad"], f"{u['fiyat']:g}".replace(".", ",")

        def sil(b):
            self.urunler.pop(b, None)
            self.yaz(self.urun_dosya, self.urunler)
            doldur()

        def kaydet():
            try:
                f = fiyat_coz(g_f.text)
            except ValueError:
                return
            b, a = g_b.text.strip(), g_a.text.strip()
            if not b or not a:
                return
            self.urunler[b] = {"ad": a, "fiyat": f}
            self.yaz(self.urun_dosya, self.urunler)
            for k in self.sepet:
                if k["barkod"] == b:
                    k["ad"], k["fiyat"] = a, f
            self.sepeti_ciz()
            g_b.text = g_a.text = g_f.text = ""
            doldur()

        form.add_widget(buton("Kaydet", kaydet, YESIL, size_hint_x=None, width=dp(100)))
        kutu.add_widget(form)
        kutu.add_widget(buton("Kapat", p.dismiss, GRI, size_hint_y=None, height=dp(46)))
        doldur()
        p.open()

    def indirim_penceresi(self):
        p, kutu, liste = self._liste_penceresi("İndirim Kodları")

        def doldur():
            liste.clear_widgets()
            for k, d in self.indirimler.items():
                s = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(6), padding=[dp(6), 0])
                arkaplan(s, KUTU)
                s.add_widget(yazi(k, 16, kalin=True))
                s.add_widget(yazi(f"%{d['deger']:g}" if d["tur"] == "yuzde" else tl(d["deger"]), 16,
                                  hiza="right"))
                s.add_widget(buton("Sil", lambda k=k: sil(k), KIRMIZI, 13, size_hint_x=None, width=dp(60)))
                liste.add_widget(s)

        def sil(k):
            self.indirimler.pop(k, None)
            self.yaz(self.indirim_dosya, self.indirimler)
            if self.aktif_indirim == k:
                self.indirimi_kaldir()
            doldur()

        form = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(6))
        g_k = giris("Kod")
        tur = Spinner(text="% Yüzde", values=["% Yüzde", "TL Tutar"], size_hint_x=None, width=dp(130),
                      background_normal="", background_color=KUTU, color=YAZI)
        g_d = giris("Değer")

        def ekle():
            k = g_k.text.strip().upper()
            try:
                v = fiyat_coz(g_d.text)
            except ValueError:
                return
            if not k or (tur.text == "% Yüzde" and v > 100):
                return
            self.indirimler[k] = {"tur": "yuzde" if tur.text == "% Yüzde" else "tl", "deger": v}
            self.yaz(self.indirim_dosya, self.indirimler)
            g_k.text = g_d.text = ""
            doldur()
            self.sepeti_ciz()

        for w in (g_k, tur, g_d):
            form.add_widget(w)
        form.add_widget(buton("Ekle", ekle, YESIL, size_hint_x=None, width=dp(90)))
        kutu.add_widget(form)
        kutu.add_widget(buton("Kapat", p.dismiss, GRI, size_hint_y=None, height=dp(46)))
        doldur()
        p.open()

    def gecmis_penceresi(self):
        p, kutu, liste = self._liste_penceresi("Satış Geçmişi")
        satislar = self.oku(self.satis_dosya, [])
        genel = 0.0
        for s in reversed(satislar):
            satir = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(6), padding=[dp(6), 0])
            arkaplan(satir, KUTU)
            adet = sum(k["adet"] for k in s["urunler"])
            satir.add_widget(yazi(s["tarih"], 15))
            satir.add_widget(yazi(f"{adet} ürün", 15, SOLUK, hiza="center"))
            ind = ("- " + tl(s["indirim"])) if s["indirim"] else ""
            satir.add_widget(yazi(ind, 15, SARI, hiza="right"))
            satir.add_widget(yazi(tl(s["toplam"]), 16, YESIL, kalin=True, hiza="right"))
            liste.add_widget(satir)
            genel += s["toplam"]
        kutu.add_widget(yazi(f"{len(satislar)} satış  -  Toplam ciro: {tl(genel)}", 18, YESIL, kalin=True,
                             hiza="center", size_hint_y=None, height=dp(36)))
        kutu.add_widget(buton("Kapat", p.dismiss, GRI, size_hint_y=None, height=dp(46)))
        p.open()


if __name__ == "__main__":
    KasaBarkodApp().run()
