#!/usr/bin/env python3
"""BT Kumanda — Linux bilgisayarı, kumandası olmayan bir Mi TV Stick / Mi Box'a Bluetooth kumanda yapar.

Tek dosya, kurulum yok:  python3 bt-kumanda.py
Gerekenler (masaüstü dağıtımlarında genelde hazır): Python 3, python-gobject + GTK 3, python-dbus, BlueZ, pkexec.
Eksik varsa program kurulum komutunu yazar.

Kolay kurulum (indirir, eksik paketleri kurar, menüye ekler, açar):
  wget -qO- https://raw.githubusercontent.com/serif453/mi-box-mi-tv-stick-linux-remote/main/kur.sh | bash

Modlar (pencere kendisi çağırır; denetle ve menu kur.sh içindir):
  bt-kumanda.py                       pencere (GTK 3)
  bt-kumanda.py sunucu [--hedef ADRES] [--profil JSON | --xiaomi-kimlik] [--tablo]
                                      kendi GATT (ATT) sunucumuz; root gerekmez
  bt-kumanda.py hazirla baglan <hazır-dosyası> [eslesme] | geri | bilgi
                                      Bluetooth ayarı ve eşleşme yayını; pkexec ile root (bilgi root istemez)
  bt-kumanda.py denetle | menu        eksik paketler ve kurulum komutu | uygulama menüsüne ekle

Nasıl çalışıyor ve neden: README.md ve https://github.com/serif453/TvKumanda/blob/main/docs/notlar/bluetooth-kumanda.md Kısaca: Stick tuş raporuna yalnızca
ilk eşleşmede abone olur, sonra her bağlantıda abonelik kutusunu (CCCD) okuyup "açık" bekler; BlueZ'in kendi GATT
sunucusu bunu yeniden başlayınca unutur. Bu yüzden ATT kanalını bluetoothd'den sonra dinleyip tabloyu kendimiz
sunuyoruz; eşleşme, şifreleme ve anahtarlar bluetoothd'de kalır.

GPL-3.0. https://github.com/serif453/mi-box-mi-tv-stick-linux-remote (TV Kumanda projesinden ayrıldı).
"""
import argparse
import json
import os
import re
import socket
import struct
import subprocess
import sys
import time
import uuid as uuidlib
from pathlib import Path

BU_DOSYA = os.path.abspath(__file__)


def _dil_bul():
    """Arayüz dili: BTK_LANG (tr/en) ya da sistem dili; Türkçe değilse İngilizce."""
    for ad in ('BTK_LANG', 'LC_ALL', 'LC_MESSAGES', 'LANG', 'LANGUAGE'):
        deger = os.environ.get(ad, '')
        if deger:
            return 'tr' if deger.lower().startswith('tr') else 'en'
    return 'en'


DIL = _dil_bul()


def t(tr, en):
    """Türkçe / İngilizce metin (DIL'e göre)."""
    return tr if DIL == 'tr' else en

# Eksik paket olsa da dosya açılabilsin (pencere kurulum komutunu yazar): bu modüller isteğe bağlı yüklenir.
try:
    import gi
    from gi.repository import GLib
except ImportError:
    gi = GLib = None
try:
    import dbus
    import dbus.mainloop.glib
    import dbus.service
    _DBusNesne, _metot = dbus.service.Object, dbus.service.method
except ImportError:
    dbus = None

    class _DBusNesne:
        pass

    def _metot(*_a, **_k):
        return lambda f: f


# =====================================================================================================================
# SUNUCU (kendi GATT/ATT sunucumuz)
# =====================================================================================================================
ATT_CID, LE_PUBLIC = 4, 1
SOL_BLUETOOTH, BT_SECURITY, BT_SECURITY_MEDIUM = 274, 4, 2
SUNUCU_MTU = 247
TABAN = '-0000-1000-8000-00805f9b34fb'

# Kendi yazdığımız HID rapor tanımı (USB HID Usage Tables, Consumer Page 0x0C): Report ID 1, 3 × 16 bit tüketici
# kullanım dizisi. Mi kumandasının tuş raporuyla aynı biçim; Stick tuşları bu raporla tanıyor.
RAPOR_TANIMI = bytes([
    0x05, 0x0C,              # Usage Page (Consumer)
    0x09, 0x01,              # Usage (Consumer Control)
    0xA1, 0x01,              # Collection (Application)
    0x85, 0x01,              #   Report ID (1)
    0x15, 0x00,              #   Logical Minimum (0)
    0x26, 0xFF, 0x03,        #   Logical Maximum (0x3FF)
    0x19, 0x00,              #   Usage Minimum (0)
    0x2A, 0xFF, 0x03,        #   Usage Maximum (0x3FF)
    0x75, 0x10,              #   Report Size (16)
    0x95, 0x03,              #   Report Count (3)
    0x81, 0x00,              #   Input (Data, Array, Absolute)
    0xC0,                    # End Collection
])

# PnP kimliği: kaynak 0x02 (USB-IF), Linux Foundation 0x1D6B / BlueZ 0x0246 (BlueZ'in kendi varsayılanı).
# --xiaomi-kimlik ile gerçek Mi kumandasının numarasına (Bluetooth SIG 0x2717 / 0x32B9) geçilir.
PNP_GENEL = bytes([0x02, 0x6B, 0x1D, 0x46, 0x02, 0x00, 0x01])
PNP_XIAOMI = bytes([0x01, 0x17, 0x27, 0xB9, 0x32, 0x09, 0xD7])


def gomulu_profil(xiaomi_kimlik=False):
    """Koda gömülü sade kumanda profili (dış dosya gerekmez).

    Numaralar, bu projede ilk eşleşen Mi TV Stick'in ezberiyle uyumlu olsun diye gerçek kumandanın standart HOGP
    sırasını izler: pil 0x0015, cihaz bilgisi 0x0019 (9 özellik), tuş servisi 0x002c; tuş raporu 0x003b, onun
    abonelik kutusu 0x003c. Ses/mikrofon, Xiaomi'ye özel raporlar, yazılım güncelleme ve Google ses servisi yok.
    """
    def oz(uuid, ozel, deger=b'', tanimlar=()):
        return {'uuid': uuid, 'properties': ozel, 'value': deger.hex(),
                'descriptors': [{'uuid': u, 'value': v.hex()} for u, v in tanimlar]}

    def u16(x):
        return '0000%04x%s' % (x, TABAN)

    yazi = lambda t: t.encode() + b'\x00'
    return {'services': [
        {'uuid': u16(0x180F), 'characteristics': [oz(u16(0x2A19), 0x12, b'\x64')]},            # pil %100
        {'uuid': u16(0x180A), 'characteristics': [
            oz(u16(0x2A29), 0x02, yazi('TV Kumanda')),
            oz(u16(0x2A24), 0x02, yazi('BT Kumanda')),
            oz(u16(0x2A25), 0x02, yazi('0001')),
            oz(u16(0x2A27), 0x02, yazi('1.0')),
            oz(u16(0x2A26), 0x02, yazi('1.0')),
            oz(u16(0x2A28), 0x02, yazi('1.0')),
            oz(u16(0x2A23), 0x02, bytes(8)),                                                     # System ID
            oz(u16(0x2A2A), 0x02, bytes([0xFE, 0x00, 0x65, 0x78, 0x70, 0x65, 0x72])),         # IEEE 11073: deneysel
            oz(u16(0x2A50), 0x02, PNP_XIAOMI if xiaomi_kimlik else PNP_GENEL),
        ]},
        {'uuid': u16(0x1812), 'characteristics': [
            oz(u16(0x2A4A), 0x02, bytes([0x11, 0x01, 0x00, 0x02])),   # HID 1.11, ülke yok, normalde bağlanabilir
            oz(u16(0x2A4C), 0x04, b'\x00'),                            # kontrol noktası (askıya al / uyan)
            oz(u16(0x2A4E), 0x06, b'\x01'),                            # protokol modu: rapor
            oz(u16(0x2A4B), 0x02, RAPOR_TANIMI),
            oz(u16(0x2A22), 0x12, bytes(8)),                           # açılış klavyesi girişi (HOGP; kullanılmaz)
            oz(u16(0x2A32), 0x0E, b'\x00'),                            # açılış klavyesi çıkışı (HOGP; kullanılmaz)
            oz(u16(0x2A4D), 0x12, bytes(6), [(u16(0x2908), b'\x01\x01')]),   # tuş raporu: Report ID 1, giriş
        ]},
    ]}

# HID tüketici kullanım kodları (Mi kumandasının raporu: 3 × 16 bit kullanım, Report ID 1)
TUSLAR = {'up': 0x42, 'down': 0x43, 'left': 0x44, 'right': 0x45, 'ok': 0x41, 'back': 0x224, 'home': 0x223,
          'power': 0x30, 'vol+': 0xE9, 'vol-': 0xEA, 'mute': 0xE2, 'play': 0xCD, 'menu': 0x40}

# ATT işlem kodları
ERR, MTU_REQ, MTU_RSP = 0x01, 0x02, 0x03
FIND_INFO_REQ, FIND_INFO_RSP, FIND_TYPE_REQ, FIND_TYPE_RSP = 0x04, 0x05, 0x06, 0x07
READ_TYPE_REQ, READ_TYPE_RSP, READ_REQ, READ_RSP, BLOB_REQ, BLOB_RSP = 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D
MULTI_REQ, MULTI_RSP, GROUP_REQ, GROUP_RSP = 0x0E, 0x0F, 0x10, 0x11
WRITE_REQ, WRITE_RSP, WRITE_CMD, SIGNED_WRITE = 0x12, 0x13, 0x52, 0xD2
NOTIFY, CONFIRM = 0x1B, 0x1E
E_INVALID_HANDLE, E_NOT_SUPPORTED, E_INVALID_OFFSET, E_NOT_FOUND, E_GROUP = 0x01, 0x06, 0x07, 0x0A, 0x10

PRIMARY, INCLUDE, CHRC, CCCD = 0x2800, 0x2802, 0x2803, 0x2902


def yaz(*parca):
    print(*parca, flush=True)


