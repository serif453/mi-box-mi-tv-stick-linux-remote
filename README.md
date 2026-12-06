# Mi Box / Mi TV Stick Linux Remote

**Lost the remote? No Wi-Fi? Use your Linux PC as the Bluetooth remote for a Xiaomi Mi Box or Mi TV Stick.**

The PC pretends to be the original "Xiaomi RC" remote. A box waiting on its *pair your remote* screen finds it and
pairs **without any confirmation** — then you can finish the setup, connect Wi-Fi and switch to a phone remote app.

<table>
<tr>
<td align="center" width="50%"><img src="docs/images/tv-pairing-screen.jpg" width="300" alt="TV showing the Mi box remote pairing screen"><br><sub>Box stuck on “pair your remote”, no remote at hand…</sub></td>
<td align="center" width="50%"><img src="docs/images/window-connected.png" width="240" alt="The program window, connected"><br><sub>…one click on your Linux PC, and you have a remote.</sub></td>
</tr>
</table>

![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue)
![Platform: Linux](https://img.shields.io/badge/platform-Linux-informational)
![Status: experimental](https://img.shields.io/badge/status-experimental-orange)

> Experimental — tested on one Mi TV Stick and one laptop so far ([tested devices](#tested-devices)).
> Not affiliated with Xiaomi or Google. *Türkçe açıklama [aşağıda](#türkçe).*

## Quick start

### 1. Install — one line in a terminal

```bash
wget -qO- https://raw.githubusercontent.com/serif453/mi-box-mi-tv-stick-linux-remote/main/kur.sh | bash
```

<img src="docs/images/install-terminal.png" width="600" alt="Terminal output of the installer">

The installer adds missing packages if needed (it asks first), puts **Mi Box Remote** in your application menu and
starts it. No Linux installed? See **No Linux? Use an Ubuntu live USB** under [Good to know](#good-to-know).

### 2. Put the box on its remote pairing screen

- **New or factory-reset box:** the setup wizard starts with this screen (the remote with two thumbs).
- **Already set-up box:** Settings → Remotes & Accessories → **Add accessory**.

<img src="docs/images/tv-pairing-screen.jpg" width="300" alt="Remote pairing screen on the TV">

### 3. Click **Connect**

Enter your own password when asked (it is needed to configure Bluetooth). The status turns yellow while the box is
found and pairs:

<img src="docs/images/window-pairing.png" width="260" alt="Window in pairing mode">

### 4. Done — it turns green

<img src="docs/images/window-connected.png" width="260" alt="Window connected">

Use the buttons, or your keyboard while the window is focused:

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

Typing text is not possible (the original remote has no keyboard either) — enter the Wi-Fi password with the TV's
on-screen keyboard. Once the box is on Wi-Fi, any phone remote app can take over.

## Good to know

- **The paired box is remembered.** Next time click **Connect** and it reconnects by itself within seconds — also
  after a PC reboot or sleep.
- **While running, Bluetooth is LE-only** (headphones and speakers do not work). Closing the window offers to restore
  normal Bluetooth.
- **The window follows your system language** (English, or Turkish on a Turkish system). Force one with
  `BTK_LANG=en bt-kumanda` or `BTK_LANG=tr`.
- **Uninstall:** `wget -qO- https://raw.githubusercontent.com/serif453/mi-box-mi-tv-stick-linux-remote/main/kur.sh | bash -s -- --uninstall`
- **Run without installing:** download [`bt-kumanda.py`](bt-kumanda.py) and run `python3 bt-kumanda.py`.

<details>
<summary><b>No Linux? Use an Ubuntu live USB</b> (not tested yet)</summary>

1. Write [Ubuntu Desktop](https://ubuntu.com/download/desktop) to an empty USB stick (on Windows with
   [Rufus](https://rufus.ie)). Everything on the USB stick is erased.
2. Boot the PC from the USB stick (boot menu: F12 / F10 / Esc at power-on) and choose **Try Ubuntu**. Your
   installed system is not touched.
3. Open a terminal (Ctrl+Alt+T) and paste the install line from step 1.
4. Click **Connect**. On a live USB there is no password; if asked, leave it empty and press Enter.
5. When the box is set up and on Wi-Fi, shut down and remove the USB stick. Nothing is kept — and nothing needs to be.

</details>

<details>
<summary><b>Troubleshooting</b></summary>

- **Status stays "Connecting…" or the box keeps showing the pairing animation:** click **Connect** again (it opens a
  fresh 3-minute pairing advertisement). If an Android settings screen is open on the box, press Back there.
- **"Missing packages":** the program prints the exact install command for your distribution.
- **Pair a different box:** *Settings and log* → **Pair another device**, then **Connect**.
- **Bluetooth headphones stopped working:** *Settings and log* → **Restore normal Bluetooth** (or just reboot).
- Log file for bug reports: `~/.cache/bt_kumanda.log`

<img src="docs/images/window-settings.png" width="260" alt="Settings and log section">

</details>

<details>
<summary><b>Requirements</b></summary>

- Linux with BlueZ, `pkexec` (polkit) and a password dialog (standard on GNOME, KDE, Cinnamon, XFCE…)
- Python 3, python-gobject + GTK 3, python-dbus (usually preinstalled; the installer adds them if missing —
  Debian/Ubuntu/Mint, Fedora, Arch/Manjaro/CachyOS and openSUSE are recognised)
- A Bluetooth adapter that can act as a **BLE peripheral** (almost every laptop adapter since ~2015: Intel,
  Realtek, MediaTek)

</details>

<details>
<summary><b>What it changes on your system</b></summary>

- One line in `/etc/bluetooth/main.conf`: `JustWorksRepairing = confirm` (lets the box re-pair if it ever wants to;
  only the saved box is accepted).
- While running: Bluetooth in LE-only mode and the adapter's USB power saving off — both restored by
  **Restore normal Bluetooth**.
- Files: `~/.local/share/tvkumanda/`, `~/.config/tvkumanda/`, `~/.cache/bt_kumanda.log`, a menu entry and
  `~/.local/bin/bt-kumanda`.

</details>

## FAQ

**Does it work with Mi Box S, Mi Box 4 or Mi TV Stick 4K?**
Probably — they use the same "Xiaomi RC" remote family — but only the Mi TV Stick is confirmed so far.
[Report your result](#report-your-result).

**Does it work on Windows or macOS?**
No — it needs Linux's Bluetooth stack. A Ubuntu live USB works without installing anything (see above).

**Why not just use a phone app?**
Phone remote apps need the box on Wi-Fi. Phones can pretend to be a Bluetooth keyboard, but Android does not let an
app present itself like the original remote, so a box on its pairing screen ignores the phone or asks for a
confirmation you cannot give without a remote.

**Is it safe?**
It is open source (GPL-3.0). It only accepts pairing from the first box (or the saved box), and every change it makes
is listed above and undone by *Restore normal Bluetooth* or a reboot.

## Tested devices

| TV box | PC | Bluetooth chip | System | Result | Date |
|---|---|---|---|---|---|
| Xiaomi Mi TV Stick (MiTVStick) | Lenovo ThinkPad E14 Gen 3 | Realtek RTL8822CE (BT 5.1, USB 0bda:c123) | CachyOS, KDE Plasma 6.8, kernel 7.3, BlueZ 5.88 | ✓ Factory-reset stick paired from the setup wizard on the **first try** (10 s after *Connect*); whole setup done with this tool. Survives PC reboot and sleep. | 2026-12-06 |

## Report your result

Tried it on another box or another PC? Whether it worked or not, please
[open an issue](https://github.com/serif453/mi-box-mi-tv-stick-linux-remote/issues/new) with:

- TV box model (and Android version if you know it)
- PC model and distribution (e.g. Ubuntu 24.04)
- Bluetooth chip: output of `lsusb | grep -i bluetooth` or `lspci | grep -i network`
- What happened (paired? on which try? did the keys work?)
- The log `~/.cache/bt_kumanda.log` if you have it

Results are added to the table above.

<details>
<summary><b>How it works</b> (technical)</summary>

One Python file with three modes (the window starts the other two):

- **Window** (`python3 bt-kumanda.py`, GTK 3, English / Turkish).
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
4. **`JustWorksRepairing = confirm`** so that when the box wants to re-pair, bluetoothd asks the agent instead of
   silently refusing. The agent only accepts the saved box.
5. **USB autosuspend of the Bluetooth adapter is switched off while connecting.** With autosuspend on, the box's
   very first pairing packet sometimes reached the kernel *before* the "LE Connection Complete" event (different USB
   endpoints after wake-up) and was dropped (`ACL packet for unknown connection handle`); pairing then took several
   tries. With it off, pairing worked on the first try every time.

</details>

## License

GPL-3.0. Started as part of [TV Kumanda](https://github.com/serif453/TvKumanda), an Android TV remote app.

---

# Türkçe

Kumandası kayıp ya da bozuk, Wi-Fi'a da bağlı olmayan bir **Xiaomi Mi Box / Mi TV Stick**'i Linux bilgisayardan
Bluetooth kumanda gibi yönetmek için. Bilgisayar gerçek "Xiaomi RC" kumandası gibi görünür; kumanda eşleştirme
ekranındaki cihaz onu kendisi bulup sormadan eşleşir. Kurulumu bitirip Wi-Fi'a bağladıktan sonra telefon uygulamasına
(ör. [TV Kumanda](https://github.com/serif453/TvKumanda)) geçebilirsin. Pencere Türkçe sistemde Türkçe açılır.

1. **Kur** (terminale tek satır):
   ```bash
   wget -qO- https://raw.githubusercontent.com/serif453/mi-box-mi-tv-stick-linux-remote/main/kur.sh | bash
   ```
2. **Cihazı kumanda eşleştirme ekranına getir:** fabrika ayarlarında kurulumun ilk ekranı; kurulu cihazda Ayarlar →
   Uzaktan kumandalar ve aksesuarlar → Aksesuar ekle.
3. **Bağlan**'a bas, kendi şifreni gir.
4. Birkaç saniyede yeşil **"Bağlı — tuşlar gidiyor"**. Tuşlar ekrandan ya da klavyeden (oklar, Enter = OK,
   Backspace = Geri, H = Ana ekran).

Takılırsa Bağlan'a tekrar bas. Çalışırken Bluetooth yalnızca BLE'de; kapatırken "normale döndür" der. Kaldırmak için
kurulum satırının sonuna `-s -- --kaldir` ekle. Windows'ta: Ubuntu canlı USB ile aç, terminalde aynı satırı yapıştır
(henüz denenmedi).

Denediysen sonucunu [issue](https://github.com/serif453/mi-box-mi-tv-stick-linux-remote/issues/new) olarak bildir:
cihaz modeli, bilgisayar, dağıtım, Bluetooth çipi (`lsusb | grep -i bluetooth`), ne oldu ve varsa
`~/.cache/bt_kumanda.log`. Ayrıntılı geliştirme notları:
[bluetooth-kumanda.md](https://github.com/serif453/TvKumanda/blob/main/docs/notlar/bluetooth-kumanda.md).
