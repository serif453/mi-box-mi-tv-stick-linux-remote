# Mi Box / Mi TV Stick Linux Remote

**Use your Linux PC as a Bluetooth remote for a Xiaomi Mi Box or Mi TV Stick** — when the remote is lost or broken
and the box has no Wi-Fi, so phone apps and ADB cannot reach it.

The PC pretends to be the original "Xiaomi RC" Bluetooth remote. A box sitting on the **"pair your remote"** screen
of its setup wizard (the animation with two thumbs on the remote) finds it and pairs **without any confirmation**.
You can then finish the setup, connect it to Wi-Fi, and switch to a normal phone remote app.

> **Experimental.** Tested so far on one Xiaomi Mi TV Stick and one laptop (details below). Other Mi Box / Mi TV
> Stick models and other PCs are expected to work but not yet confirmed — [report your result](#report-your-result).
>
> Not affiliated with Xiaomi or Google. "Mi Box", "Mi TV Stick" and "Xiaomi" are used only to describe the
> devices this tool works with.
>
> The window is currently in **Turkish** (an English UI is planned). It is simple: the big purple button is
> **Bağlan** = *Connect*; the arrows, OK and *Geri* (= Back) work like a remote, and so do your keyboard's arrow keys.

## Install (one line)

Open a terminal and paste:

```bash
wget -qO- https://raw.githubusercontent.com/serif453/mi-box-mi-tv-stick-linux-remote/main/kur.sh | bash
```

The [installer](kur.sh) downloads the program to `~/.local/share/tvkumanda/`, installs missing packages (it asks
first, uses `sudo`), adds **BT Kumanda** to your application menu and a `bt-kumanda` command, and starts it.
To read the script before running it: `wget https://raw.githubusercontent.com/serif453/mi-box-mi-tv-stick-linux-remote/main/kur.sh`, then `bash kur.sh`.

Uninstall:

```bash
wget -qO- https://raw.githubusercontent.com/serif453/mi-box-mi-tv-stick-linux-remote/main/kur.sh | bash -s -- --kaldir
```

Or run it without installing: download [`bt-kumanda.py`](bt-kumanda.py) and `python3 bt-kumanda.py`.

### No Linux? Use an Ubuntu live USB (not tested yet)

1. Write [Ubuntu Desktop](https://ubuntu.com/download/desktop) to an empty USB stick (on Windows with
   [Rufus](https://rufus.ie)). Everything on the USB stick is erased.
2. Boot the PC from the USB stick (boot menu: F12 / F10 / Esc at power-on) and choose **Try Ubuntu**. Your
   installed system is not touched.
3. Open a terminal (Ctrl+Alt+T) and paste the install line above.
4. Click **Bağlan** (Connect). On a live USB there is no password; if asked, leave it empty and press Enter.

## Use

1. Put the TV box on its remote pairing screen:
   - **New / factory-reset box:** the setup wizard starts with it (the "press Home + Back" animation).
   - **Already set-up box:** Settings → Remotes & Accessories → Add accessory.
2. In the window click **Bağlan** (Connect) and enter your own password (needed to configure Bluetooth).
3. Within a few seconds the box pairs and the status turns green: **"Bağlı — tuşlar gidiyor"** (connected).
4. Use the on-screen buttons or your keyboard:

| Keyboard | Remote key |
|---|---|
| Arrow keys | D-pad |
| Enter | OK |
| Backspace / Esc | Back |
| H | Home |
| + / − | Volume |
| M | Mute |
| Space | Play / pause |
| P | Power |

- Typing text is not possible (the original remote has no keyboard). Enter the Wi-Fi password with the on-screen
  keyboard of the TV.
- The paired box is remembered; next time it reconnects by itself after **Bağlan**. To pair another box:
  *Ayarlar ve kayıt* (Settings) → **Başka cihaz eşleştir** (Pair another device).
- After the PC wakes from sleep the window reconnects by itself (asks for the password again).
- While running, Bluetooth is in **LE-only** mode (headphones and speakers do not work). When closing, the window
  offers to restore normal Bluetooth (*Normale döndür*).

### Troubleshooting

- **Status stays "Bağlanıyor…" or the box keeps showing the pairing animation:** click **Bağlan** again (it opens a
  fresh 3-minute pairing advertisement). If an Android settings screen is open on the box, press Back there.
- **"Eksik paket" (missing package):** the program prints the exact install command for your distribution.
- Log file for bug reports: `~/.cache/bt_kumanda.log`.

## Requirements

- Linux with BlueZ, `pkexec` (polkit) and a password dialog (standard on GNOME, KDE, Cinnamon, XFCE…)
- Python 3, python-gobject + GTK 3, python-dbus (usually preinstalled; the installer adds them if missing)
- A Bluetooth adapter that can act as a **BLE peripheral** (almost every laptop adapter since ~2015: Intel,
  Realtek, MediaTek)

## Tested devices

| TV box | PC | Bluetooth chip | System | Result | Date |
|---|---|---|---|---|---|
| Xiaomi Mi TV Stick (MiTVStick) | Lenovo ThinkPad E14 Gen 3 | Realtek RTL8822CE (BT 5.1, USB 0bda:c123) | CachyOS, KDE Plasma 6.8, kernel 7.3, BlueZ 5.88 | ✓ Factory-reset stick paired from the setup wizard on the **first try** (10 s after *Bağlan*); whole setup done with this tool. Survives PC reboot / sleep. | 2026-12-06 |

## Report your result

Tried it on another box (Mi TV Stick 4K, Mi Box S, Mi Box 4…) or another PC? Whether it worked or not, please
[open an issue](https://github.com/serif453/mi-box-mi-tv-stick-linux-remote/issues/new) with:

- TV box model (and Android version if you know it)
- PC model and distribution (e.g. Ubuntu 24.04)
- Bluetooth chip: output of `lsusb | grep -i bluetooth` or `lspci | grep -i network`
- What happened (paired? on which try? did the keys work?)
- The log `~/.cache/bt_kumanda.log` if you have it

Results are added to the table above.

## How it works

One Python file with three modes (the window starts the other two):

- **Window** (`python3 bt-kumanda.py`, GTK 3).
- **Server** (`bt-kumanda.py sunucu`, no root): a small **GATT/ATT server of its own** for BLE HID-over-GATT. It
  serves a built-in remote profile (battery, device information, one HID consumer-control input report: 3 × 16-bit
  usages, Report ID 1) and sends key presses as notifications (e.g. `0x43` = Menu Down, `0x41` = Menu Pick,
  `0x223` = AC Home, `0x224` = AC Back).
- **Helper** (`bt-kumanda.py hazirla …`, root via `pkexec`): talks to the kernel's Bluetooth management socket
  (mgmt) directly (no `btmgmt` needed).

Things that turned out to matter (details in the
[development notes](https://github.com/serif453/TvKumanda/blob/main/docs/notlar/bluetooth-kumanda.md), Turkish):

1. **Pairing advertisement like the real remote:** LE-only, the adapter's **public** address, *limited
   discoverable* flag, short name "MI RC", HID service UUID, appearance/class of a remote, scan response
   "Xiaomi RC". The box's pairing screen reacts to exactly this. The PC declares *NoInputNoOutput*, so pairing is
   "Just Works" with no confirmation on the box.
2. **BlueZ's own GATT server is not enough.** Android subscribes to the HID input report (writes the CCCD) only on
   the *first* pairing. On every later connection it just reads the CCCD and expects "notifications on". BlueZ keeps
   CCCD state only in memory, so after a reboot it answers "off" and the box ignores all key presses. This tool
   listens on the ATT fixed channel (L2CAP CID 4) *after* bluetoothd — the kernel hands the channel to the most
   recent listener — and serves the table itself, always reporting the CCCDs as enabled. Pairing, encryption and
   keys stay with bluetoothd.
3. **Ask for encryption on connect** (`BT_SECURITY` → SMP Security Request). The box waits for the peripheral to
   request it; otherwise it stays silent and later decides the bond is broken.
4. **`JustWorksRepairing = confirm`** is written once to `/etc/bluetooth/main.conf`, so that when the box wants to
   re-pair, bluetoothd asks the agent instead of silently refusing. The agent only accepts the saved box.
5. **USB autosuspend of the Bluetooth adapter is switched off while connecting.** With autosuspend on, the box's
   very first pairing packet sometimes reached the kernel *before* the "LE Connection Complete" event (different USB
   endpoints after wake-up) and was dropped (`ACL packet for unknown connection handle`); pairing then took several
   tries. With it off, pairing worked on the first try every time. It is restored when you return Bluetooth to normal.

**What it changes on your system:** one line in `/etc/bluetooth/main.conf` (`JustWorksRepairing = confirm`);
while running: LE-only mode and adapter USB autosuspend off (both restored by *Normale döndür*); files under
`~/.local/share/tvkumanda`, `~/.config/tvkumanda`, `~/.cache/bt_kumanda.log`, a menu entry and `~/.local/bin/bt-kumanda`.

## License

GPL-3.0. Started as part of [TV Kumanda](https://github.com/serif453/TvKumanda), an Android TV remote app.

---

# Türkçe

Kumandası kayıp ya da bozuk, Wi-Fi'a da bağlı olmayan bir **Xiaomi Mi Box / Mi TV Stick**'i Linux bilgisayardan
Bluetooth kumanda gibi yönetmek için. Bilgisayar gerçek "Xiaomi RC" kumandası gibi görünür; kumanda eşleştirme
ekranındaki cihaz onu kendisi bulup sormadan eşleşir. Kurulumu bitirip Wi-Fi'a bağladıktan sonra telefon uygulamasına
(ör. [TV Kumanda](https://github.com/serif453/TvKumanda)) geçebilirsin.

**Kurulum (tek satır):**

```bash
wget -qO- https://raw.githubusercontent.com/serif453/mi-box-mi-tv-stick-linux-remote/main/kur.sh | bash
```

Kaldırmak için sonuna `-s -- --kaldir` ekle. Windows'ta: Ubuntu canlı USB ile aç, terminalde aynı satırı yapıştır
(henüz denenmedi).

**Kullanım:** cihazı kumanda eşleştirme ekranına getir (fabrika ayarlarında kurulumun ilk ekranı; kurulu cihazda
Ayarlar → Uzaktan kumandalar ve aksesuarlar → Aksesuar ekle), pencerede **Bağlan**, kendi şifren. Birkaç saniyede
yeşil "Bağlı — tuşlar gidiyor". Tuşlar ekrandan ya da klavyeden (oklar, Enter = OK, Backspace = Geri, H = Ana ekran).
Takılırsa Bağlan'a tekrar bas. Çalışırken Bluetooth yalnızca BLE'de; kapatırken "normale döndür" der.

Denediysen sonucunu [issue](https://github.com/serif453/mi-box-mi-tv-stick-linux-remote/issues/new) olarak bildir:
cihaz modeli, bilgisayar, dağıtım, Bluetooth çipi (`lsusb | grep -i bluetooth`), ne oldu ve varsa
`~/.cache/bt_kumanda.log`. Ayrıntılı geliştirme notları:
[bluetooth-kumanda.md](https://github.com/serif453/TvKumanda/blob/main/docs/notlar/bluetooth-kumanda.md).