def uuid_bayt(u):
    """'2a4d', 0x2a4d ya da tam UUID → ATT'de kullanılan küçük-sonlu bayt (2 ya da 16)."""
    if isinstance(u, int):
        return struct.pack('<H', u)
    u = u.lower()
    if len(u) == 4:
        return struct.pack('<H', int(u, 16))
    if u.startswith('0000') and u.endswith(TABAN):
        return struct.pack('<H', int(u[4:8], 16))
    return uuidlib.UUID(u).bytes[::-1]


class Oznitelik:
    def __init__(self, kol, tur, deger=b'', bitis=None):
        self.kol, self.tur, self.deger, self.bitis = kol, uuid_bayt(tur), bytes(deger), bitis


def tablo_kur(profil):
    """Stick'in 13:53'te ezberlediği tabloyu kurar (bkz. modül açıklaması).

    0x0001–0x0014: bluetoothd'nin kendi servisleri (GAP, GATT, BLE-MIDI); değerleri bizim.
    0x0015–…: emülatör profilinin 1800/1801 dışındaki servisleri, BlueZ kuralıyla: servis bildirimi; her özellik
    için bildirim, değer, (bildirim/gösterge varsa) CCCD, sonra profildeki diğer tanımlayıcılar.
    """
    t = []

    def ekle(tur, deger=b'', bitis=None):
        o = Oznitelik(len(t) + 1, tur, deger, bitis)
        t.append(o)
        return o

    def ozellik(tur, ozel, deger=b''):
        kol = len(t) + 2
        ekle(CHRC, struct.pack('<BH', ozel, kol) + uuid_bayt(tur))
        return ekle(tur, deger)

    # GAP 0x0001–0x0005
    s = ekle(PRIMARY, uuid_bayt(0x1800))
    ozellik(0x2A00, 0x02, b'Xiaomi RC')
    ozellik(0x2A01, 0x02, b'\x80\x01')            # görünüm: genel kumanda
    s.bitis = len(t)
    # GATT 0x0006–0x000f
    s = ekle(PRIMARY, uuid_bayt(0x1801))
    ozellik(0x2A05, 0x20, struct.pack('<HH', 1, 0xFFFF))
    ekle(CCCD, b'\x02\x00')
    ozellik(0x2B29, 0x0A, b'\x00')
    ozellik(0x2B2A, 0x02, bytes(range(16)))        # veritabanı özeti (sabit)
    ozellik(0x2B3A, 0x02, b'\x00')
    s.bitis = len(t)
    # BLE-MIDI 0x0010–0x0014 (bluetoothd'nin eklentisi; yalnızca numaralar kaymasın diye)
    s = ekle(PRIMARY, uuid_bayt('03b80e5a-ede8-4b33-a751-6ce34ec4c700'))
    ozellik('7772e5db-3868-4112-a1a9-f2669d106bf3', 0x1E, b'')
    ekle(CCCD, b'\x00\x00')
    ekle(0x2901, b'MIDI')
    s.bitis = len(t)

    rapor1 = None
    for servis in profil['services']:
        su = servis['uuid']
        if su[4:8] in ('1800', '1801') and su.endswith(TABAN):
            continue
        s = ekle(PRIMARY if servis.get('type', 0) == 0 else 0x2801, uuid_bayt(su))
        for c in servis['characteristics']:
            ozel = c['properties'] & 0x3E               # read, wnr, write, notify, indicate (emülatörle aynı)
            deger = ozellik(c['uuid'], ozel, bytes.fromhex(c.get('value', '')))
            if ozel & 0x30:
                ekle(CCCD, b'\x01\x00' if ozel & 0x10 else b'\x02\x00')
            for d in c['descriptors']:
                if d['uuid'][4:8] == '2902':
                    continue
                dv = bytes.fromhex(d.get('value', ''))
                ekle(d['uuid'], dv)
                if d['uuid'][4:8] == '2908' and dv == b'\x01\x01' and su[4:8] == '1812' and ozel & 0x10:
                    rapor1 = deger
        s.bitis = len(t)
    if rapor1 is None:
        raise SystemExit('HATA ' + t('profilde tüketici giriş raporu (Report ID 1) yok', 'profile has no consumer input report (Report ID 1)'))
    return t, rapor1


class Baglanti:
    def __init__(self, sunucu, sock, adres):
        self.s, self.sock, self.adres, self.mtu = sunucu, sock, adres, 23
        self.hazir = False   # Stick ilk isteğini gönderdi mi (bağlantı şifreli ve konuşuyor)
        self.izle = GLib.io_add_watch(sock.fileno(), GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.okundu)
        # Sessiz bağlantı: Stick eşleşme isteğini bağlantıyla aynı anda atıyor, bazı çipler (Serif'in Realtek'i) o
        # ilk paketi kaçırıyor; Stick de 30 sn cevap bekliyor. Normalde Stick ilk saniyede konuşur; 6 sn sessizse
        # bağlantıyı bırakıp Stick'in hemen yeniden denemesini sağlıyoruz (kayıp rastgele, ikinci deneme genelde tutar).
        GLib.timeout_add_seconds(6, self.sessiz_mi)

    def sessiz_mi(self):
        if not self.hazir and self.s.baglanti is self:
            yaz('SESSIZ ' + t('6 sn konuşmadı, bağlantı koparılıyor (Stick yeniden dener)',
                               'silent for 6 s, dropping the link (the box will retry)'))
            self.s.koptu(self)
            # Soketi kapatmak yetmiyor: Stick'in bekleyen (kaybolan) eşleşme isteği bağlantıyı 30 sn açık tutuyor.
            # bluetoothd'den bağlantıyı gerçekten kopartmasını istiyoruz; Stick hemen yeniden dener.
            self.s.kopar(self.adres)
        return False

    def kapat(self):
        GLib.source_remove(self.izle)
        try:
            self.sock.close()
        except OSError:
            pass

    def gonder(self, veri):
        try:
            self.sock.send(veri[:self.mtu])
            return True
        except OSError as e:
            yaz('HATA ' + t('gönderim', 'send'), e)
            return False

    def hata(self, istek, kol, kod):
        self.gonder(struct.pack('<BBHB', ERR, istek, kol, kod))

    def okundu(self, kaynak, kosul):
        try:
            pdu = self.sock.recv(1024)
        except OSError as e:
            yaz('IZ okuma hatası', e, 'koşul', int(kosul))
            pdu = b''
        if not pdu:
            self.s.koptu(self)
            return False
        try:
            self.isle(pdu)
        except (struct.error, IndexError) as e:
            yaz('HATA ' + t('bozuk istek', 'malformed request'), pdu.hex(), e)
            self.hata(pdu[0], 0, E_NOT_SUPPORTED)
        return True

    def aralik(self, bas, son):
        return [o for o in self.s.tablo if bas <= o.kol <= son]

    def isle(self, pdu):
        op, t = pdu[0], self.s.tablo
        if not self.hazir:
            self.hazir = True
            if self.s.hedef is None and self.s.eslesmis_mi(self.adres):
                self.s.hedef = self.adres      # eşleşme modunda zaten eşleşmiş bir cihaz bağlandı
                yaz('YENI_HEDEF', self.adres)
            yaz('BAGLANDI', self.adres)
        if os.environ.get('BT_IZ'):
            yaz('IZ <', pdu.hex())
        if op == MTU_REQ:
            istemci, = struct.unpack_from('<H', pdu, 1)
            self.gonder(struct.pack('<BH', MTU_RSP, SUNUCU_MTU))
            self.mtu = max(23, min(istemci, SUNUCU_MTU))
        elif op == GROUP_REQ:
            bas, son = struct.unpack_from('<HH', pdu, 1)
            if pdu[5:] != uuid_bayt(PRIMARY):
                return self.hata(op, bas, E_GROUP)
            bulunan = [o for o in self.aralik(bas, son) if o.tur == uuid_bayt(PRIMARY)]
            if not bulunan:
                return self.hata(op, bas, E_NOT_FOUND)
            uz = len(bulunan[0].deger)
            out = b''
            for o in bulunan:
                if len(o.deger) != uz or 2 + len(out) + 4 + uz > self.mtu:
                    break
                out += struct.pack('<HH', o.kol, o.bitis) + o.deger
            self.gonder(struct.pack('<BB', GROUP_RSP, 4 + uz) + out)
        elif op == FIND_TYPE_REQ:
            bas, son, tur = struct.unpack_from('<HHH', pdu, 1)
            aranan = pdu[7:]
            out = b''
            for o in self.aralik(bas, son):
                if o.tur == uuid_bayt(tur) and o.deger == aranan and len(out) + 4 < self.mtu - 1:
                    out += struct.pack('<HH', o.kol, o.bitis or o.kol)
            self.gonder(bytes([FIND_TYPE_RSP]) + out) if out else self.hata(op, bas, E_NOT_FOUND)
        elif op == READ_TYPE_REQ:
            bas, son = struct.unpack_from('<HH', pdu, 1)
            tur = pdu[5:]
            bulunan = [o for o in self.aralik(bas, son) if o.tur == tur]
            if not bulunan:
                return self.hata(op, bas, E_NOT_FOUND)
            uz = min(len(bulunan[0].deger), self.mtu - 4, 253)
            out = b''
            for o in bulunan:
                if min(len(o.deger), self.mtu - 4, 253) != uz or 2 + len(out) + 2 + uz > self.mtu:
                    break
                out += struct.pack('<H', o.kol) + o.deger[:uz]
            self.gonder(struct.pack('<BB', READ_TYPE_RSP, 2 + uz) + out)
        elif op == FIND_INFO_REQ:
            bas, son = struct.unpack_from('<HH', pdu, 1)
            bulunan = self.aralik(bas, son)
            if not bulunan:
                return self.hata(op, bas, E_NOT_FOUND)
            bicim = 1 if len(bulunan[0].tur) == 2 else 2
            out = b''
            for o in bulunan:
                if len(o.tur) != len(bulunan[0].tur) or 2 + len(out) + 2 + len(o.tur) > self.mtu:
                    break
                out += struct.pack('<H', o.kol) + o.tur
            self.gonder(struct.pack('<BB', FIND_INFO_RSP, bicim) + out)
        elif op in (READ_REQ, BLOB_REQ):
            kol, = struct.unpack_from('<H', pdu, 1)
            ofs = struct.unpack_from('<H', pdu, 3)[0] if op == BLOB_REQ else 0
            if not 1 <= kol <= len(t):
                return self.hata(op, kol, E_INVALID_HANDLE)
            deger = t[kol - 1].deger
            if ofs > len(deger):
                return self.hata(op, kol, E_INVALID_OFFSET)
            self.gonder(bytes([READ_RSP if op == READ_REQ else BLOB_RSP]) + deger[ofs:ofs + self.mtu - 1])
        elif op == MULTI_REQ:
            out = b''
            for i in range(1, len(pdu), 2):
                kol, = struct.unpack_from('<H', pdu, i)
                if not 1 <= kol <= len(t):
                    return self.hata(op, kol, E_INVALID_HANDLE)
                out += t[kol - 1].deger
            self.gonder(bytes([MULTI_RSP]) + out[:self.mtu - 1])
        elif op in (WRITE_REQ, WRITE_CMD, SIGNED_WRITE):
            kol, = struct.unpack_from('<H', pdu, 1)
            if not 1 <= kol <= len(t):
                return self.hata(op, kol, E_INVALID_HANDLE) if op == WRITE_REQ else None
            o = t[kol - 1]
            o.deger = pdu[3:] if op != SIGNED_WRITE else pdu[3:-12]
            if o.tur == uuid_bayt(CCCD):
                yaz('ABONE 0x%04x %s' % (kol, o.deger.hex()))
            if op == WRITE_REQ:
                self.gonder(bytes([WRITE_RSP]))
        elif op == CONFIRM:
            pass
        elif op & 0x40:          # komut (cevap beklenmez)
            pass
        else:
            self.hata(op, 0, E_NOT_SUPPORTED)


