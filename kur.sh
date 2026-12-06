#!/usr/bin/env bash
# BT Kumanda kurulumu (Linux). Tek satırla:
#   wget -qO- https://raw.githubusercontent.com/serif453/mi-box-mi-tv-stick-linux-remote/main/kur.sh | bash
# Kaldırmak için:
#   wget -qO- https://raw.githubusercontent.com/serif453/mi-box-mi-tv-stick-linux-remote/main/kur.sh | bash -s -- --kaldir
#
# Yaptıkları: bt-kumanda.py'yi ~/.local/share/tvkumanda/ altına indirir, eksik paketleri (onay sorarak) kurar,
# uygulama menüsüne ve ~/.local/bin/bt-kumanda komutuna ekler, programı açar. Sistem dosyalarına yalnızca paket
# yöneticisi dokunur (sudo); programın kendisi ilk Bağlan'da /etc/bluetooth/main.conf'a bir satır ekler (README).
# GPL-3.0. https://github.com/serif453/mi-box-mi-tv-stick-linux-remote
set -euo pipefail

ADRES="${TVK_KAYNAK:-https://raw.githubusercontent.com/serif453/mi-box-mi-tv-stick-linux-remote/main/bt-kumanda.py}"
KLASOR="$HOME/.local/share/tvkumanda"
PROGRAM="$KLASOR/bt-kumanda.py"
KOMUT="$HOME/.local/bin/bt-kumanda"
MENU="$HOME/.local/share/applications/bt-kumanda.desktop"

bilgi() { printf '\033[1;35m▸\033[0m %s\n' "$*"; }
hata() { printf '\033[1;31m✗ %s\033[0m\n' "$*" >&2; exit 1; }

# Betik "| bash" ile çalışınca standart giriş betiğin kendisidir; soruları ve paket yöneticisini terminalden besle.
TTY=/dev/tty
{ : < "$TTY"; } 2>/dev/null || TTY=/dev/null      # terminal yoksa (ör. otomatik çalıştırma)
sor() { local c; read -r -p "$1 [E/h] " c < "$TTY" || c=; [[ -z "$c" || "$c" =~ ^[EeYy] ]]; }

if [ "${1:-}" = "--kaldir" ]; then
  rm -f "$PROGRAM" "$KOMUT" "$MENU"
  rmdir "$KLASOR" 2>/dev/null || true
  bilgi "BT Kumanda kaldırıldı. (Ayarlar: ~/.config/tvkumanda, kayıt: ~/.cache/bt_kumanda.log — istersen sil.)"
  bilgi "Bluetooth yalnızca BLE'de kaldıysa: bilgisayarı yeniden başlatmak yeter."
  exit 0
fi

[ "$(id -u)" -ne 0 ] || hata "Bu betiği sudo olmadan, kendi kullanıcınla çalıştır (gerektiğinde şifre sorulur)."
command -v python3 >/dev/null || hata "python3 bulunamadı. Dağıtımının paket yöneticisiyle python3 kur, sonra tekrar dene."

bilgi "BT Kumanda indiriliyor…"
mkdir -p "$KLASOR"
GECICI="$(mktemp "$KLASOR/.indir.XXXXXX")"
trap 'rm -f "$GECICI"' EXIT
if [ -f "$ADRES" ]; then
  cp "$ADRES" "$GECICI"                                    # deneme: yerel dosya
elif command -v wget >/dev/null; then
  wget -qO "$GECICI" "$ADRES" || hata "İndirilemedi: $ADRES (internet bağlantısını kontrol et)"
elif command -v curl >/dev/null; then
  curl -fsSL -o "$GECICI" "$ADRES" || hata "İndirilemedi: $ADRES (internet bağlantısını kontrol et)"
else
  hata "Ne wget ne curl var; dosyayı tarayıcıyla indirip python3 ile çalıştır."
fi
head -1 "$GECICI" | grep -q python3 || hata "İnen dosya beklenen program değil."
mv "$GECICI" "$PROGRAM"
chmod +x "$PROGRAM"

if ! python3 "$PROGRAM" denetle >/tmp/tvk-denetle.$$ 2>&1; then
  EKSIK=$(sed -n 's/^EKSIK: //p' /tmp/tvk-denetle.$$)
  KUR=$(sed -n 's/^KOMUT: //p' /tmp/tvk-denetle.$$)
  rm -f /tmp/tvk-denetle.$$
  [ -n "$EKSIK" ] || hata "Program denetlenemedi (python3 $PROGRAM denetle ile bak)."
  bilgi "Eksik: $EKSIK"
  if [ -z "$KUR" ]; then
    hata "Dağıtımın tanınmadı. Paket yöneticisiyle python-dbus, python-gobject, GTK 3, polkit (pkexec) ve bluez kur."
  fi
  bilgi "Kurulacak:  $KUR"
  sor "Şimdi kurayım mı?" || hata "Kurulmadı. Elle kurup betiği tekrar çalıştırabilirsin."
  case "$KUR" in sudo\ apt\ *) sudo apt-get update < "$TTY" || true ;; esac
  # shellcheck disable=SC2086
  $KUR < "$TTY" || hata "Paketler kurulamadı."
  python3 "$PROGRAM" denetle >/dev/null 2>&1 || hata "Hâlâ eksik var: python3 $PROGRAM denetle"
else
  rm -f /tmp/tvk-denetle.$$
fi

mkdir -p "$(dirname "$KOMUT")"
printf '#!/bin/sh\nexec python3 "%s" "$@"\n' "$PROGRAM" > "$KOMUT"
chmod +x "$KOMUT"
python3 "$PROGRAM" menu >/dev/null
bilgi "Kuruldu. Uygulama menüsünde \"BT Kumanda\", terminalde: bt-kumanda"

if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && [ -z "${TVK_ACMA:-}" ]; then
  bilgi "Açılıyor…"
  setsid python3 "$PROGRAM" >/dev/null 2>&1 < /dev/null &
fi
