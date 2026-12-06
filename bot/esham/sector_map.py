"""KAP resmî alt sektörü → esham sektör etiketi (+ ``financial`` bayrağı ve gerekçesi).

Anahtar KAP'ın ``sectorName`` dizgisidir (``bot/esham/data/bist_companies.json``); testler listedeki her
sektörün burada olduğunu ve her etiketin ≥3 şirkete sahip olduğunu (ya da ``Diğer ...`` adını taşıdığını) denetler.
KAP sektörleri kabadır; şirket bazında ince ayar YAPILMAZ — ince etiketler (ör. İçecek, Otomotiv, Çimento) yalnızca
``universe._RAW``'daki elle yazılmış 110 satırda kalır (açık geçersiz kılma).

``financial=True`` → FAVÖK/FD/stok oranları hesaplanmaz (bkz. ratios.FINANCIAL_RATIO_KEYS). Kararlar:
- Bankalar, sigorta, aracı kurum, finansal kiralama/faktoring, varlık yönetimi, finansman şirketleri: True (faiz/prim geliri,
  borç işletme kalemidir; FAVÖK/FD anlamsız).
- Yatırım ortaklıkları (menkul kıymet, girişim sermayesi): True (portföy getirisi; FAVÖK yok, defter değeri/NAV önemli).
- Holdingler: False (mevcut 110 satırdaki karar; konsolide operasyon gelirleri var).
- GYO: False (mevcut karar; kira/satış geliri ve FAVÖK anlamlı; defter değeri/NAV ayrıca okunmalı).
- İdari ve destek "Kiralama ve Leasing" (filo/araç kiralama, turizm): False — operasyonel kiralama, finansal kuruluş değil.
"""
from __future__ import annotations

# KAP alt sektörü → (etiket, financial)
SECTOR_MAP: dict[str, tuple[str, bool]] = {
    # Mali kuruluşlar
    "BANKALAR": ("Bankacılık", True),
    "SİGORTA ŞİRKETLERİ": ("Sigorta", True),
    "ARACI KURUMLAR": ("Aracı Kurum", True),
    "FİNANSAL KİRALAMA VE FAKTORİNG ŞİRKETLERİ": ("Finansal Kiralama ve Faktoring", True),
    "VARLIK YÖNETİM ŞİRKETLERİ": ("Varlık Yönetimi", True),
    "FİNANSMAN ŞİRKETLERİ": ("Diğer Mali Kuruluşlar", True),
    "MENKUL KIYMET YATIRIM ORTAKLIKLARI": ("Yatırım Ortaklıkları", True),
    "GİRİŞİM SERMAYESİ YATIRIM ORTAKLIKLARI": ("Yatırım Ortaklıkları", True),
    "HOLDİNGLER VE YATIRIM ŞİRKETLERİ": ("Holding", False),
    "GAYRİMENKUL YATIRIM ORTAKLIKLARI": ("GYO", False),
    # İmalat
    "KİMYA İLAÇ PETROL LASTİK VE PLASTİK ÜRÜNLER": ("Kimya", False),
    "GIDA, İÇECEK VE TÜTÜN": ("Gıda", False),
    "METAL EŞYA MAKİNE ELEKTRİKLİ CİHAZLAR VE ULAŞIM ARAÇLARI": ("Makine ve Metal Eşya", False),
    "ANA METAL SANAYİ": ("Metal", False),
    "TAŞ VE TOPRAĞA DAYALI": ("Taş ve Toprağa Dayalı", False),
    "TEKSTİL, GİYİM EŞYASI VE DERİ": ("Tekstil ve Deri", False),
    "KAĞIT VE KAĞIT ÜRÜNLERİ BASIM": ("Kağıt ve Basım", False),
    "ORMAN ÜRÜNLERİ VE MOBİLYA": ("Orman Ürünleri ve Mobilya", False),
    "DİĞER İMALAT SANAYİİ": ("Diğer İmalat", False),
    # Enerji, madencilik, tarım
    "ELEKTRİK GAZ VE BUHAR": ("Enerji", False),
    "METAL CEVHERİ MADENCİLİĞİ": ("Madencilik", False),
    "KÖMÜR VE LİNYİT MADENCİLİĞİ": ("Madencilik", False),
    "HAM PETROL VE DOĞAL GAZ ÇIKARTILMASI": ("Madencilik", False),
    "DİĞER MADENCİLİK VE TAŞ OCAKÇILIĞI": ("Madencilik", False),
    "TARIM VE HAYVANCILIK AVCILIK VE İLGİLİ HİZMET FAALİYETLERİ": ("Tarım ve Balıkçılık", False),
    "BALIKÇILIK VE SU ÜRÜNLERİ": ("Tarım ve Balıkçılık", False),
    # Hizmetler
    "PERAKENDE TİCARET": ("Perakende", False),
    "TOPTAN TİCARET": ("Toptan Ticaret", False),
    "ULAŞTIRMA VE DEPOLAMA": ("Ulaştırma", False),
    "İNŞAAT VE BAYINDIRLIK İŞLERİ": ("İnşaat", False),
    "GAYRİMENKUL FAALİYETLERİ": ("Gayrimenkul Faaliyetleri", False),
    "KONAKLAMA": ("Turizm", False),
    "YİYECEK VE İÇECEK HİZMETLERİ": ("Turizm", False),
    "BİLİŞİM": ("Teknoloji", False),
    "SAVUNMA": ("Savunma", False),
    "TELEKOMÜNİKASYON": ("Telekomünikasyon", False),
    "YAYIMCILIK": ("Medya ve Yayıncılık", False),
    "BİLGİ HİZMET FAALİYETLERİ": ("Diğer Bilgi ve İletişim", False),
    "İNSAN SAĞLIĞI VE SOSYAL HİZMETLER": ("Sağlık", False),
    "SPOR FAALİYETLERİ EĞLENCE VE OYUN FAALİYETLERİ": ("Spor ve Eğlence", False),
    "SPOR EĞLENCE BOŞ ZAMANLARI DEĞERLENDİRME HİZMETLERİ": ("Spor ve Eğlence", False),
    "YARATICI SANATLAR GÖSTERİ SANATLARI VE EĞLENCE FAALİYETLERİ": ("Spor ve Eğlence", False),
    "KİRALAMA VE LEASING FAALİYETLERİ": ("Kiralama ve Leasing", False),
    "BÜRO YÖNETİMİ, BÜRO DESTEĞİ VE DİĞER ŞİRKET DESTEK FAALİYETLERİ": ("Diğer İdari ve Destek Hizmetler", False),
    "SEYAHAT ACENTESİ, TUR OPERATÖRÜ VE DİĞER REZERVASYON HİZMETLERİ İLE İLGİLİ FAALİYETLER": ("Diğer İdari ve Destek Hizmetler", False),
    "MİMARLIK VE MÜHENDİSLİK FAALİYETLERİ; TEKNİK MUAYENE VE ANALİZ": ("Diğer Mesleki ve Teknik Hizmetler", False),
    "HUKUK VE MUHASEBE FAALİYETLERİ": ("Diğer Mesleki ve Teknik Hizmetler", False),
    "REKLAMCILIK VE PAZAR ARAŞTIRMASI": ("Diğer Mesleki ve Teknik Hizmetler", False),
}


def map_sector(kap_sector: str) -> tuple[str, bool] | None:
    """KAP alt sektörü → (etiket, financial); tanımsızsa None (çağıran şirketi listeye almaz, loglar)."""
    return SECTOR_MAP.get(kap_sector)