class Ajan(_DBusNesne):
    """Just Works eşleşmesini sormadan onaylar.

    Hedef adres varsa yalnızca onu; yoksa (eşleşme modu) ilk eşleşen cihazı kabul eder ve hedef yapar. Eşleşme modu
    yalnızca kullanıcı Bağlan'a basıp 3 dakikalık eşleşme yayınını açtığında anlamlı; o sırada başka birinin kendi
    isteğiyle "Xiaomi RC"ye eşleşmeye çalışması pek olası değil.
    """
    def __init__(self, bus, yol, sunucu):
        super().__init__(bus, yol)
        self.s = sunucu

    def kontrol(self, cihaz):
        adres = str(cihaz).rsplit('/dev_', 1)[-1].replace('_', ':').upper()
        if self.s.hedef is None:
            self.s.hedef = adres
            yaz('YENI_HEDEF', adres)
            return
        if adres != self.s.hedef:
            yaz('HATA ' + t('başka cihaz eşleşmek istedi, reddedildi', 'another device tried to pair, rejected'), adres)
            raise dbus.exceptions.DBusException('Yalnızca Stick', name='org.bluez.Error.Rejected')

    @_metot('org.bluez.Agent1', in_signature='o')
    def RequestAuthorization(self, cihaz):
        self.kontrol(cihaz)
        yaz('ESLESME_OK ' + t('eşleşme onaylandı', 'pairing accepted'))

    @_metot('org.bluez.Agent1', in_signature='ou')
    def RequestConfirmation(self, cihaz, _kod):
        self.kontrol(cihaz)
        yaz('ESLESME_OK ' + t('eşleşme onaylandı', 'pairing accepted'))

    @_metot('org.bluez.Agent1', in_signature='os')
    def AuthorizeService(self, cihaz, _uuid):
        self.kontrol(cihaz)

    @_metot('org.bluez.Agent1')
    def Cancel(self):
        yaz('ESLESME_IPTAL ' + t('eşleşme iptal', 'pairing cancelled'))

    @_metot('org.bluez.Agent1')
    def Release(self):
        pass


class Yayin(_DBusNesne):
    """bluetoothd üzerinden yeniden bağlanma yayını (Stick eşleşmiş kumandasını bu yayınla bulur)."""
    IFACE = 'org.bluez.LEAdvertisement1'

    def __init__(self, bus, yol):
        super().__init__(bus, yol)
        self.yol = yol

    @_metot('org.freedesktop.DBus.Properties', in_signature='s', out_signature='a{sv}')
    def GetAll(self, arayuz):
        return {'Type': 'peripheral', 'ServiceUUIDs': dbus.Array(['1812'], signature='s'),
                'LocalName': 'Xiaomi RC', 'Appearance': dbus.UInt16(0x0180), 'Discoverable': dbus.Boolean(True)}

    @_metot(IFACE)
    def Release(self):
        yaz('YAYIN', t('bitti', 'ended'))


class Sunucu:
    def __init__(self, hedef, profil_yolu, xiaomi_kimlik=False):
        import json
        self.hedef = hedef.upper() if hedef else None   # None: eşleşme modu
        profil = json.loads(Path(profil_yolu).read_text()) if profil_yolu else gomulu_profil(xiaomi_kimlik)
        self.profil_adi = Path(profil_yolu).name if profil_yolu else t('gömülü', 'built-in')
        self.tablo, self.rapor1 = tablo_kur(profil)
        self.baglanti = None
        self.dinle = None
        self.cikis_kodu = 0

    def basla(self):
        dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
        bus = dbus.SystemBus()
        # bluetoothd yeni başlıyorsa (uykudan uyanma) adaptör birkaç saniye geç görünebilir
        for _ in range(40):
            try:
                nesneler = dbus.Interface(bus.get_object('org.bluez', '/'),
                                          'org.freedesktop.DBus.ObjectManager').GetManagedObjects()
                adaptor_yol = next(p for p, v in nesneler.items() if 'org.bluez.Adapter1' in v)
                break
            except (dbus.exceptions.DBusException, StopIteration):
                time.sleep(0.5)
        else:
            raise SystemExit('HATA ' + t('Bluetooth adaptörü bulunamadı (bluetoothd çalışıyor mu?)',
                                          'Bluetooth adapter not found (is bluetoothd running?)'))
        adres = str(nesneler[adaptor_yol]['org.bluez.Adapter1']['Address'])
        self.bus, self.adaptor_yol = bus, adaptor_yol

        # ATT kanalı: bluetoothd'den sonra dinlemeye başlayan kazanır
        self.dinle = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
        self.dinle.bind((adres, 0, ATT_CID, LE_PUBLIC))
        self.dinle.listen(1)
        GLib.io_add_watch(self.dinle.fileno(), GLib.IO_IN, self.kabul)

        self.ajan = Ajan(bus, '/tvkumanda/ajan', self)
        yonetici = dbus.Interface(bus.get_object('org.bluez', '/org/bluez'), 'org.bluez.AgentManager1')
        yonetici.RegisterAgent('/tvkumanda/ajan', 'NoInputNoOutput')
        yonetici.RequestDefaultAgent('/tvkumanda/ajan')

        self.ozellik = dbus.Interface(bus.get_object('org.bluez', adaptor_yol), 'org.freedesktop.DBus.Properties')
        self.eski_ad = self.ozellik.Get('org.bluez.Adapter1', 'Alias')
        self.ozellik.Set('org.bluez.Adapter1', 'Alias', dbus.String('Xiaomi RC'))
        self.yayin = Yayin(bus, '/tvkumanda/yayin')
        yy = dbus.Interface(bus.get_object('org.bluez', adaptor_yol), 'org.bluez.LEAdvertisingManager1')
        yy.RegisterAdvertisement('/tvkumanda/yayin', {},
                                 reply_handler=lambda: yaz('YAYIN', t('açık', 'on')),
                                 error_handler=lambda e: yaz('HATA ' + t('yayın', 'advertisement'), e))

        GLib.io_add_watch(sys.stdin.fileno(), GLib.IO_IN | GLib.IO_HUP, self.komut_oku)
        yaz('HAZIR ' + t('adaptör %s, profil %s, tablo 0x0001-0x%04x, tuş raporu 0x%04x',
                         'adapter %s, profile %s, table 0x0001-0x%04x, key report 0x%04x')
            % (adres, self.profil_adi, len(self.tablo), self.rapor1.kol))
        if self.hedef is None:
            yaz('ESLESME_MODU ' + t('ilk eşleşen cihaz kabul edilecek', 'the first device that pairs will be accepted'))
        # bluetoothd yeniden başlarsa (ör. uykudan uyanınca) ATT kanalı, yayın ve ajan ona geçer/kaybolur.
        # Kendimizi yamamak yerine çıkıyoruz; pencere Bağlan'ı (ayar + yayın + yeni sunucu) yeniden çalıştırır.
        bus.add_signal_receiver(self.bluez_degisti, signal_name='NameOwnerChanged',
                                dbus_interface='org.freedesktop.DBus', arg0='org.bluez')
        self.dongu = GLib.MainLoop()
        try:
            self.dongu.run()
        finally:
            try:
                self.ozellik.Set('org.bluez.Adapter1', 'Alias', self.eski_ad)
            except dbus.exceptions.DBusException:
                pass

    def kopar(self, adres):
        try:
            yol = self.adaptor_yol + '/dev_' + adres.replace(':', '_')
            dbus.Interface(self.bus.get_object('org.bluez', yol), 'org.bluez.Device1').Disconnect(
                reply_handler=lambda: None, error_handler=lambda e: yaz('IZ koparma', e))
        except dbus.exceptions.DBusException as e:
            yaz('IZ koparma', e)

    def eslesmis_mi(self, adres):
        try:
            yol = self.adaptor_yol + '/dev_' + adres.replace(':', '_')
            ozel = dbus.Interface(self.bus.get_object('org.bluez', yol), 'org.freedesktop.DBus.Properties')
            return bool(ozel.Get('org.bluez.Device1', 'Paired'))
        except dbus.exceptions.DBusException:
            return False

    def bluez_degisti(self, _ad, eski, yeni):
        if eski and not yeni:
            yaz('BLUEZ_YENIDEN ' + t('bluetoothd kapandı (uyku ya da yeniden başlatma)', 'bluetoothd stopped (sleep or restart)'))
            self.cikis_kodu = 3
            self.dongu.quit()

    def kabul(self, *_):
        sock, (adres, *_) = self.dinle.accept()
        adres = adres.upper()
        if self.hedef is not None and adres != self.hedef:
            yaz('HATA ' + t('beklenmeyen cihaz bağlandı', 'unexpected device connected'), adres)
            sock.close()
            return True
        # Şifreleme iste: Stick (Android) bağlanınca şifrelemeyi kendisi başlatmıyor, çevre birimden "güvenlik
        # isteği" bekliyor; gelmezse anahtarı bozuk sayıp yeniden eşleşmeye kalkıyor. Çekirdek bu ayarla SMP
        # Security Request gönderir, Stick kayıtlı anahtarla şifreler.
        try:
            sock.setsockopt(SOL_BLUETOOTH, BT_SECURITY, struct.pack('BB', BT_SECURITY_MEDIUM, 0))
        except OSError as e:
            yaz('HATA ' + t('şifreleme isteği', 'encryption request'), e)
        if self.baglanti:
            self.baglanti.kapat()
        self.baglanti = Baglanti(self, sock, adres)
        yaz('BAGLANIYOR', adres)
        return True

    def koptu(self, b):
        if b is self.baglanti:
            self.baglanti.kapat()
            self.baglanti = None
            yaz('KOPTU')

    def bildir(self, deger):
        return self.baglanti.gonder(struct.pack('<BH', NOTIFY, self.rapor1.kol) + deger)

    def komut_oku(self, kaynak, kosul):
        satir = sys.stdin.readline()
        if not satir:
            self.dongu.quit()
            return False
        tus = satir.strip().lower()
        if tus == 'quit':
            self.dongu.quit()
        elif tus == 'status':
            yaz('DURUM', 'bagli' if self.baglanti and self.baglanti.hazir else 'bagli_degil')
        elif tus in TUSLAR:
            if not self.baglanti or not self.baglanti.hazir:
                yaz('BAGLI_DEGIL', tus)
            elif self.bildir(struct.pack('<H', TUSLAR[tus]) + bytes(4)):
                GLib.timeout_add(80, lambda: (self.baglanti and self.bildir(bytes(6)), False)[1])
                yaz('GONDERILDI', tus)
        elif tus:
            yaz('BILINMEYEN', tus)
        return True


