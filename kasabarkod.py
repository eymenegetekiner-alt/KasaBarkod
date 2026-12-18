# -*- coding: utf-8 -*-
"""
KasaBarkod - Kamerayla barkod okuyan kasa uygulamasi (Windows / PC)
Gerekenler: pip install -r requirements.txt
Calistirma: python kasabarkod.py  (veya baslat.bat)
"""
import os
import sys
import json
import time
import queue
import threading
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox

try:
    import cv2
    import zxingcpp
    from PIL import Image, ImageTk
except ImportError as e:
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror(
        "Eksik kütüphane",
        f"Gerekli kütüphane bulunamadı: {e.name}\n\n"
        "baslat.bat dosyasını çalıştırın ya da şunu yazın:\n"
        "pip install -r requirements.txt")
    sys.exit(1)

import urun_bul as _ub
from urun_bul import urun_bul, ada_gore_bul

try:  # barkodun altindaki rakamlari okumak icin (Python 3.12 gerekir)
    from rapidocr_onnxruntime import RapidOCR
    OCR_VAR = True
except Exception:
    OCR_VAR = False

# ----------------------------------------------------------------- ayarlar
if getattr(sys, "frozen", False):
    KLASOR = os.path.dirname(sys.executable)
else:
    KLASOR = os.path.dirname(os.path.abspath(__file__))
URUN_DOSYA = os.path.join(KLASOR, "urunler.json")
INDIRIM_DOSYA = os.path.join(KLASOR, "indirimler.json")
SATIS_DOSYA = os.path.join(KLASOR, "satislar.json")

BEKLEME = 2.5          # ayni barkodu tekrar okumadan once beklenecek saniye
SIYAH = "#000000"
PANEL = "#111111"
KUTU = "#1c1c1c"
YAZI = "#f2f2f2"
SOLUK = "#9a9a9a"
YESIL = "#22c55e"
MAVI = "#3b82f6"
KIRMIZI = "#ef4444"
SARI = "#facc15"

_ub.KAYIT_DOSYASI = os.path.join(KLASOR, "internet_kayit.txt")
try:  # istege bagli konum: {"enlem": 39.92, "boylam": 32.85, "mesafe": 10}
    with open(os.path.join(KLASOR, "ayarlar.json"), encoding="utf-8") as _f:
        _ay = json.load(_f)
    _ub.konum_ayarla(_ay.get("enlem", 41.0082), _ay.get("boylam", 28.9784), _ay.get("mesafe", 10))
except Exception:
    pass

VARSAYILAN_INDIRIMLER = {
    "INDIRIM10": {"tur": "yuzde", "deger": 10},
    "INDIRIM20": {"tur": "yuzde", "deger": 20},
    "50TL": {"tur": "tl", "deger": 50},
}


# ----------------------------------------------------------------- yardimci
def oku_json(yol, varsayilan):
    try:
        with open(yol, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return varsayilan


def yaz_json(yol, veri):
    gecici = yol + ".tmp"
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False, indent=2)
    os.replace(gecici, yol)


def tl(sayi):
    """1234.5 -> '1.234,50 TL'"""
    s = f"{sayi:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return s + " TL"


def fiyat_coz(metin):
    metin = metin.strip().replace("TL", "").replace("tl", "").replace(" ", "")
    if "," in metin:
        metin = metin.replace(".", "").replace(",", ".")
    deger = float(metin)
    if deger < 0:
        raise ValueError
    return round(deger, 2)


def bip():
    if os.name == "nt":
        try:
            import winsound
            threading.Thread(target=winsound.Beep, args=(1500, 120), daemon=True).start()
            return
        except Exception:
            pass


def kameralari_bul():
    """[(index, ad), ...] dondurur."""
    # Windows'ta gercek kamera adlari icin pygrabber (varsa)
    if os.name == "nt":
        try:
            from pygrabber.dshow_graph import FilterGraph
            adlar = FilterGraph().get_input_devices()
            if adlar:
                return [(i, ad) for i, ad in enumerate(adlar)]
        except Exception:
            pass
    bulunan = []
    for i in range(5):
        cap = cv2.VideoCapture(i, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(i)
        if cap is not None and cap.isOpened():
            ok, _ = cap.read()
            if ok:
                bulunan.append((i, f"Kamera {i}"))
        if cap is not None:
            cap.release()
    return bulunan



# ----------------------------------------------------------------- barkod cozme
CLAHE = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))

def _noktalar(pos, olcek=1.0, dx=0, dy=0):
    return [(int(p.x / olcek + dx), int(p.y / olcek + dy))
            for p in (pos.top_left, pos.top_right, pos.bottom_right, pos.bottom_left)]


def barkod_coz(kare):
    """Kotu kameralar icin kademeli barkod okuma. [(kod, noktalar), ...] dondurur."""
    # 1) normal goruntu
    try:
        sonuc = zxingcpp.read_barcodes(kare)
    except Exception:
        sonuc = []
    if sonuc:
        return [(s.text, _noktalar(s.position)) for s in sonuc if s.text]

    gri = cv2.cvtColor(kare, cv2.COLOR_BGR2GRAY)
    # 2) kontrast artir + gurultu azaltma
    try:
        sonuc = zxingcpp.read_barcodes(CLAHE.apply(gri), try_denoise=True)
    except Exception:
        sonuc = []
    if sonuc:
        return [(s.text, _noktalar(s.position)) for s in sonuc if s.text]

    # 3) ortadaki bolgeyi kirp, buyut, keskinlestir
    h, w = gri.shape
    x0, y0, x1, y1 = int(w * 0.1), int(h * 0.2), int(w * 0.9), int(h * 0.8)
    parca = gri[y0:y1, x0:x1]
    olcek = 2.0 if parca.shape[1] < 1400 else 1.0
    if olcek != 1.0:
        parca = cv2.resize(parca, None, fx=olcek, fy=olcek, interpolation=cv2.INTER_CUBIC)
    bulanik = cv2.GaussianBlur(parca, (0, 0), 3)
    keskin = cv2.addWeighted(parca, 1.8, bulanik, -0.8, 0)
    keskin = CLAHE.apply(keskin)
    for binarizer in (zxingcpp.Binarizer.LocalAverage, zxingcpp.Binarizer.GlobalHistogram):
        try:
            sonuc = zxingcpp.read_barcodes(keskin, binarizer=binarizer, try_denoise=True)
        except Exception:
            sonuc = []
        if sonuc:
            return [(s.text, _noktalar(s.position, olcek, x0, y0)) for s in sonuc if s.text]
    return []



