#!/usr/bin/env bash
# Mi Box / Mi TV Stick Linux Remote — installer / kurulum
#   Install:   wget -qO- https://raw.githubusercontent.com/serif453/mi-box-mi-tv-stick-linux-remote/main/kur.sh | bash
#   Uninstall: wget -qO- https://raw.githubusercontent.com/serif453/mi-box-mi-tv-stick-linux-remote/main/kur.sh | bash -s -- --kaldir
#
# Downloads bt-kumanda.py to ~/.local/share/tvkumanda/, installs missing packages (asks first, uses sudo), adds an
# application-menu entry and ~/.local/bin/bt-kumanda, starts the program. Only the package manager touches system
# files; the program itself adds one line to /etc/bluetooth/main.conf on first Connect (see README).
# GPL-3.0. https://github.com/serif453/mi-box-mi-tv-stick-linux-remote
set -euo pipefail

ADRES="${TVK_KAYNAK:-https://raw.githubusercontent.com/serif453/mi-box-mi-tv-stick-linux-remote/main/bt-kumanda.py}"
KLASOR="$HOME/.local/share/tvkumanda"
PROGRAM="$KLASOR/bt-kumanda.py"
KOMUT="$HOME/.local/bin/bt-kumanda"
MENU="$HOME/.local/share/applications/bt-kumanda.desktop"

# Dil / language: BTK_LANG, else system locale (Turkish → tr, everything else → en)
DIL_KAYNAK="${BTK_LANG:-${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}}"
case "$DIL_KAYNAK" in tr*|TR*) DIL=tr ;; *) DIL=en ;; esac
T() { if [ "$DIL" = tr ]; then printf '%s' "$1"; else printf '%s' "$2"; fi; }

bilgi() { printf '\033[1;35m▸\033[0m %s\n' "$*"; }
hata() { printf '\033[1;31m✗ %s\033[0m\n' "$*" >&2; exit 1; }

# With "| bash" stdin is the script itself: read answers and feed the package manager from the terminal.
TTY=/dev/tty
{ : < "$TTY"; } 2>/dev/null || TTY=/dev/null
sor() { local c; read -r -p "$1 $(T '[E/h]' '[Y/n]') " c < "$TTY" || c=; [[ -z "$c" || "$c" =~ ^[EeYy] ]]; }

if [ "${1:-}" = "--kaldir" ] || [ "${1:-}" = "--uninstall" ]; then
  rm -f "$PROGRAM" "$KOMUT" "$MENU"
  rmdir "$KLASOR" 2>/dev/null || true
  bilgi "$(T 'Kaldırıldı. (Ayarlar: ~/.config/tvkumanda, kayıt: ~/.cache/bt_kumanda.log — istersen sil.)' \
             'Uninstalled. (Settings: ~/.config/tvkumanda, log: ~/.cache/bt_kumanda.log — delete them if you like.)')"
  bilgi "$(T "Bluetooth yalnızca BLE'de kaldıysa: bilgisayarı yeniden başlatmak yeter." \
             'If Bluetooth was left in LE-only mode: a reboot restores it.')"
  exit 0
fi

[ "$(id -u)" -ne 0 ] || hata "$(T 'Bu betiği sudo olmadan, kendi kullanıcınla çalıştır (gerektiğinde şifre sorulur).' \
                                 'Run this as your normal user, without sudo (the password is asked when needed).')"
command -v python3 >/dev/null || hata "$(T 'python3 bulunamadı. Paket yöneticisiyle python3 kur, sonra tekrar dene.' \
                                           'python3 not found. Install python3 with your package manager and try again.')"

bilgi "$(T 'İndiriliyor…' 'Downloading…')"
mkdir -p "$KLASOR"
GECICI="$(mktemp "$KLASOR/.indir.XXXXXX")"
trap 'rm -f "$GECICI"' EXIT
INMEDI="$(T 'İndirilemedi' 'Download failed'): $ADRES ($(T 'internet bağlantısını kontrol et' 'check your internet connection'))"
if [ -f "$ADRES" ]; then
  cp "$ADRES" "$GECICI"                                    # test: local file
elif command -v wget >/dev/null; then
  wget -qO "$GECICI" "$ADRES" || hata "$INMEDI"
elif command -v curl >/dev/null; then
  curl -fsSL -o "$GECICI" "$ADRES" || hata "$INMEDI"
else
  hata "$(T 'Ne wget ne curl var; dosyayı tarayıcıyla indirip python3 ile çalıştır.' \
            'Neither wget nor curl found; download the file with a browser and run it with python3.')"
fi
head -1 "$GECICI" | grep -q python3 || hata "$(T 'İnen dosya beklenen program değil.' 'The downloaded file is not the expected program.')"
mv "$GECICI" "$PROGRAM"
chmod +x "$PROGRAM"

if ! python3 "$PROGRAM" denetle >/tmp/tvk-denetle.$$ 2>&1; then
  EKSIK=$(sed -n 's/^EKSIK: //p' /tmp/tvk-denetle.$$)
  KUR=$(sed -n 's/^KOMUT: //p' /tmp/tvk-denetle.$$)
  rm -f /tmp/tvk-denetle.$$
  [ -n "$EKSIK" ] || hata "$(T 'Program denetlenemedi' 'Could not check the program') (python3 $PROGRAM denetle)"
  bilgi "$(T 'Eksik' 'Missing'): $EKSIK"
  if [ -z "$KUR" ]; then
    hata "$(T 'Dağıtımın tanınmadı. Paket yöneticisiyle python-dbus, python-gobject, GTK 3, polkit (pkexec) ve bluez kur.' \
              'Unknown distribution. Install python-dbus, python-gobject, GTK 3, polkit (pkexec) and bluez with your package manager.')"
  fi
  bilgi "$(T 'Kurulacak' 'Will install'):  $KUR"
  sor "$(T 'Şimdi kurayım mı?' 'Install now?')" || hata "$(T 'Kurulmadı. Elle kurup betiği tekrar çalıştırabilirsin.' \
                                                             'Not installed. Install them yourself and run this again.')"
  case "$KUR" in sudo\ apt\ *) sudo apt-get update < "$TTY" || true ;; esac
  # shellcheck disable=SC2086
  $KUR < "$TTY" || hata "$(T 'Paketler kurulamadı.' 'Package installation failed.')"
  python3 "$PROGRAM" denetle >/dev/null 2>&1 || hata "$(T 'Hâlâ eksik var' 'Still missing'): python3 $PROGRAM denetle"
else
  rm -f /tmp/tvk-denetle.$$
fi

mkdir -p "$(dirname "$KOMUT")"
printf '#!/bin/sh\nexec python3 "%s" "$@"\n' "$PROGRAM" > "$KOMUT"
chmod +x "$KOMUT"
BTK_LANG="$DIL" python3 "$PROGRAM" menu >/dev/null
bilgi "$(T 'Kuruldu. Uygulama menüsünde "BT Kumanda", terminalde: bt-kumanda' \
           'Installed. Application menu: "Mi Box Remote", terminal: bt-kumanda')"

if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && [ -z "${TVK_ACMA:-}" ]; then
  bilgi "$(T 'Açılıyor…' 'Starting…')"
  setsid python3 "$PROGRAM" >/dev/null 2>&1 < /dev/null &
fi