def sunucu_main(argv):
    a = argparse.ArgumentParser(prog='bt-kumanda.py sunucu')
    a.add_argument('--hedef', default='', help='Stick Bluetooth adresi (boş: eşleşme modu, ilk eşleşen cihaz)')
    a.add_argument('--profil', default='', help='gerçek kumanda profili (JSON); boş: gömülü sade profil')
    a.add_argument('--xiaomi-kimlik', action='store_true', help='gömülü profilde Xiaomi PnP kimliği kullan')
    a.add_argument('--tablo', action='store_true', help='yalnızca tabloyu yazdır ve çık')
    g = a.parse_args(argv)
    s = Sunucu(g.hedef, g.profil, g.xiaomi_kimlik)
    if g.tablo:
        for o in s.tablo:
            print('0x%04x %s %s' % (o.kol, o.tur[::-1].hex(), o.deger.hex()))
        return 0
    s.basla()
    return s.cikis_kodu


# =====================================================================================================================
# YARDIMCI (pkexec ile root: çekirdeğin Bluetooth yönetim kanalı, mgmt)
# =====================================================================================================================
AF_BLUETOOTH, BTPROTO_HCI, HCI_CHANNEL_CONTROL, HCI_DEV_NONE = 31, 1, 3, 0xFFFF
CMD_COMPLETE, CMD_STATUS = 0x0001, 0x0002
READ_INDEX_LIST, READ_INFO, SET_POWERED, SET_SSP, SET_BREDR, SET_STATIC_ADDR = 0x0003, 0x0004, 0x0005, 0x000B, 0x002A, 0x002B
ADD_ADV, REMOVE_ADV = 0x003E, 0x003F

# Yayın: üretici alanı FF 00 00 · kısa ad "MI RC" · HID 1812 · sınıf 000504 · TX gücü 0; tarama yanıtı "Xiaomi RC"
YAYIN_VERISI = bytes.fromhex('03ff000006084d4920524303021218040d040500020a00')
TARAMA_YANITI = bytes.fromhex('0a095869616f6d69205243')
YAYIN_BAGLANABILIR, YAYIN_SINIRLI = 0x01, 0x04
SURE = 180
MAIN_CONF = Path('/etc/bluetooth/main.conf')

AYAR_ADLARI = ['powered', 'connectable', 'fast-connectable', 'discoverable', 'bondable', 'link-security', 'ssp',
               'br/edr', 'hs', 'le', 'advertising', 'secure-conn', 'debug-keys', 'privacy', 'configuration',
               'static-addr', 'phy-configuration', 'wide-band-speech']
POWERED, BREDR, STATIC = 1 << 0, 1 << 7, 1 << 15

DURUMLAR = {0x01: ('bilinmeyen komut', 'unknown command'), 0x03: ('başarısız', 'failed'),
            0x05: ('kimlik doğrulama başarısız', 'authentication failed'), 0x0A: ('meşgul', 'busy'),
            0x0B: ('reddedildi', 'rejected'), 0x0C: ('desteklenmiyor', 'not supported'),
            0x0D: ('geçersiz değer', 'invalid parameters'), 0x0F: ('çip kapalı', 'adapter powered off'),
            0x11: ('çip bulunamadı (uykudan sonra yeniden tanınıyor olabilir)',
                   'adapter not found (may be re-initialising after sleep)'),
            0x14: ('izin yok (yönetici yetkisi gerekir)', 'permission denied (needs root)')}


class MgmtHatasi(Exception):
    pass


class Mgmt:
    def __init__(self):
        self.s = socket.socket(AF_BLUETOOTH, socket.SOCK_RAW, BTPROTO_HCI)
        self.s.bind((HCI_DEV_NONE, HCI_CHANNEL_CONTROL))
        self.s.settimeout(5)

    def komut(self, op, indeks=HCI_DEV_NONE, veri=b''):
        self.s.send(struct.pack('<HHH', op, indeks, len(veri)) + veri)
        bitis = time.monotonic() + 5
        while time.monotonic() < bitis:
            pdu = self.s.recv(1024)
            olay, ind, uz = struct.unpack_from('<HHH', pdu)
            if olay not in (CMD_COMPLETE, CMD_STATUS) or ind != indeks:
                continue                     # başka olaylar (yeni ayarlar, yayın eklendi…) da bu kanaldan gelir
            kod, durum = struct.unpack_from('<HB', pdu, 6)
            if kod != op:
                continue
            if durum:
                raise MgmtHatasi(t(*DURUMLAR[durum]) if durum in DURUMLAR else t('hata 0x%02x', 'error 0x%02x') % durum)
            return pdu[9:6 + uz]
        raise MgmtHatasi(t('cevap gelmedi', 'no reply'))

    def cip(self):
        """Birincil çipin numarası (hci0, hci1…; uykudan sonra değişebilir)."""
        veri = self.komut(READ_INDEX_LIST)
        sayi, = struct.unpack_from('<H', veri)
        if not sayi:
            raise MgmtHatasi(t('Bluetooth çipi bulunamadı', 'no Bluetooth adapter found'))
        return struct.unpack_from('<H', veri, 2)[0]

    def ayarlar(self, indeks):
        veri = self.komut(READ_INFO, indeks)
        return struct.unpack_from('<I', veri, 13)[0]      # adres 6, sürüm 1, üretici 2, desteklenen 4, geçerli 4


def ayar_yazisi(bitler):
    return ' '.join(ad for i, ad in enumerate(AYAR_ADLARI) if bitler & (1 << i))




def yeniden_eslesmeye_izin():
    """Stick bir aksilikten sonra "baştan eşleşelim" diyebiliyor; bluetoothd eşleşmiş cihazın yeniden eşleşmesini
    varsayılan olarak reddeder (never). "confirm": ajana sorar; BT Kumanda sunucusu yalnızca hedef Stick'i onaylar.
    Değişirse True (bluetoothd yeniden başlatıldı)."""
    metin = MAIN_CONF.read_text()
    if re.search(r'^JustWorksRepairing *= *confirm\s*$', metin, re.M):
        return False
    yaz('ADIM: ' + t('Yeniden eşleşmeye izin veriliyor', 'Allowing re-pairing') + ' (JustWorksRepairing = confirm)')
    yeni, n = re.subn(r'^#? *JustWorksRepairing *=.*$', 'JustWorksRepairing = confirm', metin, count=1, flags=re.M)
    if not n:
        yeni = re.sub(r'^\[General\]\s*$', '[General]\nJustWorksRepairing = confirm', metin, count=1, flags=re.M)
    MAIN_CONF.write_text(yeni)
    subprocess.run(['systemctl', 'restart', 'bluetooth'], check=False)
    return True


def cip_bekle(m):
    for _ in range(40):
        try:
            i = m.cip()
            if m.ayarlar(i) & POWERED:
                return i
        except MgmtHatasi:
            pass
        time.sleep(0.5)
    return m.cip()


USB_GUC_YEDEK = Path('/run/tvkumanda-usb-guc')


def usb_guc(i, deger=None):
    """Çipin USB güç tasarrufu (power/control: auto = uykuya geçebilir, on = hep uyanık).

    Neden: eşleşme yayını sırasında bilgisayarla çip arasında trafik olmadığından USB 2 sn sonra uykuya geçiyor.
    Stick bağlanınca çip USB'yi uyandırıyor; uyanırken veri kanalı olay kanalından birkaç ms önce cevap verirse
    Stick'in eşleşme isteği "bağlantı kuruldu" olayından önce varıyor ve çekirdek onu atıyor ("ACL packet for unknown
    connection handle"; 6 Aralık fabrika ayarı testinde 3 deneme). Çekirdeğin poll-sync düzeltmesi bu sırayı yalnızca
    USB uyanıkken koruyabiliyor. Çip USB değilse (ör. UART) bir şey yapmaz.
    """
    yol = Path(f'/sys/class/bluetooth/hci{i}/device/../power/control')
    if not yol.exists() or not (yol.parent.parent / 'idVendor').exists():
        return None
    if deger is None:
        return yol.read_text().strip()
    yol.write_text(deger)
    return deger