# ----------------------------------------------------------------- rakam okuma (OCR)
def ean_gecerli(kod):
    """EAN-13 / EAN-8 / UPC-A kontrol hanesi dogru mu?"""
    if not kod.isdigit():
        return False
    d = [int(c) for c in kod]
    if len(kod) == 13:
        t = sum(x * (3 if i % 2 else 1) for i, x in enumerate(d[:12]))
    elif len(kod) in (8, 12):
        t = sum(x * (1 if i % 2 else 3) for i, x in enumerate(d[:-1]))
    else:
        return False
    return (10 - t % 10) % 10 == d[-1]


def rakamlardan_barkod(sonuclar):
    """OCR sonuclarindan gecerli barkod numaralarini bul."""
    kutular = []
    for kutu, metin, guven in sonuclar or []:
        rakam = "".join(ch for ch in metin if ch.isdigit())
        if not rakam:
            continue
        ys = [p[1] for p in kutu]
        xs = [p[0] for p in kutu]
        kutular.append((sum(ys) / 4, max(ys) - min(ys), min(xs), rakam))
    adaylar = [k[3] for k in kutular]
    # ayni satirdaki parcalari birlestir (8 690123 792047 gibi)
    kutular.sort(key=lambda k: (round(k[0] / max(k[1], 1)), k[2]))
    for i, a in enumerate(kutular):
        satir = [b for b in kutular if abs(b[0] - a[0]) < max(a[1], 8) * 0.7]
        satir.sort(key=lambda k: k[2])
        adaylar.append("".join(b[3] for b in satir))
    bulunan = []
    for metin in adaylar:
        for uzunluk in (13, 8):
            for j in range(0, len(metin) - uzunluk + 1):
                parca = metin[j:j + uzunluk]
                if ean_gecerli(parca) and parca not in bulunan:
                    bulunan.append(parca)
            if any(len(b) == 13 for b in bulunan):
                break
    return [b for b in bulunan if len(b) == 13] or bulunan