def h_baglan(hazir, eslesme=True):
    m = Mgmt()
    if yeniden_eslesmeye_izin():
        time.sleep(1)
    i = cip_bekle(m)
    try:
        onceki = usb_guc(i)
        if onceki and onceki != 'on':
            USB_GUC_YEDEK.write_text(onceki)
            usb_guc(i, 'on')
            yaz('ADIM: ' + t(f'Bluetooth çipinin USB güç tasarrufu kapatıldı (önceki: {onceki})',
                                  f'USB power saving of the Bluetooth adapter turned off (was: {onceki})'))
    except OSError as e:
        yaz('UYARI: ' + t('USB güç tasarrufu kapatılamadı', 'could not turn off USB power saving') + f': {e}')
    bitler = m.ayarlar(i)
    if bitler & BREDR or bitler & STATIC or not bitler & POWERED:
        yaz('ADIM: ' + t("Bluetooth yalnızca BLE'ye alınıyor", 'Switching Bluetooth to LE-only'))
        for ad, op, veri in ((t('güç kapat', 'power off'), SET_POWERED, b'\x00'),
                             (t('klasik Bluetooth kapat', 'classic Bluetooth off'), SET_BREDR, b'\x00'),
                             (t('ikinci adresi sıfırla', 'clear static address'), SET_STATIC_ADDR, bytes(6)),
                             (t('güç aç', 'power on'), SET_POWERED, b'\x01')):
            try:
                m.komut(op, i, veri)
            except MgmtHatasi as e:
                yaz(f'UYARI: {ad}: {e}')
    yaz('AYAR: ' + ayar_yazisi(m.ayarlar(i)))

    if not eslesme:
        return 0     # eşleşmiş Stick sunucunun kendi (D-Bus) yayınıyla bağlanır; o yayın sunucuyla birlikte kalkar
    for _ in range(60):
        if Path(hazir).exists():
            break
        time.sleep(0.5)
    else:
        yaz('HATA: ' + t('sunucu hazır olmadı', 'server did not start'))
        return 1
    try:
        m.komut(REMOVE_ADV, i, b'\x01')
    except MgmtHatasi:
        pass                                     # yoksa sorun değil
    try:
        m.komut(ADD_ADV, i, struct.pack('<BIHHBB', 1, YAYIN_BAGLANABILIR | YAYIN_SINIRLI, 0, SURE,
                                        len(YAYIN_VERISI), len(TARAMA_YANITI)) + YAYIN_VERISI + TARAMA_YANITI)
    except MgmtHatasi as e:
        yaz('HATA: ' + t('eşleşme yayını açılamadı', 'could not start pairing advertisement') + f': {e}')
        return 1
    yaz(f'YAYIN: {SURE}')
    return 0


def h_geri():
    m = Mgmt()
    i = m.cip()
    try:
        if USB_GUC_YEDEK.exists():
            usb_guc(i, USB_GUC_YEDEK.read_text().strip() or 'auto')
            USB_GUC_YEDEK.unlink()
    except OSError as e:
        yaz('UYARI: ' + t('USB güç tasarrufu geri alınamadı', 'could not restore USB power saving') + f': {e}')
    try:
        m.komut(REMOVE_ADV, i, b'\x01')
    except MgmtHatasi:
        pass
    # Klasik Bluetooth kapatılınca çekirdek SSP'yi (güvenli eşleşme) de kapatıyor, açınca geri açmıyor: elle açılır.
    for ad, op, veri in ((t('güç kapat', 'power off'), SET_POWERED, b'\x00'),
                         (t('klasik Bluetooth aç', 'classic Bluetooth on'), SET_BREDR, b'\x01'),
                         (t('güvenli eşleşme (SSP) aç', 'secure simple pairing on'), SET_SSP, b'\x01'),
                         (t('güç aç', 'power on'), SET_POWERED, b'\x01')):
        try:
            m.komut(op, i, veri)
        except MgmtHatasi as e:
            yaz(f'UYARI: {ad}: {e}')
    yaz('AYAR: ' + ayar_yazisi(m.ayarlar(i)))
    return 0


def h_bilgi():
    m = Mgmt()
    i = m.cip()
    yaz(t('ÇİP', 'ADAPTER') + f': hci{i}')
    yaz('AYAR: ' + ayar_yazisi(m.ayarlar(i)))
    return 0


def hazirla_main(argv):
    try:
        if len(argv) >= 2 and argv[0] == 'baglan':
            return h_baglan(argv[1], len(argv) > 2 and argv[2] == 'eslesme')
        if argv[:1] == ['geri']:
            return h_geri()
        if argv[:1] == ['bilgi']:
            return h_bilgi()
    except (MgmtHatasi, OSError) as e:
        yaz(f'HATA: {e}')
        return 1
    yaz(t('kullanım', 'usage') + ': bt-kumanda.py hazirla baglan <file> [eslesme] | geri | bilgi')
    return 2

# =====================================================================================================================
# PENCERE (GTK 3)
# =====================================================================================================================
AYAR_DOSYASI = Path.home() / '.config' / 'tvkumanda' / 'bt-kumanda.json'
KAYIT_DOSYASI = Path.home() / '.cache' / 'bt_kumanda.log'      # ham kayıt (sorun bildirmek için)
MASAUSTU_DOSYASI = Path.home() / '.local' / 'share' / 'applications' / 'bt-kumanda.desktop'
MAC = re.compile(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}')
GRI, SARI, YESIL, KIRMIZI = '#6c6380', '#d9a441', '#4caf7a', '#d9534f'

PENCERE_STILI = b"""
.btk { background-color: #17131f; color: #ece6f7; }
.btk label { color: #ece6f7; }
.btk .ipucu { color: #9a90ad; font-size: 9pt; }
.btk .baslik { font-weight: bold; font-size: 12pt; }
.btk .kutu { background-color: #241d31; border-radius: 12px; padding: 10px; }
.btk button { background-image: none; background-color: #2e2540; color: #ece6f7; border: none; border-radius: 10px;
              box-shadow: none; text-shadow: none; padding: 8px 12px; }
.btk button:hover { background-color: #3a2f52; }
.btk button:active { background-color: #6b4fa8; }
.btk button:disabled { background-color: #221c2e; color: #6c6380; }
.btk button:disabled label { color: #6c6380; }
.btk button.ana { background-color: #6b4fa8; font-weight: bold; }
.btk button.ana:hover { background-color: #7c5dbd; }
.btk button.yon { background-color: #3a2f52; font-size: 16pt; }
.btk button.ok { background-color: #6b4fa8; border-radius: 34px; font-weight: bold; }
.btk button.guc { background-color: #4a2330; }
.btk entry { background-color: #241d31; color: #ece6f7; border: 1px solid #3a2f52; border-radius: 8px; }
.btk textview, .btk textview text { background-color: #110e18; color: #b9b0cc; font-family: monospace; }
.btk expander title label { color: #9a90ad; }
"""


def ayar_oku():
    try:
        return json.loads(AYAR_DOSYASI.read_text())
    except (OSError, ValueError):
        pass
    # Önceki (PyQt) sürümün ayarlarını devral
    ayar = {}
    try:
        for satir in (Path.home() / '.config' / 'TvKumanda' / 'bt_kumanda.conf').read_text().splitlines():
            if '=' in satir:
                k, v = satir.split('=', 1)
                if k.strip() in ('stick', 'profil'):
                    ayar[k.strip()] = v.strip()
    except OSError:
        pass
    return ayar


def ayar_yaz(ayar):
    try:
        AYAR_DOSYASI.parent.mkdir(parents=True, exist_ok=True)
        AYAR_DOSYASI.write_text(json.dumps(ayar, indent=2))
    except OSError:
        pass


class Pencere:
    def __init__(self):
        from gi.repository import Gdk, Gtk
        self.Gtk, self.Gdk = Gtk, Gdk
        self.ayar = ayar_oku()
        self.sunucu = None        # sunucu süreci (bu dosya, "sunucu" modu)
        self.yardimci = None      # pkexec ile yardımcı süreci (bu dosya, "hazirla" modu)
        self.mod_degisti = False  # bu oturumda Bluetooth yalnızca BLE'ye alındı mı
        self.bagli = False
        self.eslesme = False      # bu Bağlan'da 3 dk eşleşme yayını açılıyor mu
        self.yarim = 0            # Stick'in konuşmadan kopma sayısı (yeniden eşleşme takılması)
        self.yeniden = False      # yardımcı bluetoothd'yi yeniden başlattı
        self.yenile_bekliyor = False
        kok = os.environ.get('XDG_RUNTIME_DIR') or '/tmp'
        self.hazir_dosya = Path(kok) / 'bt_kumanda.hazir'
        self.kur()
        self.durum(t('Kapalı', 'Off'), GRI, t(
            "Bağlan'a bas. Eşleşmiş cihaz kendisi bağlanır; ilk seferde cihazda kumanda eşleştirme ekranı ya da "
            'Ayarlar → Uzaktan kumandalar ve aksesuarlar → Aksesuar ekle → Xiaomi RC.',
            'Click Connect. A paired box reconnects by itself; the first time, put the box on its remote pairing '
            'screen or Settings → Remotes & Accessories → Add accessory → Xiaomi RC.'))

    # ---------- arayüz ----------
    def kur(self):
        Gtk, Gdk = self.Gtk, self.Gdk
        saglayici = Gtk.CssProvider()
        saglayici.load_from_data(PENCERE_STILI)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), saglayici,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.w = Gtk.Window(title=t('BT Kumanda — Mi Box / Mi TV Stick', 'Mi Box / Mi TV Stick Remote'))
        self.w.set_default_size(380, 620)
        self.w.set_icon_name('input-gaming')
        self.w.get_style_context().add_class('btk')
        self.w.connect('delete-event', self.kapaniyor)
        self.w.connect('key-press-event', self.tus_basildi)

        dikey = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        dikey.set_border_width(16)
        self.w.add(dikey)

        kutu = Gtk.Box(spacing=10)
        kutu.get_style_context().add_class('kutu')
        self.nokta = Gtk.Label()
        metin = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.baslik = Gtk.Label(xalign=0)
        self.baslik.get_style_context().add_class('baslik')
        self.alt = Gtk.Label(xalign=0, wrap=True, max_width_chars=40)
        self.alt.get_style_context().add_class('ipucu')
        metin.pack_start(self.baslik, False, False, 0)
        metin.pack_start(self.alt, False, False, 0)
        kutu.pack_start(self.nokta, False, False, 0)
        kutu.pack_start(metin, True, True, 0)
        dikey.pack_start(kutu, False, False, 0)

        satir = Gtk.Box(spacing=8, homogeneous=True)
        self.b_baglan = self.dugme(t('Bağlan', 'Connect'), self.baglan, 'ana')
        self.b_durdur = self.dugme(t('Durdur', 'Stop'), lambda: self.durdur())
        self.b_durdur.set_sensitive(False)
        satir.pack_start(self.b_baglan, True, True, 0)
        satir.pack_start(self.b_durdur, True, True, 0)
        dikey.pack_start(satir, False, False, 0)

        pad = Gtk.Grid(row_spacing=8, column_spacing=8, halign=Gtk.Align.CENTER)
        for (s, k), (yazi, cmd) in {(0, 1): ('▲', 'up'), (1, 0): ('◀', 'left'), (1, 2): ('▶', 'right'),
                                     (2, 1): ('▼', 'down')}.items():
            b = self.dugme(yazi, lambda c=cmd: self.komut(c), 'yon')
            b.set_size_request(68, 68)
            pad.attach(b, k, s, 1, 1)
        ok = self.dugme('OK', lambda: self.komut('ok'), 'ok')
        ok.set_size_request(68, 68)
        pad.attach(ok, 1, 1, 1, 1)
        dikey.pack_start(pad, False, False, 0)

        for sira in ([(t('↩ Geri', '↩ Back'), 'back'), (t('⌂ Ana ekran', '⌂ Home'), 'home'), (t('⏻ Güç', '⏻ Power'), 'power')],
                     [(t('🔉 Ses −', '🔉 Vol −'), 'vol-'), (t('🔇 Sessiz', '🔇 Mute'), 'mute'), (t('🔊 Ses +', '🔊 Vol +'), 'vol+')],
                     [(t('⏯ Oynat', '⏯ Play'), 'play'), (t('☰ Menü', '☰ Menu'), 'menu')]):
            h = Gtk.Box(spacing=8, homogeneous=True)
            for yazi, cmd in sira:
                h.pack_start(self.dugme(yazi, lambda c=cmd: self.komut(c), 'guc' if cmd == 'power' else None),
                             True, True, 0)
            dikey.pack_start(h, False, False, 0)

        ipucu = Gtk.Label(label=t('Klavye: oklar · Enter = OK · Backspace/Esc = Geri · H = Ana ekran · +/− = Ses · '
                                  'M = Sessiz · Boşluk = Oynat',
                                  'Keyboard: arrows · Enter = OK · Backspace/Esc = Back · H = Home · +/− = Volume · '
                                  'M = Mute · Space = Play'), xalign=0, wrap=True, max_width_chars=40)
        ipucu.get_style_context().add_class('ipucu')
        dikey.pack_start(ipucu, False, False, 0)

        acilir = Gtk.Expander(label=t('Ayarlar ve kayıt', 'Settings and log'))
        dikey.pack_start(acilir, True, True, 0)
        al = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        al.set_margin_top(8)
        acilir.add(al)
        form = Gtk.Grid(row_spacing=6, column_spacing=8)
        self.e_stick = Gtk.Entry(text=self.ayar.get('stick', ''), placeholder_text=t('boş: ilk eşleşen cihaz', 'empty: first device that pairs'),
                                 hexpand=True)
        self.e_profil = Gtk.Entry(text=self.ayar.get('profil', ''), placeholder_text=t('boş: gömülü profil', 'empty: built-in profile'),
                                  hexpand=True)
        sec = Gtk.Button(label='…')
        sec.connect('clicked', lambda *_: self.profil_sec())
        form.attach(Gtk.Label(label=t('Cihaz adresi', 'Box address'), xalign=0), 0, 0, 1, 1)
        form.attach(self.e_stick, 1, 0, 2, 1)
        form.attach(Gtk.Label(label=t('Kumanda profili', 'Remote profile'), xalign=0), 0, 1, 1, 1)
        form.attach(self.e_profil, 1, 1, 1, 1)
        form.attach(sec, 2, 1, 1, 1)
        al.pack_start(form, False, False, 0)
        for yazi, isle, ipucu_yazisi in (
                (t("Bluetooth'u normale döndür", 'Restore normal Bluetooth'), self.normale_don,
                 t("Klasik Bluetooth'u (kulaklık, hoparlör) yeniden açar; kumanda durur",
                   'Turns classic Bluetooth (headphones, speakers) back on; stops the remote')),
                (t('Başka cihaz eşleştir', 'Pair another device'), self.baska_cihaz,
                 t("Kayıtlı cihazı unutur; Bağlan'dan sonra ilk eşleşen cihaz kabul edilir",
                   'Forgets the saved box; the first device that pairs after Connect is accepted')),
                (t('Uygulama menüsüne ekle', 'Add to application menu'), self.menuye_ekle,
                 t('Bir dahaki sefere terminal gerekmeden menüden açılır', 'Next time open it from the menu'))):
            b = Gtk.Button(label=yazi, tooltip_text=ipucu_yazisi)
            b.connect('clicked', lambda _b, f=isle: f())
            al.pack_start(b, False, False, 0)
        kaydirma = Gtk.ScrolledWindow(min_content_height=150, vexpand=True)
        self.kayit = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                                  can_focus=False)
        kaydirma.add(self.kayit)
        al.pack_start(kaydirma, True, True, 0)

        self.w.show_all()

    def dugme(self, yazi, isle, sinif=None):
        b = self.Gtk.Button(label=yazi, can_focus=False)   # oklar pencereye gelsin
        if sinif:
            b.get_style_context().add_class(sinif)
        b.connect('clicked', lambda *_: isle())
        return b

    def profil_sec(self):
        Gtk = self.Gtk
        d = Gtk.FileChooserDialog(title=t('Kumanda profili', 'Remote profile') + ' (xiaomi-rc-profile.json)', parent=self.w,
                                  action=Gtk.FileChooserAction.OPEN)
        d.add_buttons(t('Vazgeç', 'Cancel'), Gtk.ResponseType.CANCEL, t('Seç', 'Select'), Gtk.ResponseType.OK)
        if d.run() == Gtk.ResponseType.OK:
            self.e_profil.set_text(d.get_filename() or '')
        d.destroy()

    def durum(self, baslik, renk, alt=''):
        self.baslik.set_text(baslik)
        self.nokta.set_markup(f'<span size="x-large" foreground="{renk}">●</span>')
        self.alt.set_text(alt)

    def yaz(self, satir):
        tampon = self.kayit.get_buffer()
        tampon.insert(tampon.get_end_iter(), satir + '\n')
        self.kayit.scroll_to_mark(tampon.get_insert(), 0, False, 0, 0)
        try:
            KAYIT_DOSYASI.parent.mkdir(parents=True, exist_ok=True)
            with KAYIT_DOSYASI.open('a') as f:
                f.write(time.strftime('%H:%M:%S ') + satir + '\n')
        except OSError:
            pass

    def soru(self, metin):
        Gtk = self.Gtk
        d = Gtk.MessageDialog(transient_for=self.w, modal=True, message_type=Gtk.MessageType.QUESTION,
                              buttons=Gtk.ButtonsType.YES_NO, text=metin)
        d.set_title(t('BT Kumanda', 'Mi Box Remote'))
        cevap = d.run() == Gtk.ResponseType.YES
        d.destroy()
        return cevap

    def hata(self, metin):
        Gtk = self.Gtk
        d = Gtk.MessageDialog(transient_for=self.w, modal=True, message_type=Gtk.MessageType.WARNING,
                              buttons=Gtk.ButtonsType.OK, text=metin)
        d.set_title(t('BT Kumanda', 'Mi Box Remote'))
        d.run()
        d.destroy()

    # ---------- klavye ----------
    def tus_basildi(self, _w, olay):
        if isinstance(self.w.get_focus(), self.Gtk.Entry):
            return False
        ad = self.Gdk.keyval_name(olay.keyval) or ''
        cmd = {'Up': 'up', 'Down': 'down', 'Left': 'left', 'Right': 'right', 'Return': 'ok', 'KP_Enter': 'ok',
               'BackSpace': 'back', 'Escape': 'back', 'h': 'home', 'H': 'home', 'plus': 'vol+', 'equal': 'vol+',
               'KP_Add': 'vol+', 'minus': 'vol-', 'KP_Subtract': 'vol-', 'm': 'mute', 'M': 'mute',
               'space': 'play', 'p': 'power', 'P': 'power'}.get(ad)
        if cmd:
            self.komut(cmd)
            return True
        return False

    # ---------- süreçler ----------
    def surec(self, komut, satir_isle, bitti):
        p = subprocess.Popen(komut, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, bufsize=1)

        # Çıktıyı ham okuyup satırlara biz bölüyoruz: readline() Python tamponunda kalan ikinci satırı, bir sonraki
        # veri gelene kadar bekletiyordu (ör. SESSIZ ile aynı anda gelen KOPTU 20 sn geç işleniyordu).
        fd = p.stdout.fileno()
        os.set_blocking(fd, False)
        tampon = bytearray()

        def okundu(_kaynak, kosul):
            try:
                parca = os.read(fd, 65536)
            except BlockingIOError:
                return True
            if parca:
                tampon.extend(parca)
                while b'\n' in tampon:
                    satir, _, kalan = bytes(tampon).partition(b'\n')
                    tampon[:] = kalan
                    satir_isle(satir.decode(errors='replace'))
                return True
            if tampon:
                satir_isle(bytes(tampon).decode(errors='replace'))
            p.wait()
            bitti(p.returncode)
            return False
        GLib.io_add_watch(fd, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP, okundu)
        return p

    @staticmethod
    def acik(p):
        return p is not None and p.poll() is None

    def calisiyor(self):
        return self.acik(self.sunucu)

    # ---------- bağlanma ----------
    def baglan(self):
        stick = self.e_stick.get_text().strip().upper()
        profil_yazi = self.e_profil.get_text().strip()
        profil = Path(os.path.expanduser(profil_yazi)) if profil_yazi else None
        if stick and not MAC.fullmatch(stick):
            return self.hata(t('Cihaz adresi geçersiz (örnek: B8:C6:AA:71:86:F1).', 'Invalid box address (example: B8:C6:AA:71:86:F1).'))
        if profil is not None and not profil.is_file():
            return self.hata(t('Kumanda profili bulunamadı', 'Remote profile not found') + f':\n{profil}\n\n'
                             + t('Boş bırakılırsa gömülü profil kullanılır.', 'Leave it empty to use the built-in profile.'))
        if self.acik(self.yardimci):
            return
        benim = self.sunucu.pid if self.calisiyor() else -1
        baska = [int(p) for p in subprocess.run(
            ['pgrep', '-f', r'bt-kumanda\.py sunucu|bt_sunucu\.py|xiaomi_rc\.py --target'],
            capture_output=True, text=True).stdout.split() if int(p) != benim]
        if baska:
            if not self.soru(t('Başka bir kumanda programı açık (ör. terminalden). İkisi çakışır. Onu kapatayım mı?',
                              'Another remote program is running (e.g. from a terminal). They conflict. Close it?')):
                return
            subprocess.run(['kill', '-INT', *map(str, baska)])
            time.sleep(2)
        self.ayar.update(stick=stick, profil=str(profil) if profil else '')
        ayar_yaz(self.ayar)

        # Eşleşme yayını (3 dk) yalnızca gerektiğinde: kayıtlı cihaz yok, Stick yeniden eşleşmeye takıldı ya da sunucu
        # zaten açıkken tekrar Bağlan'a basıldı. Normalde açmıyoruz: sunucu kapanınca açık kalan yayın Stick'i
        # sunucusuz bilgisayara bağlıyor, Stick de "kumandam bozuldu" deyip eşleştirme animasyonuna düşüyor.
        self.eslesme = not stick or self.yarim >= 1 or self.calisiyor()
        self.hazir_dosya.unlink(missing_ok=True)
        if self.calisiyor():
            self.hazir_dosya.touch()  # sunucu zaten açık; yalnızca eşleşme yayını aç
        self.durum(t('Hazırlanıyor…', 'Preparing…'), SARI, t('Yönetici şifresi sorulursa gir (Bluetooth ayarı ve eşleşme yayını için).',
                                                              'Enter your password if asked (to configure Bluetooth).'))
        self.yardimci = self.surec(['pkexec', sys.executable, BU_DOSYA, '--dil', DIL, 'hazirla', 'baglan', str(self.hazir_dosya)]
                                   + (['eslesme'] if self.eslesme else []), self.yardimci_satir, self.yardimci_bitti)

    def yardimci_satir(self, satir):
        self.yaz('[ayar] ' + satir)
        if satir.startswith('ADIM:'):
            self.mod_degisti = True
            if 'JustWorksRepairing' in satir:
                self.yeniden = True   # bluetoothd yeniden başladı: ATT kanalı yine ona geçti, sunucu da yenilenmeli
        elif satir.startswith('AYAR:'):
            if self.calisiyor() and self.yeniden:
                self.durdur()
            self.yeniden = False
            if not self.calisiyor():
                self.hazir_dosya.unlink(missing_ok=True)
                self.sunucu_baslat()
            if not self.eslesme and not self.bagli:
                self.durum(t('Cihaz bekleniyor', 'Waiting for the box'), SARI, t(
                    "Eşleşmiş cihaz açılınca birkaç saniye içinde kendisi bağlanır. Uzun sürerse Bağlan'a yeniden "
                    'bas (eşleşme yayını da açılır).',
                    'A paired box reconnects within a few seconds when it is on. If it takes long, click Connect '
                    'again (this also opens pairing).'))
        elif satir.startswith('YAYIN:') and not self.bagli:
            self.durum(t('Cihaz bekleniyor', 'Waiting for the box'), SARI, t(
                "Eşleşmiş cihaz birkaç saniye içinde bağlanır. İlk eşleşme için cihazda kumanda eşleştirme ekranı ya "
                'da Aksesuar ekle → Xiaomi RC (3 dk açık).',
                'A paired box connects within a few seconds. To pair: the remote pairing screen on the box, or '
                'Add accessory → Xiaomi RC (open for 3 min).'))

    def yardimci_bitti(self, kod):
        if kod in (126, 127):
            if not self.calisiyor():
                self.durum(t('İptal edildi', 'Cancelled'), GRI, t('Yönetici şifresi girilmedi.', 'The password was not entered.'))
        elif kod:
            if self.bagli:  # Stick zaten bağlı: yalnızca yeni eşleşme yayını açılamadı
                self.durum(t('Bağlı — tuşlar gidiyor', 'Connected — keys work'), YESIL, t(
                    'Uyarı: eşleşme yayını açılamadı (yeni cihaz eşleştirmek için gerekir). Ayrıntı "Ayarlar ve kayıt"ta.',
                    'Warning: pairing advertisement failed (needed to pair a new box). See "Settings and log".'))
            else:
                self.durum(t('Hata', 'Error'), KIRMIZI, t('Ayrıntı için "Ayarlar ve kayıt"a bak.', 'See "Settings and log" for details.'))

    def sunucu_baslat(self):
        self.sunucu = self.surec([sys.executable, '-u', BU_DOSYA, 'sunucu', '--hedef', self.ayar.get('stick', ''),
                                  '--profil', self.ayar.get('profil', '')], self.sunucu_satir, self.sunucu_bitti)
        self.b_durdur.set_sensitive(True)

    def sunucu_satir(self, satir):
        if satir.startswith(('GONDERILDI', 'IZ ')):
            return
        if satir.startswith('DURUM'):
            return self.baglanti_durumu(satir.split()[-1] == 'bagli')
        self.yaz(satir)
        if satir.startswith('HAZIR'):
            # Stick bluetoothd'ye (sunucumuz açılmadan) bağlı kalmışsa koparalım: yeniden bağlanınca bize gelir.
            stick = self.ayar.get('stick', '')
            bilgi = subprocess.run(['bluetoothctl', 'info', stick], capture_output=True,
                                   text=True).stdout if stick else ''
            if re.search(r'^\s*Connected: yes', bilgi, re.M):
                subprocess.run(['bluetoothctl', 'disconnect', stick], capture_output=True, timeout=10)
                self.yaz(t('Eski bağlantı koparıldı; cihaz yeniden bağlanacak.', 'Old link dropped; the box will reconnect.'))
            self.hazir_dosya.touch()
        elif satir.startswith('BAGLANIYOR'):
            if not self.bagli and self.yarim < 2:
                self.durum(t('Bağlanıyor…', 'Connecting…'), SARI, t('Cihaz bağlandı, şifreli bağlantı kuruluyor.', 'The box connected, setting up encryption.'))
        elif satir.startswith('BAGLANDI'):
            self.yarim = 0
            self.baglanti_durumu(True)
        elif satir.startswith('KOPTU'):
            # Bağlanıp hiç konuşmadan kopma: Stick büyük ihtimalle "baştan eşleşme" isteyip ilk paketi kaybetti
            # (Realtek çip bağlantıyla aynı anda gelen SMP paketini kaçırabiliyor).
            if not self.bagli:
                self.yarim += 1
            self.baglanti_durumu(False)
            if self.yarim >= 2:
                self.durum(t('Cihaz yeniden eşleşmek istiyor', 'The box wants to pair again'), SARI, t(
                    "Bağlan'a bas (eşleşme yayını açılır). Cihazda açık bir ayar ekranı varsa Geri ile çık. Olmazsa "
                    'Ayarlar → Uzaktan kumandalar ve aksesuarlar → Xiaomi RC → Unut, sonra Aksesuar ekle → Xiaomi '
                    'RC. (Kurulum ekranındaysa kumanda eşleştirme ekranında bekle.)',
                    'Click Connect (opens pairing). If a settings screen is open on the box, press Back there. '
                    'Otherwise Settings → Remotes & Accessories → Xiaomi RC → Unpair, then Add accessory → Xiaomi '
                    'RC. (In the setup wizard just wait on the remote pairing screen.)'))
        elif satir.startswith('ESLESME_MODU'):
            self.durum(t('Eşleşme modu', 'Pairing mode'), SARI, t(
                'Kayıtlı cihaz yok. Cihazda kurulum ekranındaki kumanda eşleştirme ya da Ayarlar → Uzaktan '
                'kumandalar ve aksesuarlar → Aksesuar ekle → Xiaomi RC. İlk eşleşen cihaz kaydedilir.',
                'No saved box. Use the remote pairing screen of the setup wizard, or Settings → Remotes & '
                'Accessories → Add accessory → Xiaomi RC. The first device that pairs is saved.'))
        elif satir.startswith('YENI_HEDEF'):
            adres = satir.split()[1]
            self.ayar['stick'] = adres
            ayar_yaz(self.ayar)
            self.e_stick.set_text(adres)
            ad = re.search(r'^\s*Alias: (.+)$', subprocess.run(['bluetoothctl', 'info', adres], capture_output=True,
                                                                 text=True).stdout, re.M)
            self.yaz(t('Yeni cihaz kaydedildi', 'New box saved') + f': {adres}' + (f' ({ad.group(1)})' if ad else ''))
        elif satir.startswith('BLUEZ_YENIDEN'):
            self.yenile_bekliyor = True
        elif satir.startswith('ESLESME_OK'):
            self.durum(t('Eşleşiyor…', 'Pairing…'), SARI, t('Cihaz kumandayı tanıyor.', 'The box is setting up the remote.'))
        elif satir.startswith('HATA') and not self.bagli:
            self.durum(t('Hata', 'Error'), KIRMIZI, satir[5:])

    def baglanti_durumu(self, bagli):
        if bagli and self.bagli:
            return
        self.bagli = bagli
        if bagli:
            self.durum(t('Bağlı — tuşlar gidiyor', 'Connected — keys work'), YESIL,
                       t('Pencere açıkken klavyedeki oklar da çalışır.', 'While this window is focused, your keyboard works too.'))
        else:
            self.durum(t('Cihaz bağlı değil', 'Box not connected'), SARI, t(
                "Cihaz kapalı ya da uykuda olabilir; açılınca kendisi bağlanır. Uzun sürerse Bağlan'a yeniden bas.",
                'The box may be off or asleep; it reconnects when it wakes up. If it takes long, click Connect again.'))

    def sunucu_bitti(self, _kod):
        self.bagli = False
        self.b_durdur.set_sensitive(False)
        self.yaz(t('Sunucu kapandı.', 'Server stopped.'))
        if self.yenile_bekliyor:
            # Uykudan uyanma: bluetoothd yeniden başladı; Durdur → Bağlan'ı kendimiz yapıyoruz (şifre bir kez sorulur).
            self.yenile_bekliyor = False
            self.durum(t('Bluetooth yeniden başladı', 'Bluetooth restarted'), SARI,
                       t('Toparlanıyor… Yönetici şifresi sorulursa gir.', 'Reconnecting… Enter your password if asked.'))
            GLib.timeout_add(3000, lambda: (self.baglan(), False)[1])
            return
        self.durum(t('Kapalı', 'Off'), GRI, t("Bağlan'a basınca yeniden başlar.", 'Click Connect to start again.'))

    def komut(self, cmd):
        if not self.calisiyor():
            self.durum(t('Kapalı', 'Off'), GRI, t("Önce Bağlan'a bas.", 'Click Connect first.'))
            return
        try:
            self.sunucu.stdin.write(cmd + '\n')
            self.sunucu.stdin.flush()
        except OSError:
            pass

    def durdur(self):
        if self.calisiyor():
            try:
                self.sunucu.stdin.write('quit\n')
                self.sunucu.stdin.flush()
                self.sunucu.wait(3)
            except (OSError, subprocess.TimeoutExpired):
                self.sunucu.terminate()
                try:
                    self.sunucu.wait(2)
                except subprocess.TimeoutExpired:
                    self.sunucu.kill()

    def baska_cihaz(self):
        if not self.soru(t("Kayıtlı cihaz unutulsun mu?\nSonra Bağlan'a bas; 3 dakika içinde ilk eşleşen cihaz yeni "
                           'cihaz olarak kaydedilir.',
                           'Forget the saved box?\nThen click Connect; the first device that pairs within 3 minutes '
                           'is saved as the new box.')):
            return
        self.durdur()
        eski = self.ayar.get('stick', '')
        if eski:  # açık kalan bağlantı yeni sunucuya geçmez; koparalım (eşleşme kaydı Stick'te ve bilgisayarda kalır)
            subprocess.run(['bluetoothctl', 'disconnect', eski], capture_output=True, timeout=10)
        self.ayar['stick'] = ''
        ayar_yaz(self.ayar)
        self.e_stick.set_text('')
        self.yaz(t('Kayıtlı cihaz unutuldu; eşleşme modu.', 'Saved box forgotten; pairing mode.'))
        self.durum(t('Eşleşme modu', 'Pairing mode'), SARI, t("Bağlan'a bas, sonra cihazda kumanda eşleştirmeyi başlat.",
                                                               'Click Connect, then start remote pairing on the box.'))

    def normale_don(self):
        # Önce sunucu kapanır (kendi D-Bus yayını da onunla kalkar), sonra yardımcı eşleşme yayınını kaldırıp çipi
        # kapatıp açar. Ters sıra kötüydü: çip açılınca bluetoothd sunucunun yayınını yeniden açtı, Stick bağlandı,
        # sonra sunucu kapandı → Stick sunucusuz kaldı ve eşleştirme animasyonuna düştü.
        self.durdur()
        sonuc = subprocess.run(['pkexec', sys.executable, BU_DOSYA, '--dil', DIL, 'hazirla', 'geri'], capture_output=True,
                               text=True)
        self.yaz('[ayar] ' + (sonuc.stdout or sonuc.stderr).strip())
        if sonuc.returncode == 0:
            self.mod_degisti = False
            self.durum(t('Bluetooth normal', 'Bluetooth normal'), GRI, t('Kulaklık vb. yeniden çalışır. Kumanda için tekrar Bağlan.',
                                                                     'Headphones etc. work again. Click Connect to use the remote.'))

    def menuye_ekle(self):
        try:
            menu_dosyasi_yaz()
            self.yaz(t('Uygulama menüsüne eklendi', 'Added to the application menu') + f': {MASAUSTU_DOSYASI}')
        except OSError as e:
            self.hata(t('Menüye eklenemedi', 'Could not add to the menu') + f': {e}')

    def kapaniyor(self, *_):
        if self.mod_degisti and self.soru(t("Bluetooth yalnızca BLE'de kaldı (kulaklık, hoparlör çalışmaz).\n"
                                            'Normale döndüreyim mi?',
                                            'Bluetooth is still LE-only (headphones and speakers do not work).\n'
                                            'Restore normal Bluetooth?')):
            self.normale_don()
        self.durdur()
        self.hazir_dosya.unlink(missing_ok=True)
        self.Gtk.main_quit()
        return False