class RakamOkuyucu(threading.Thread):
    """Kameradaki goruntuden barkodun altindaki rakamlari okur."""

    def __init__(self, kamera):
        super().__init__(daemon=True)
        self.kamera = kamera
        self.motor = None

    def run(self):
        try:
            self.motor = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1, use_cls=False)
        except Exception:
            self.kamera.ocr_durum = "kapalı"
            return
        self.kamera.ocr_durum = "açık"
        onceki = None
        while self.kamera.calisiyor:
            kare = self.kamera.ham_kare_al()
            if kare is None:
                time.sleep(0.2)
                continue
            h, w = kare.shape[:2]
            parca = kare[int(h * 0.15):int(h * 0.9), int(w * 0.05):int(w * 0.95)]
            if parca.shape[1] < 700:
                parca = cv2.resize(parca, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
            elif parca.shape[1] > 1100:
                parca = cv2.resize(parca, None, fx=0.75, fy=0.75, interpolation=cv2.INTER_AREA)
            try:
                sonuc, _ = self.motor(parca)
            except Exception:
                sonuc = None
            for kod in rakamlardan_barkod(sonuc):
                # 13 haneli kontrol hanesi tutuyorsa hemen, 8 haneliyi iki kez gorunce kabul et
                if len(kod) == 13 or kod == onceki:
                    self.kamera.kodlar.put(kod)
                onceki = kod
            time.sleep(0.8)   # islemciyi yormamak icin

# ----------------------------------------------------------------- kamera
class BarkodCozucu(threading.Thread):
    """Kamerayi bekletmeden arkada barkod cizgilerini okur."""

    def __init__(self, kamera):
        super().__init__(daemon=True)
        self.kamera = kamera

    def run(self):
        while self.kamera.calisiyor:
            kare = self.kamera.ham_kare_al()
            if kare is None:
                time.sleep(0.05)
                continue
            try:
                sonuclar = barkod_coz(kare)
            except Exception:
                sonuclar = []
            with self.kamera.kilit:
                self.kamera.kutular = (time.time(), sonuclar)
            for kod, _ in sonuclar:
                self.kamera.kodlar.put(kod)
            self.kamera.okuma_sayaci += 1
            time.sleep(0.02)


class KameraOkuyucu(threading.Thread):
    """Sadece goruntu alir ve gosterir; okuma ayri is parcaciklarinda yapilir."""

    def __init__(self, index):
        super().__init__(daemon=True)
        self.index = index
        self.calisiyor = True
        self.kilit = threading.Lock()
        self.son_kare = None
        self.ham_kare = None
        self.kutular = (0.0, [])
        self.okuma_sayaci = 0
        self.ocr_durum = "yükleniyor" if OCR_VAR else "kapalı"
        self.kodlar = queue.Queue()
        self.hata = None

    def run(self):
        if os.name == "nt":
            cap = cv2.VideoCapture(self.index, cv2.CAP_DSHOW)
        else:
            cap = cv2.VideoCapture(self.index)
        if not cap.isOpened():
            self.hata = "Kamera açılamadı."
            return
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cap.set(cv2.CAP_PROP_AUTOFOCUS, 1)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        BarkodCozucu(self).start()
        if OCR_VAR:
            RakamOkuyucu(self).start()
        hatali = 0
        son_kayit = 0.0
        sayac, sayac_t, fps, okuma_hizi, onceki_okuma = 0, time.time(), 0, 0, 0
        while self.calisiyor:
            ok, kare = cap.read()
            if not ok or kare is None:
                hatali += 1
                if hatali > 100:
                    self.hata = "Kameradan görüntü alınamıyor."
                    break
                time.sleep(0.03)
                continue
            hatali = 0
            with self.kilit:
                self.ham_kare = kare
                zaman, kutular = self.kutular
            goster = kare.copy()
            simdi = time.time()
            if simdi - son_kayit > 3:      # teshis icin son goruntuyu kaydet
                son_kayit = simdi
                try:
                    cv2.imwrite(os.path.join(KLASOR, "kamera_son.jpg"), kare)
                except Exception:
                    pass
            if simdi - zaman < 0.6:
                for kod, noktalar in kutular:
                    for a, b in zip(noktalar, noktalar[1:] + noktalar[:1]):
                        cv2.line(goster, a, b, (94, 197, 34), 4)
                    cv2.putText(goster, kod, (noktalar[0][0], max(30, noktalar[0][1] - 12)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.9, (94, 197, 34), 2)
            sayac += 1
            if simdi - sayac_t >= 1:
                okuma_hizi = self.okuma_sayaci - onceki_okuma
                onceki_okuma = self.okuma_sayaci
                fps, sayac, sayac_t = sayac, 0, simdi
            h, w = goster.shape[:2]
            cv2.putText(goster, f"Goruntu {fps} kare/sn - Okuma {okuma_hizi}/sn ({w}x{h}) - Rakam okuma: {self.ocr_durum}",
                        (10, 24), cv2.FONT_HERSHEY_SIMPLEX, max(0.4, w / 1800), (94, 197, 34), 2)
            cv2.rectangle(goster, (int(w * 0.1), int(h * 0.2)), (int(w * 0.9), int(h * 0.8)),
                          (255, 255, 255), 1)
            with self.kilit:
                self.son_kare = goster
        cap.release()

    def ham_kare_al(self):
        with self.kilit:
            return self.ham_kare

    def kare_al(self):
        with self.kilit:
            return self.son_kare

    def durdur(self):
        self.calisiyor = False


# ----------------------------------------------------------------- uygulama
class KasaUygulamasi:
    def __init__(self, root):
        self.root = root
        root.title("KasaBarkod")
        root.configure(bg=SIYAH)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(1280, sw - 40), min(760, sh - 120)
        root.geometry(f"{w}x{h}+{max(10, (sw - w) // 2)}+60")   # gorev cubugu ustteyse altinda kalsin
        root.minsize(900, 560)
        root.protocol("WM_DELETE_WINDOW", self.kapat)

        self.urunler = oku_json(URUN_DOSYA, {})
        self.indirimler = oku_json(INDIRIM_DOSYA, None)
        if self.indirimler is None:
            self.indirimler = dict(VARSAYILAN_INDIRIMLER)
            yaz_json(INDIRIM_DOSYA, self.indirimler)
        self.sepet = []            # [{"barkod","ad","fiyat","adet"}]
        self.aktif_indirim = None  # kod adi
        self.kamera = None
        self.son_okunan = {}       # barkod -> zaman
        self.pencere_acik = False
        self.foto = None
        self.araniyor = set()          # internette aranan barkodlar
        self.internet_sonuclari = {}   # barkod -> sonuc (ayni barkodu tekrar arama)
        self.sorma_bitis = {}          # barkod -> bu zamana kadar tekrar sorma
        self.bulunanlar = queue.Queue()  # (kod, sonuc)

        self.stil_ayarla()
        self.baslangic_ekrani()

    # ------------------------------------------------------------ stil
    def stil_ayarla(self):
        s = ttk.Style()
        s.theme_use("clam")
        s.configure("Treeview", background=KUTU, fieldbackground=KUTU, foreground=YAZI,
                    rowheight=30, borderwidth=0, font=("Segoe UI", 11))
        s.configure("Treeview.Heading", background="#262626", foreground=YAZI,
                    font=("Segoe UI", 10, "bold"), borderwidth=0)
        s.map("Treeview", background=[("selected", MAVI)])
        s.map("Treeview.Heading", background=[("active", "#333333")])
        s.configure("TCombobox", fieldbackground=KUTU, background=KUTU, foreground=YAZI,
                    arrowcolor=YAZI)
        s.map("TCombobox", fieldbackground=[("readonly", KUTU)], foreground=[("readonly", YAZI)])
        self.root.option_add("*TCombobox*Listbox.background", KUTU)
        self.root.option_add("*TCombobox*Listbox.foreground", YAZI)
        self.root.option_add("*TCombobox*Listbox.font", ("Segoe UI", 12))
        s.configure("Vertical.TScrollbar", background="#2a2a2a", troughcolor=PANEL,
                    arrowcolor=YAZI, borderwidth=0)

    def buton(self, ebeveyn, yazi, komut, renk="#2a2a2a", **kw):
        b = tk.Button(ebeveyn, text=yazi, command=komut, bg=renk, fg="white",
                      activebackground=renk, activeforeground="white", relief="flat",
                      font=kw.pop("font", ("Segoe UI", 11, "bold")), cursor="hand2",
                      padx=kw.pop("padx", 12), pady=kw.pop("pady", 6), bd=0,
                      highlightthickness=0, **kw)
        return b

    def giris(self, ebeveyn, **kw):
        return tk.Entry(ebeveyn, bg=KUTU, fg=YAZI, insertbackground=YAZI, relief="flat",
                        font=kw.pop("font", ("Segoe UI", 12)), highlightthickness=1,
                        highlightbackground="#333333", highlightcolor=MAVI, **kw)

    def temizle(self):
        for w in self.root.winfo_children():
            w.destroy()

    # ------------------------------------------------------------ baslangic
    def baslangic_ekrani(self):
        self.temizle()
        kutu = tk.Frame(self.root, bg=SIYAH)
        kutu.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(kutu, text="KasaBarkod", bg=SIYAH, fg=YAZI,
                 font=("Segoe UI", 34, "bold")).pack(pady=(0, 6))
        tk.Label(kutu, text="Hangi kamera kullanılsın?", bg=SIYAH, fg=SOLUK,
                 font=("Segoe UI", 14)).pack(pady=(0, 18))

        self.kamera_secim = ttk.Combobox(kutu, state="readonly", width=40,
                                         font=("Segoe UI", 13))
        self.kamera_secim.pack(pady=6, ipady=4)
        self.kamera_secim.set("Kameralar aranıyor...")

        satir = tk.Frame(kutu, bg=SIYAH)
        satir.pack(pady=18)
        self.baslat_btn = self.buton(satir, "BAŞLAT", self.baslat, YESIL,
                                     font=("Segoe UI", 14, "bold"), padx=30, pady=10)
        self.baslat_btn.pack(side="left", padx=6)
        self.buton(satir, "Yenile", self.kameralari_yukle, padx=16, pady=10).pack(side="left", padx=6)
        self.baslat_btn.config(state="disabled")
        self.buton(kutu, "Kamerasız devam et (elle barkod gir)", lambda: self.ana_ekran(None),
                   SIYAH, font=("Segoe UI", 10, "underline"), padx=4).pack()
        self.kameralar = []
        self.root.after(100, self.kameralari_yukle)

    def kameralari_yukle(self):
        self.kamera_secim.set("Kameralar aranıyor...")
        self.baslat_btn.config(state="disabled")

        def ara():
            bulunan = kameralari_bul()
            self.root.after(0, lambda: self.kameralar_geldi(bulunan))
        threading.Thread(target=ara, daemon=True).start()

    def kameralar_geldi(self, bulunan):
        if not self.kamera_secim.winfo_exists():
            return
        self.kameralar = bulunan
        if bulunan:
            self.kamera_secim["values"] = [ad for _, ad in bulunan]
            self.kamera_secim.current(0)
            self.baslat_btn.config(state="normal")
        else:
            self.kamera_secim["values"] = []
            self.kamera_secim.set("Kamera bulunamadı")

    def baslat(self):
        i = self.kamera_secim.current()
        if i < 0:
            return
        self.ana_ekran(self.kameralar[i][0])

    # ------------------------------------------------------------ ana ekran
    def ana_ekran(self, kamera_index):
        self.temizle()
        self.root.grid_columnconfigure(0, weight=1)
        self.root.grid_columnconfigure(1, weight=0)
        self.root.grid_rowconfigure(0, weight=1)

        # ---- sol: kamera ve kontroller
        sol = tk.Frame(self.root, bg=SIYAH)
        sol.grid(row=0, column=0, sticky="nsew", padx=(14, 7), pady=14)
        sol.grid_rowconfigure(0, weight=1)
        sol.grid_columnconfigure(0, weight=1)

        self.kamera_alani = tk.Label(sol, bg="#0a0a0a", fg=SOLUK, font=("Segoe UI", 14),
                                     text="Kamera kapalı" if kamera_index is None else "Kamera açılıyor...")
        self.kamera_alani.grid(row=0, column=0, sticky="nsew")

        self.durum = tk.Label(sol, text="Barkodu kameraya tutun (çerçevenin içine, 10-20 cm uzaktan)", bg=SIYAH, fg=SOLUK,
                              font=("Segoe UI", 13), anchor="w")
        self.durum.grid(row=1, column=0, sticky="ew", pady=(10, 6))

        elle = tk.Frame(sol, bg=SIYAH)
        elle.grid(row=2, column=0, sticky="ew")
        tk.Label(elle, text="Barkod:", bg=SIYAH, fg=YAZI, font=("Segoe UI", 12)).pack(side="left")
        self.elle_giris = self.giris(elle, width=24)
        self.elle_giris.pack(side="left", padx=8, ipady=4)
        self.elle_giris.bind("<Return>", lambda e: self.elle_ekle())
        self.buton(elle, "Ekle", self.elle_ekle, MAVI).pack(side="left")

        alt = tk.Frame(sol, bg=SIYAH)
        alt.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self.buton(alt, "Ürünler", self.urunler_penceresi).pack(side="left", padx=(0, 6))
        self.buton(alt, "İndirim Kodları", self.indirim_penceresi).pack(side="left", padx=6)
        self.buton(alt, "Satış Geçmişi", self.gecmis_penceresi).pack(side="left", padx=6)
        self.buton(alt, "Kamera Değiştir", self.kamera_degistir).pack(side="right")

        # ---- sag: sepet paneli
        sag = tk.Frame(self.root, bg=PANEL, width=440)
        sag.grid(row=0, column=1, sticky="ns", padx=(7, 14), pady=14)
        sag.grid_propagate(False)
        sag.grid_columnconfigure(0, weight=1)
        sag.grid_rowconfigure(1, weight=1)

        tk.Label(sag, text="SEPET", bg=PANEL, fg=YAZI, font=("Segoe UI", 16, "bold"),
                 anchor="w").grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 6))

        liste = tk.Frame(sag, bg=PANEL)
        liste.grid(row=1, column=0, sticky="nsew", padx=14)
        liste.grid_rowconfigure(0, weight=1)
        liste.grid_columnconfigure(0, weight=1)
        self.tablo = ttk.Treeview(liste, columns=("ad", "adet", "tutar"), show="headings",
                                  selectmode="browse")
        self.tablo.heading("ad", text="Ürün")
        self.tablo.heading("adet", text="Adet")
        self.tablo.heading("tutar", text="Tutar")
        self.tablo.column("ad", width=200, anchor="w")
        self.tablo.column("adet", width=55, anchor="center")
        self.tablo.column("tutar", width=110, anchor="e")
        self.tablo.grid(row=0, column=0, sticky="nsew")
        kay = ttk.Scrollbar(liste, orient="vertical", command=self.tablo.yview)
        kay.grid(row=0, column=1, sticky="ns")
        self.tablo.configure(yscrollcommand=kay.set)

        islem = tk.Frame(sag, bg=PANEL)
        islem.grid(row=2, column=0, sticky="ew", padx=14, pady=8)
        self.buton(islem, "+1", lambda: self.adet_degistir(1), padx=14).pack(side="left")
        self.buton(islem, "−1", lambda: self.adet_degistir(-1), padx=14).pack(side="left", padx=6)
        self.buton(islem, "Sil", self.secileni_sil, KIRMIZI).pack(side="left")
        self.buton(islem, "Sepeti Boşalt", self.sepeti_bosalt).pack(side="right")

        # indirim
        ind = tk.Frame(sag, bg=PANEL)
        ind.grid(row=3, column=0, sticky="ew", padx=14, pady=(6, 4))
        tk.Label(ind, text="İndirim kodu", bg=PANEL, fg=SOLUK, font=("Segoe UI", 10)).pack(anchor="w")
        ind_satir = tk.Frame(ind, bg=PANEL)
        ind_satir.pack(fill="x", pady=4)
        self.indirim_giris = self.giris(ind_satir)
        self.indirim_giris.pack(side="left", fill="x", expand=True, ipady=4)
        self.indirim_giris.bind("<Return>", lambda e: self.indirim_uygula())
        self.buton(ind_satir, "Uygula", self.indirim_uygula, MAVI).pack(side="left", padx=(6, 0))
        self.indirim_bilgi = tk.Label(ind, text="", bg=PANEL, fg=SOLUK, font=("Segoe UI", 10),
                                      anchor="w")
        self.indirim_bilgi.pack(fill="x")

        # toplamlar
        top = tk.Frame(sag, bg=PANEL)
        top.grid(row=4, column=0, sticky="ew", padx=14, pady=(6, 4))
        top.grid_columnconfigure(1, weight=1)
        tk.Label(top, text="Ara toplam", bg=PANEL, fg=SOLUK, font=("Segoe UI", 12)).grid(row=0, column=0, sticky="w")
        self.ara_lbl = tk.Label(top, text=tl(0), bg=PANEL, fg=YAZI, font=("Segoe UI", 12))
        self.ara_lbl.grid(row=0, column=1, sticky="e")
        tk.Label(top, text="İndirim", bg=PANEL, fg=SOLUK, font=("Segoe UI", 12)).grid(row=1, column=0, sticky="w")
        self.ind_lbl = tk.Label(top, text="- " + tl(0), bg=PANEL, fg=SARI, font=("Segoe UI", 12))
        self.ind_lbl.grid(row=1, column=1, sticky="e")
        tk.Label(top, text="TOPLAM", bg=PANEL, fg=YAZI, font=("Segoe UI", 18, "bold")).grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.top_lbl = tk.Label(top, text=tl(0), bg=PANEL, fg=YESIL, font=("Segoe UI", 26, "bold"))
        self.top_lbl.grid(row=2, column=1, sticky="e", pady=(8, 0))

        self.buton(sag, "SATIŞI TAMAMLA", self.satisi_tamamla, YESIL,
                   font=("Segoe UI", 16, "bold"), pady=12).grid(row=5, column=0, sticky="ew",
                                                                 padx=14, pady=(10, 14))

        self.sepeti_ciz()

        if kamera_index is not None:
            self.kamera = KameraOkuyucu(kamera_index)
            self.kamera.start()
        self.dongu()

    def kamera_degistir(self):
        self.kamerayi_kapat()
        self.root.grid_columnconfigure(1, weight=0)
        self.baslangic_ekrani()

    def kamerayi_kapat(self):
        if self.kamera:
            self.kamera.durdur()
            self.kamera = None

    # ------------------------------------------------------------ dongu
    def dongu(self):
        if not hasattr(self, "kamera_alani") or not self.kamera_alani.winfo_exists():
            return
        if self.kamera:
            if self.kamera.hata:
                self.kamera_alani.config(image="", text=self.kamera.hata + "\n'Kamera Değiştir' ile başka kamera seçin.")
                self.foto = None
                self.kamera = None
            else:
                kare = self.kamera.kare_al()
                if kare is not None:
                    self.kareyi_goster(kare)
                while True:
                    try:
                        kod = self.kamera.kodlar.get_nowait()
                    except queue.Empty:
                        break
                    self.barkod_okundu(kod)
        while True:
            try:
                kod, sonuc = self.bulunanlar.get_nowait()
            except queue.Empty:
                break
            self.internet_sonucu(kod, sonuc)
        self.root.after(33, self.dongu)

    def kareyi_goster(self, kare):
        gw = max(self.kamera_alani.winfo_width(), 100)
        gh = max(self.kamera_alani.winfo_height(), 100)
        h, w = kare.shape[:2]
        oran = min(gw / w, gh / h)
        yeni = (max(1, int(w * oran)), max(1, int(h * oran)))
        rgb = cv2.cvtColor(cv2.resize(kare, yeni), cv2.COLOR_BGR2RGB)
        self.foto = ImageTk.PhotoImage(Image.fromarray(rgb))
        self.kamera_alani.config(image=self.foto, text="")

    # ------------------------------------------------------------ sepet
    def barkod_okundu(self, kod):
        if self.pencere_acik:
            return
        simdi = time.time()
        # yanlis okumalari ele: ayni numara 2 sn icinde en az 2 kez okunmali
        if not hasattr(self, "adaylar"):
            self.adaylar = {}
        self.adaylar = {k: v for k, v in self.adaylar.items() if simdi - v[1] < 2.0}
        sayi = self.adaylar.get(kod, (0, 0))[0] + 1
        self.adaylar[kod] = (sayi, simdi)
        if sayi < 2:
            return
        onceki = self.son_okunan.get(kod, 0)
        self.son_okunan[kod] = simdi
        if simdi - onceki < BEKLEME:   # barkod hala kamerada, tekrar ekleme
            return
        bip()
        self.barkod_ekle(kod)

    def elle_ekle(self):
        kod = self.elle_giris.get().strip()
        if not kod:
            return
        self.elle_giris.delete(0, "end")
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
        self.durum.config(text=f"✔ {urun['ad']}  —  {tl(urun['fiyat'])}", fg=YESIL)
        self.sepeti_ciz(secili=kod)

    def internette_ara(self, kod):
        if kod in self.araniyor:
            return
        if time.time() < self.sorma_bitis.get(kod, 0):   # yakin zamanda iptal edildi
            return
        if kod in self.internet_sonuclari:
            self.internet_sonucu(kod, self.internet_sonuclari[kod])
            return
        self.araniyor.add(kod)
        self.durum.config(text=f"🔎 {kod} internette aranıyor...", fg=SARI)

        def ara():
            try:
                sonuc = urun_bul(kod)
            except Exception:
                sonuc = None
            self.bulunanlar.put((kod, sonuc))
        threading.Thread(target=ara, daemon=True).start()

    def internet_sonucu(self, kod, sonuc):
        self.araniyor.discard(kod)
        self.internet_sonuclari[kod] = sonuc
        if kod in self.urunler:          # bu arada elle kaydedildiyse
            self.barkod_ekle(kod)
            return
        if sonuc and sonuc["fiyat"]:
            self.urunler[kod] = {"ad": sonuc["ad"], "fiyat": sonuc["fiyat"]}
            yaz_json(URUN_DOSYA, self.urunler)
            self.barkod_ekle(kod)
            aralik = ""
            if sonuc["en_az"] != sonuc["en_cok"]:
                aralik = f" (marketlerde {tl(sonuc['en_az'])} - {tl(sonuc['en_cok'])})"
            self.durum.config(text=f"✔ İnternetten bulundu: {sonuc['ad']} — {tl(sonuc['fiyat'])}{aralik}",
                              fg=YESIL)
            return
        if sonuc:
            self.durum.config(text=f"Adı bulundu, fiyatını yazın: {sonuc['ad']}", fg=SARI)
        else:
            self.durum.config(text=f"{kod} internette bulunamadı, adını ve fiyatını yazın", fg=SARI)
        if self.pencere_acik:
            return
        self.yeni_urun_sor(kod, sonuc["ad"] if sonuc else "")

    def sepeti_ciz(self, secili=None):
        self.tablo.delete(*self.tablo.get_children())
        for k in self.sepet:
            self.tablo.insert("", "end", iid=k["barkod"],
                              values=(k["ad"], k["adet"], tl(k["fiyat"] * k["adet"])))
        if secili and self.tablo.exists(secili):
            self.tablo.selection_set(secili)
            self.tablo.see(secili)
        self.toplamlari_guncelle()

    def hesapla(self):
        ara = round(sum(k["fiyat"] * k["adet"] for k in self.sepet), 2)
        indirim = 0.0
        if self.aktif_indirim and self.aktif_indirim in self.indirimler:
            d = self.indirimler[self.aktif_indirim]
            if d["tur"] == "yuzde":
                indirim = ara * d["deger"] / 100
            else:
                indirim = d["deger"]
        indirim = round(min(indirim, ara), 2)
        return ara, indirim, round(ara - indirim, 2)

    def toplamlari_guncelle(self):
        ara, indirim, toplam = self.hesapla()
        self.ara_lbl.config(text=tl(ara))
        self.ind_lbl.config(text="- " + tl(indirim))
        self.top_lbl.config(text=tl(toplam))

    def secili_kalem(self):
        sec = self.tablo.selection()
        if not sec:
            return None
        for k in self.sepet:
            if k["barkod"] == sec[0]:
                return k
        return None

    def adet_degistir(self, fark):
        k = self.secili_kalem()
        if not k:
            return
        k["adet"] += fark
        if k["adet"] <= 0:
            self.sepet.remove(k)
            self.sepeti_ciz()
        else:
            self.sepeti_ciz(secili=k["barkod"])

    def secileni_sil(self):
        k = self.secili_kalem()
        if k:
            self.sepet.remove(k)
            self.sepeti_ciz()

    def sepeti_bosalt(self):
        if self.sepet and messagebox.askyesno("Sepeti boşalt", "Sepetteki tüm ürünler silinsin mi?"):
            self.sepet.clear()
            self.indirimi_kaldir()
            self.sepeti_ciz()

    # ------------------------------------------------------------ indirim
    def indirim_uygula(self):
        kod = self.indirim_giris.get().strip().upper()
        if not kod:
            self.indirimi_kaldir()
            return
        if kod not in self.indirimler:
            self.indirim_bilgi.config(text="✖ Geçersiz indirim kodu", fg=KIRMIZI)
            return
        self.aktif_indirim = kod
        d = self.indirimler[kod]
        aciklama = f"%{d['deger']:g}" if d["tur"] == "yuzde" else tl(d["deger"])
        self.indirim_bilgi.config(text=f"✔ {kod} uygulandı ({aciklama} indirim)", fg=YESIL)
        self.toplamlari_guncelle()

    def indirimi_kaldir(self):
        self.aktif_indirim = None
        if hasattr(self, "indirim_giris") and self.indirim_giris.winfo_exists():
            self.indirim_giris.delete(0, "end")
            self.indirim_bilgi.config(text="")
            self.toplamlari_guncelle()

    # ------------------------------------------------------------ satis
    def satisi_tamamla(self):
        if not self.sepet:
            messagebox.showinfo("Sepet boş", "Önce ürün okutun.")
            return
        ara, indirim, toplam = self.hesapla()
        if not messagebox.askyesno("Satışı tamamla", f"Toplam: {tl(toplam)}\n\nSatış tamamlansın mı?"):
            return
        satislar = oku_json(SATIS_DOSYA, [])
        satislar.append({
            "tarih": datetime.now().strftime("%d.%m.%Y %H:%M:%S"),
            "urunler": [dict(k) for k in self.sepet],
            "ara_toplam": ara,
            "indirim_kodu": self.aktif_indirim,
            "indirim": indirim,
            "toplam": toplam,
        })
        yaz_json(SATIS_DOSYA, satislar)
        self.sepet.clear()
        self.indirimi_kaldir()
        self.sepeti_ciz()
        self.durum.config(text=f"✔ Satış kaydedildi: {tl(toplam)}", fg=YESIL)

    # ------------------------------------------------------------ pencereler
    def alt_pencere(self, baslik, boyut="600x480"):
        p = tk.Toplevel(self.root)
        p.title(baslik)
        p.configure(bg=SIYAH)
        # ana pencerenin ortasinda ac, baslik cubugu ekranda kalsin
        self.root.update_idletasks()
        gw, gy = (int(x) for x in boyut.split("x"))
        ekran_w, ekran_h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        gw, gy = min(gw, ekran_w - 40), min(gy, ekran_h - 100)
        x = self.root.winfo_rootx() + (self.root.winfo_width() - gw) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - gy) // 2
        x = max(10, min(x, ekran_w - gw - 10))
        y = max(60, min(y, ekran_h - gy - 50))   # ustteki gorev cubugunun altinda kalmasin
        p.geometry(f"{gw}x{gy}+{x}+{y}")
        p.transient(self.root)
        cubuk = tk.Frame(p, bg=SIYAH)
        cubuk.pack(side="bottom", fill="x", padx=12, pady=(0, 12))
        self.buton(cubuk, "✖  Kapat", p.destroy, "#444444").pack(side="right")
        p.bind("<Escape>", lambda e: p.destroy())
        p.lift()
        p.focus_force()
        return p

    def yeni_urun_sor(self, kod, onerilen_ad=""):
        self.pencere_acik = True
        p = self.alt_pencere("Yeni ürün", "460x440")
        p.attributes("-topmost", True)
        tk.Label(p, text="Bu barkod kayıtlı değil", bg=SIYAH, fg=SARI,
                 font=("Segoe UI", 14, "bold")).pack(pady=(16, 2))
        tk.Label(p, text=kod, bg=SIYAH, fg=SOLUK, font=("Consolas", 12)).pack()
        tk.Label(p, text="Eşya adı", bg=SIYAH, fg=YAZI, font=("Segoe UI", 11)).pack(anchor="w", padx=30, pady=(12, 0))
        ad = self.giris(p)
        ad.pack(fill="x", padx=30, ipady=4)
        tk.Label(p, text="Fiyat (TL)", bg=SIYAH, fg=YAZI, font=("Segoe UI", 11)).pack(anchor="w", padx=30, pady=(8, 0))
        fiyat = self.giris(p)
        fiyat.pack(fill="x", padx=30, ipady=4)
        if onerilen_ad:
            ad.insert(0, onerilen_ad)
            fiyat.focus_set()
        else:
            ad.focus_set()

        def kapat(iptal=True):
            self.pencere_acik = False
            self.son_okunan[kod] = time.time()
            if iptal:
                self.sorma_bitis[kod] = time.time() + 60   # 1 dakika tekrar sorma
            p.destroy()

        def kaydet():
            a = ad.get().strip()
            try:
                f = fiyat_coz(fiyat.get())
            except ValueError:
                messagebox.showerror("Hata", "Fiyatı sayı olarak yazın (örn. 12,50)", parent=p)
                return
            if not a:
                messagebox.showerror("Hata", "Eşya adını yazın.", parent=p)
                return
            self.urunler[kod] = {"ad": a, "fiyat": f}
            yaz_json(URUN_DOSYA, self.urunler)
            kapat(iptal=False)
            self.barkod_ekle(kod)

        ad.bind("<Return>", lambda e: fiyat.focus_set())
        fiyat.bind("<Return>", lambda e: kaydet())

        bilgi = tk.Label(p, text="", bg=SIYAH, fg=SOLUK, font=("Segoe UI", 10), wraplength=380)

        def internette_bul():
            yazilan = ad.get().strip()
            if not yazilan:
                bilgi.config(text="Önce eşya adını yazın (paketteki marka ve ürün adı)", fg=SARI)
                return
            bilgi.config(text="Aranıyor...", fg=SARI)
            sonuc_kutusu = []

            def ara():
                try:
                    sonuc_kutusu.append(ada_gore_bul(yazilan))
                except Exception:
                    sonuc_kutusu.append(None)
            threading.Thread(target=ara, daemon=True).start()

            def bekle():
                if not p.winfo_exists():
                    return
                if not sonuc_kutusu:
                    p.after(150, bekle)
                    return
                sonuc = sonuc_kutusu[0]
                if sonuc and sonuc["fiyat"]:
                    fiyat.delete(0, "end")
                    fiyat.insert(0, f"{sonuc['fiyat']:.2f}".replace(".", ","))
                    aralik = ""
                    if sonuc["en_az"] != sonuc["en_cok"]:
                        aralik = f" (marketlerde {tl(sonuc['en_az'])} - {tl(sonuc['en_cok'])})"
                    bilgi.config(text=f"Bulundu: {sonuc['ad']}{aralik}", fg=YESIL)
                    fiyat.focus_set()
                else:
                    bilgi.config(text="Bulunamadı. Adı farklı yazmayı deneyin ya da fiyatı kendiniz girin.", fg=KIRMIZI)
            bekle()

        def akakcede_bak():
            import webbrowser
            import urllib.parse
            yazilan = ad.get().strip() or kod
            webbrowser.open("https://www.akakce.com/arama/?q=" + urllib.parse.quote_plus(yazilan))
            bilgi.config(text="Tarayıcıda Akakçe açıldı; fiyatı görünce buraya yazın.", fg=SOLUK)

        arama_satiri = tk.Frame(p, bg=SIYAH)
        arama_satiri.pack(pady=(10, 0))
        self.buton(arama_satiri, "🔎 Fiyatı internette bul", internette_bul, MAVI,
                   font=("Segoe UI", 10, "bold")).pack(side="left", padx=4)
        self.buton(arama_satiri, "🌐 Akakçe'de bak", akakcede_bak, "#444444",
                   font=("Segoe UI", 10, "bold")).pack(side="left", padx=4)
        bilgi.pack(pady=(4, 0))
        satir = tk.Frame(p, bg=SIYAH)
        satir.pack(pady=12)
        self.buton(satir, "Kaydet ve Sepete Ekle", kaydet, YESIL).pack(side="left", padx=4)
        self.buton(satir, "İptal", kapat).pack(side="left", padx=4)
        p.protocol("WM_DELETE_WINDOW", kapat)
        p.bind("<Escape>", lambda e: kapat())
        for w in p.winfo_children():
            if isinstance(w, tk.Frame):
                for b in w.winfo_children():
                    if isinstance(b, tk.Button) and "Kapat" in b.cget("text"):
                        b.config(command=kapat)

    def urunler_penceresi(self):
        p = self.alt_pencere("Ürünler", "760x620")
        tablo = ttk.Treeview(p, columns=("barkod", "ad", "fiyat"), show="headings", height=8)
        for c, t, w in (("barkod", "Barkod", 170), ("ad", "Eşya adı", 300), ("fiyat", "Fiyat", 120)):
            tablo.heading(c, text=t)
            tablo.column(c, width=w, anchor="e" if c == "fiyat" else "w")
        tablo.pack(fill="both", expand=True, padx=12, pady=12)

        def doldur():
            tablo.delete(*tablo.get_children())
            for b, u in sorted(self.urunler.items(), key=lambda x: x[1]["ad"].lower()):
                tablo.insert("", "end", iid=b, values=(b, u["ad"], tl(u["fiyat"])))

        form = tk.Frame(p, bg=SIYAH)
        form.pack(fill="x", padx=12)
        girisler = {}
        for etiket in ("Barkod", "Eşya adı", "Fiyat"):
            tk.Label(form, text=etiket, bg=SIYAH, fg=SOLUK, font=("Segoe UI", 10)).pack(side="left")
            g = self.giris(form, width=14 if etiket != "Eşya adı" else 20)
            g.pack(side="left", padx=(4, 10), ipady=3)
            girisler[etiket] = g

        def secildi(_=None):
            sec = tablo.selection()
            if not sec:
                return
            u = self.urunler[sec[0]]
            for k, v in (("Barkod", sec[0]), ("Eşya adı", u["ad"]), ("Fiyat", f"{u['fiyat']:g}".replace(".", ","))):
                girisler[k].delete(0, "end")
                girisler[k].insert(0, v)
        tablo.bind("<<TreeviewSelect>>", secildi)

        def kaydet():
            b = girisler["Barkod"].get().strip()
            a = girisler["Eşya adı"].get().strip()
            try:
                f = fiyat_coz(girisler["Fiyat"].get())
            except ValueError:
                messagebox.showerror("Hata", "Fiyat geçersiz.", parent=p)
                return
            if not b or not a:
                messagebox.showerror("Hata", "Barkod ve eşya adı gerekli.", parent=p)
                return
            self.urunler[b] = {"ad": a, "fiyat": f}
            yaz_json(URUN_DOSYA, self.urunler)
            for k in self.sepet:
                if k["barkod"] == b:
                    k["ad"], k["fiyat"] = a, f
            self.sepeti_ciz()
            doldur()

        def sil():
            sec = tablo.selection()
            if sec and messagebox.askyesno("Sil", "Seçili ürün silinsin mi?", parent=p):
                self.urunler.pop(sec[0], None)
                yaz_json(URUN_DOSYA, self.urunler)
                doldur()

        alt = tk.Frame(p, bg=SIYAH)
        alt.pack(fill="x", padx=12, pady=12)
        self.buton(alt, "Kaydet / Güncelle", kaydet, YESIL).pack(side="left")
        self.buton(alt, "Seçileni Sil", sil, KIRMIZI).pack(side="left", padx=8)
        doldur()

    def indirim_penceresi(self):
        p = self.alt_pencere("İndirim Kodları", "600x560")
        tablo = ttk.Treeview(p, columns=("kod", "deger"), show="headings", height=6)
        tablo.heading("kod", text="Kod")
        tablo.heading("deger", text="İndirim")
        tablo.column("kod", width=250)
        tablo.column("deger", width=200, anchor="e")
        tablo.pack(fill="both", expand=True, padx=12, pady=12)

        def doldur():
            tablo.delete(*tablo.get_children())
            for k, d in self.indirimler.items():
                tablo.insert("", "end", iid=k, values=(k, f"%{d['deger']:g}" if d["tur"] == "yuzde" else tl(d["deger"])))

        form = tk.Frame(p, bg=SIYAH)
        form.pack(fill="x", padx=12)
        tk.Label(form, text="Kod", bg=SIYAH, fg=SOLUK).pack(side="left")
        kod_g = self.giris(form, width=14)
        kod_g.pack(side="left", padx=(4, 10), ipady=3)
        tur = ttk.Combobox(form, state="readonly", values=["% Yüzde", "TL Tutar"], width=9)
        tur.current(0)
        tur.pack(side="left", padx=(0, 10))
        tk.Label(form, text="Değer", bg=SIYAH, fg=SOLUK).pack(side="left")
        deger_g = self.giris(form, width=8)
        deger_g.pack(side="left", padx=4, ipady=3)

        def ekle():
            k = kod_g.get().strip().upper()
            try:
                v = fiyat_coz(deger_g.get())
            except ValueError:
                messagebox.showerror("Hata", "Değer geçersiz.", parent=p)
                return
            if not k:
                return
            if tur.current() == 0 and v > 100:
                messagebox.showerror("Hata", "Yüzde 100'den büyük olamaz.", parent=p)
                return
            self.indirimler[k] = {"tur": "yuzde" if tur.current() == 0 else "tl", "deger": v}
            yaz_json(INDIRIM_DOSYA, self.indirimler)
            kod_g.delete(0, "end")
            deger_g.delete(0, "end")
            doldur()
            self.toplamlari_guncelle()

        def sil():
            sec = tablo.selection()
            if sec:
                self.indirimler.pop(sec[0], None)
                yaz_json(INDIRIM_DOSYA, self.indirimler)
                if self.aktif_indirim == sec[0]:
                    self.indirimi_kaldir()
                doldur()

        alt = tk.Frame(p, bg=SIYAH)
        alt.pack(fill="x", padx=12, pady=12)
        self.buton(alt, "Ekle", ekle, YESIL).pack(side="left")
        self.buton(alt, "Seçileni Sil", sil, KIRMIZI).pack(side="left", padx=8)
        doldur()

    def gecmis_penceresi(self):
        p = self.alt_pencere("Satış Geçmişi", "760x580")
        satislar = oku_json(SATIS_DOSYA, [])
        tablo = ttk.Treeview(p, columns=("tarih", "adet", "indirim", "toplam"), show="headings", height=8)
        for c, t, w in (("tarih", "Tarih", 200), ("adet", "Ürün sayısı", 110),
                        ("indirim", "İndirim", 150), ("toplam", "Toplam", 150)):
            tablo.heading(c, text=t)
            tablo.column(c, width=w, anchor="w" if c == "tarih" else "e")
        tablo.pack(fill="both", expand=True, padx=12, pady=12)
        genel = 0.0
        for i, s in enumerate(reversed(satislar)):
            adet = sum(k["adet"] for k in s["urunler"])
            ind = tl(s["indirim"]) + (f" ({s['indirim_kodu']})" if s.get("indirim_kodu") else "")
            tablo.insert("", "end", iid=str(i), values=(s["tarih"], adet, ind, tl(s["toplam"])))
            genel += s["toplam"]
        tk.Label(p, text=f"{len(satislar)} satış  •  Toplam ciro: {tl(genel)}", bg=SIYAH, fg=YESIL,
                 font=("Segoe UI", 13, "bold")).pack(pady=(0, 12))

    # ------------------------------------------------------------ kapat
    def kapat(self):
        self.kamerayi_kapat()
        self.root.after(150, self.root.destroy)