# =====================================================================================================================
# EKSİK PAKET DENETİMİ ve GİRİŞ
# =====================================================================================================================
def menu_dosyasi_yaz():
    MASAUSTU_DOSYASI.parent.mkdir(parents=True, exist_ok=True)
    MASAUSTU_DOSYASI.write_text(
        '[Desktop Entry]\nType=Application\n'
        + t('Name=BT Kumanda\nComment=Mi Box / Mi TV Stick için Bluetooth kumanda\n',
            'Name=Mi Box Remote\nComment=Bluetooth remote for Xiaomi Mi Box / Mi TV Stick\n')
        + f'Exec={sys.executable} "{BU_DOSYA}"\nIcon=input-gaming\nTerminal=false\nCategories=Utility;\n')


def dagitim():
    try:
        bilgi = dict(l.split('=', 1) for l in Path('/etc/os-release').read_text().splitlines() if '=' in l)
    except OSError:
        return ''
    return (bilgi.get('ID', '') + ' ' + bilgi.get('ID_LIKE', '')).replace('"', '').lower()


def eksikler(pencere=True):
    import shutil
    eksik = []
    if dbus is None:
        eksik.append('dbus')
    if GLib is None:
        eksik += ['gi', 'gtk'] if pencere else ['gi']
    if pencere and not shutil.which('pkexec'):
        eksik.append('pkexec')
    if pencere and not shutil.which('bluetoothctl'):
        eksik.append('bluez')
    if pencere and GLib is not None:
        try:
            gi.require_version('Gtk', '3.0')
            from gi.repository import Gtk  # noqa: F401
        except (ValueError, ImportError):
            eksik.append('gtk')
    return eksik


def kurulum_komutu(eksik):
    d = dagitim()
    paketler = {
        'apt': {'dbus': 'python3-dbus', 'gi': 'python3-gi', 'gtk': 'gir1.2-gtk-3.0', 'pkexec': 'pkexec',
                'bluez': 'bluez'},
        'dnf': {'dbus': 'python3-dbus', 'gi': 'python3-gobject', 'gtk': 'gtk3', 'pkexec': 'polkit', 'bluez': 'bluez'},
        'pacman': {'dbus': 'python-dbus', 'gi': 'python-gobject', 'gtk': 'gtk3', 'pkexec': 'polkit',
                   'bluez': 'bluez bluez-utils'},
        'zypper': {'dbus': 'python3-dbus-python', 'gi': 'python3-gobject', 'gtk': 'typelib-1_0-Gtk-3_0',
                   'pkexec': 'polkit', 'bluez': 'bluez'},
    }
    if any(x in d for x in ('debian', 'ubuntu', 'mint', 'pop')):
        y, onek = 'apt', 'sudo apt install'
    elif any(x in d for x in ('fedora', 'rhel', 'centos')):
        y, onek = 'dnf', 'sudo dnf install'
    elif any(x in d for x in ('arch', 'manjaro', 'cachyos', 'endeavouros')):
        y, onek = 'pacman', 'sudo pacman -S'
    elif any(x in d for x in ('suse', 'opensuse')):
        y, onek = 'zypper', 'sudo zypper install'
    else:
        return None
    return onek + ' ' + ' '.join(paketler[y][e] for e in eksik)


def pencere_main():
    eksik = eksikler(pencere=True)
    if eksik:
        komut = kurulum_komutu(eksik)
        print(t('Eksik paket var: ', 'Missing packages: ') + ', '.join(eksik))
        print(t('Kurmak için:  ', 'To install:  ') + komut if komut else
              t('Dağıtımının paket yöneticisiyle python-dbus, python-gobject ve GTK 3 kur.',
                'Install python-dbus, python-gobject and GTK 3 with your package manager.'))
        return 1
    if os.geteuid() == 0:
        print(t('Pencereyi root olarak değil, kendi kullanıcınla çalıştır (şifre gerektiğinde sorulur).',
                'Run the window as your normal user, not root (the password is asked when needed).'))
        return 1
    from gi.repository import Gtk
    Pencere()
    Gtk.main()
    return 0


def main():
    global DIL
    arg = sys.argv[1:]
    if arg[:1] == ['--dil'] and len(arg) > 1:   # pkexec ortamı siler: dil parametreyle gelir
        DIL = 'tr' if arg[1] == 'tr' else 'en'
        arg = arg[2:]
    if arg[:1] == ['sunucu']:
        eksik = eksikler(pencere=False)
        if eksik:
            print('HATA ' + t('eksik paket: ', 'missing packages: ') + ', '.join(eksik), flush=True)
            return 1
        return sunucu_main(arg[1:])
    if arg[:1] == ['hazirla']:
        return hazirla_main(arg[1:])
    if arg[:1] == ['denetle']:        # kur.sh kullanır: eksikler ve kurulum komutu
        eksik = eksikler(pencere=True)
        print('EKSIK: ' + ' '.join(eksik))
        print('KOMUT: ' + (kurulum_komutu(eksik) or '') if eksik else 'KOMUT:')
        return 1 if eksik else 0
    if arg[:1] == ['menu']:
        menu_dosyasi_yaz()
        print(MASAUSTU_DOSYASI)
        return 0
    if arg[:1] in (['-h'], ['--help']):
        print(__doc__)
        return 0
    return pencere_main()


if __name__ == '__main__':
    sys.exit(main())