def _312_ile_yeniden_ac():
    """Rakam okuma (OCR) bu Python'da yoksa, Python 3.12 ile kendini yeniden baslat."""
    if OCR_VAR or os.name != "nt" or os.environ.get("KASABARKOD_YENIDEN"):
        return False
    if sys.version_info[:2] == (3, 12):
        return False
    import subprocess
    gizli = 0x08000000  # CREATE_NO_WINDOW
    try:
        kontrol = subprocess.run(["py", "-3.12", "-c", "import rapidocr_onnxruntime, cv2, zxingcpp, PIL"],
                                 capture_output=True, timeout=60, creationflags=gizli)
        if kontrol.returncode != 0:
            subprocess.run(["py", "-3.12", "-m", "pip", "install", "-q", "-r",
                            os.path.join(KLASOR, "requirements.txt")],
                           capture_output=True, timeout=900, creationflags=gizli)
        ortam = dict(os.environ, KASABARKOD_YENIDEN="1")
        subprocess.Popen(["pyw", "-3.12", os.path.abspath(__file__)], cwd=KLASOR, env=ortam,
                         creationflags=gizli)
        return True
    except Exception:
        return False


def main():
    if _312_ile_yeniden_ac():
        return
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    KasaUygulamasi(root)
    root.mainloop()


if __name__ == "__main__":
    main()
