# PC Pocket

Control your Windows 11 PC from your phone, on the home Wi-Fi or through
Tailscale. The PC runs one small agent with a tray icon. The phone opens one web
page that you can add to the home screen.

No cloud service. No router ports. No phone app store build.

## What you need

- Windows 11 PC with Python 3.11 or newer.
- A phone with a current browser (Chrome or Safari), on the same Wi-Fi as the PC.
- A Tailscale account, with the Tailscale app on the PC and on the phone, for
  access from outside the house. You do not need Tailscale on the home Wi-Fi.

## Setup

1. Install Tailscale on the PC and on the phone. Sign in to the same account on
   both, and turn Tailscale on.
2. Install Python on the PC from python.org. Tick **Add python.exe to PATH**.
3. Copy this folder to the PC, for example `C:\PC-Pocket`.
4. Open **PowerShell as Administrator** in that folder.
5. Run:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install.ps1
   ```
   The script makes `.venv`, installs the packages, makes a token, draws the
   home screen icons (`agent/make_icons.py`), adds two
   firewall rules (Tailscale addresses and the private home network), and adds a
   scheduled task that starts the agent at login with no window. The default mode
   is `both`, so the PC is reachable on the home Wi-Fi and on Tailscale.
   The icons are made on install and are not stored in this repository; the page
   and the manifest also use `agent/static/icon.svg`.
6. The script prints a **QR code**, the URL and the token. You can show the QR
   code again from the tray icon: **Show QR code**.
7. On the phone, scan the QR code with the camera. It opens the page with the
   token filled in. If you are not at home, turn Tailscale on and use
   **Copy address** from the tray menu instead.
8. Add the page to the home screen:
   - Chrome on Android: menu (three dots) → **Add to Home screen** → **Install**.
   - Safari on iPhone: Share → **Add to Home Screen**.
   The page then opens full screen, like an app. It works in portrait and in
   landscape.

The script picks the addresses from `data/config.json`:

| `bind` | The PC listens on |
| --- | --- |
| `tailscale` (default) | The Tailscale address and `127.0.0.1` |
| `lan` | The home network (Wi-Fi or Ethernet) address and `127.0.0.1` |
| `both` | The home network address, the Tailscale address and `127.0.0.1` |

`install.ps1` writes `both`. To change it, edit `data/config.json` and pick
**Restart** in the tray menu, or run `install.ps1 -Mode lan` (or `tailscale`, or
`both`) again. The agent always refuses `0.0.0.0`.

If no suitable address exists, the agent listens on `127.0.0.1` only and says so
in the log. Start Tailscale or connect the network cable, then restart it.

## Use it on the home Wi-Fi (no Tailscale)

You do not need Tailscale at home. The phone finds the PC on the same Wi-Fi and
the QR code opens the page in one step.

1. Turn on Wi-Fi on the phone and connect it to the same network as the PC. A
   guest Wi-Fi does not work: guest networks often block phones from reaching
   other devices.
2. Right-click the PC Pocket tray icon and pick **Show QR code**. A small window
   shows a QR code, the Wi-Fi URL and the token.
3. Point the phone camera at the QR code and tap the link. The page opens and
   logs in by itself. You can also type the URL from the window.
4. Add the page to the home screen so it opens like an app.

If the address changes (for example the router gives the PC a new IP), open the
PC Pocket app on the phone. It tries the addresses it used before, then
`pc-pocket.local` and `<pc-name>.local`. If it still cannot find the PC, use
**Find my PC** and type the address from the QR window.

Tailscale is still the way to reach the PC from outside the house, or on mobile
data. Keep it installed and signed in for that.

**Optional: true full-screen install in Chrome.** Chrome needs an HTTPS page for
its **Install** option. Tailscale can serve the agent over HTTPS without opening
any port:

```powershell
tailscale serve --bg 8765
```

Tailscale prints an `https://<pc>.<your-tailnet>.ts.net` address. Open that on the
phone and use **Install**. The agent can then bind to `127.0.0.1`. Safari adds the
page to the home screen over plain `http://` too.

## The tray icon

Right-click the tray icon for:

| Item | What it does |
| --- | --- |
| Open in browser | Opens the phone page on the PC, to check that it works. |
| Copy address | Copies the phone URL, with the token, to the clipboard. |
| Copy token | Copies only the token. |
| Show QR code | Opens a small window with a QR code of the Wi-Fi URL and the token. Scan it with the phone camera. |
| Restart | Starts a fresh agent process. |
| Quit | Stops the agent. The scheduled task starts it again at next login. |

Double-click the tray icon to do the same as **Open in browser**.

## What you can do from the phone

| Control | What it does |
| --- | --- |
| Screen area | Live view of the main screen, about 12 frames per second. A white ring shows the PC cursor. |
| Trackpad (drag) | Moves the mouse. |
| Trackpad (tap) | Left click at the current cursor position. |
| Left click / Right click / Double click | Clicks without moving the mouse. |
| Scroll ↑ / Scroll ↓ | Scrolls the wheel. |
| Keyboard | Opens a text box. **Send text** types the text on the PC. **Enter** presses Enter. The key grid sends Esc, Tab, Backspace, Delete, arrows, Ctrl+C, Ctrl+V, Ctrl+Z, Ctrl+S, Alt+Tab, Win+D, Alt+F4 and Space. |
| Shortcuts | Named buttons that start a program or open a URL. **+ Add** and **Edit** change the list from the phone. |
| Apps | Installed apps found in the Start Menu and the uninstall registry. Type to search. Tap to open. A green dot means the app is running. |
| Sites | Saved web pages. **Open** opens one in the PC's default browser. **+ Add** saves one. |
| Power | Lock screen, Sleep, Restart. All three are off by default. |
| Settings | Screen quality (30–90) and size (25–100%). Lower values use less mobile data. **Save screen settings** applies at once. |
| Stop control | Blocks mouse and keyboard input from the phone. Tap again to allow it. The PC keeps showing the screen. |
| Status bar | Connection state, frames per second, and the PC name. |
| Find my PC | Shown when the page cannot reach the saved address. It tries the saved addresses, `pc-pocket.local` and `<pc-name>.local`, and lets you type an address. |

## Security

- **Token.** `install.ps1` makes a random token and writes `data/token.txt`. The
  agent compares every request with `secrets.compare_digest`. The token is
  accepted in the `Authorization: Bearer` header, or as `?token=` for the screen
  stream and app icons, because a browser image or websocket cannot set a header.
- **Bind address.** The agent binds to the addresses of the mode in
  `data/config.json`: the home network address and/or the Tailscale address
  (100.x.y.z), plus `127.0.0.1`. It refuses `0.0.0.0` with an error, so it cannot
  be open to every network by accident.
- **Firewall.** Two rules, both for TCP port 8765 and only for the venv
  `pythonw.exe`:
  - **PC Pocket Tailscale (8765)** allows `100.64.0.0/10`, the Tailscale range.
  - **PC Pocket LAN (8765)** allows the local subnet and only on the **Private**
    network profile. Windows treats home Wi-Fi as Private. On a Public network
    the rule does nothing.
- **Discovery.** The agent advertises `_pcpocket._tcp.local.` with mDNS, with TXT
  records for name, version and port. The token is not in the record. mDNS only
  reaches the local network.
- **Cross-origin API.** The finder must reach the PC at another address, so the
  API sends CORS headers that allow any origin. The token still protects every
  endpoint except `/api/ping`, which only returns the app name, PC name, version
  and port.
- **No cloud, no port forwarding.** On the home Wi-Fi the traffic stays in your
  network. Outside the house it goes through the Tailscale tunnel. Nothing is
  sent to a server on the internet.
- **Phone storage.** The page keeps the token in `localStorage`. The tray link
  puts the token in the URL once; the page moves it to `localStorage` and removes
  it from the address bar.
- **Stop control.** Blocks every mouse and keyboard request until you turn it back
  on. The PC screen keeps streaming.
- **Power flags.** Lock, sleep and restart return 403 until you set
  `allow_screen_lock`, `allow_sleep` or `allow_restart` to `true` in
  `data/settings.json`.
- **Who can connect.** Anyone who has the token and can reach the PC can control
  it: people on your tailnet, and people on your home Wi-Fi. Keep the link
  private. Use Tailscale ACLs if the tailnet has other people in it. Do not use a
  shared or public Wi-Fi with LAN mode.

## Files in `data/`

| File | Purpose |
| --- | --- |
| `token.txt` | The bearer token. Delete it and restart to make a new one. |
| `config.json` | Bind mode (`tailscale`, `lan` or `both`) and port, written by `install.ps1`. |
| `settings.json` | Screen quality and size, control stop switch, power flags. |
| `shortcuts.json` | Named shortcuts. You can edit this file by hand too. |
| `sites.json` | Saved web pages. |
| `apps_cache.json` | Cached app list, rebuilt every six hours or with **Refresh**. |
| `icons/` | Cached app icons. |

Environment variables `PC_POCKET_BIND`, `PC_POCKET_HOST`, `PC_POCKET_PORT`,
`PC_POCKET_TOKEN`, `PC_POCKET_NAME` and `PC_POCKET_DATA` override the files.
`PC_POCKET_HOST` sets one exact address and skips the mode.

## Troubleshooting

**The phone cannot connect.**
1. Check that Tailscale is on, on the phone and on the PC. Both must be signed in
   to the same account.
2. Look at the tray icon. If there is no icon, start the agent with
   `PC-Pocket.vbs`, or check the task named **PC Pocket** in Task Scheduler.
3. On the PC, run `tailscale ip -4`. Turn Tailscale on for the phone too, if you
   are outside the house.
4. In the phone browser, open the address from **Copy address** by hand.
5. Check the firewall rule **PC Pocket Tailscale (8765)** in Windows Defender
   Firewall. It must allow the venv `pythonw.exe` on port 8765 from
   `100.64.0.0/10`.
6. Check that no other program uses port 8765. Change `-Port` when you run
   `install.ps1` to use a different one.

**The phone finds no PC on the Wi-Fi.**
- Check that the phone and the PC are on the same Wi-Fi, not on a guest network
  or a mobile hotspot. Many guest networks block devices from seeing each other.
  Some routers call this **client isolation** or **AP isolation**; turn it off for
  your own network.
- Check `data/config.json`. `bind` must be `lan` or `both`. Then pick **Restart**
  in the tray menu.
- Right-click the tray icon → **Show QR code** and scan it again. This always uses
  the current Wi-Fi address of the PC.
- Check the firewall rule **PC Pocket LAN (8765)**. It must be enabled, on port
  8765, for `LocalSubnet`, and Windows must see the Wi-Fi as a **Private**
  network. If Windows asks about the network, choose **Private**.
- Open **Find my PC** in the page and type the address from the QR window, for
  example `192.168.1.20`. If that works, the name lookup (`.local`) is blocked by
  the router.
- Some routers block mDNS between devices. That does not stop the QR code or a
  typed IP address.

**It works on Wi-Fi but not on mobile data.**
- Mobile data needs Tailscale. Turn Tailscale on, on the phone and on the PC.
- The home Wi-Fi address (`192.168.x.x`) only works inside the house. Use the
  Tailscale address from **Copy address**.
- The mode must be `both` or `tailscale` in `data/config.json`. The firewall rule
  **PC Pocket Tailscale (8765)** must be enabled.
- **Find my PC** tries the saved addresses first, so the phone remembers the
  Tailscale address after one successful connection. Use **Add address** with the
  Tailscale address if it does not.

**The screen is black.**
- The Windows lock screen and UAC prompts run on a secure desktop. Windows does
  not let any program capture or click them. Unlock the PC by hand once.
- A monitor that is asleep or switched off gives black frames. Move the mouse or
  press a key and wait a moment.
- The agent needs your logged-in desktop session. The scheduled task starts at
  login for that reason. Do not run it as a Windows service.
- If the page shows a capture error, the message is shown in the screen area.
  Check that `mss` is installed in `.venv`.
- An RDP session that is disconnected can also give black frames. Log in on the
  PC itself.

**Mouse clicks land in the wrong place on a second monitor.**
- PC Pocket captures the **main** monitor only. Windows draws the cursor at its
  real screen position and the agent subtracts the main monitor's top-left
  corner, so a click is correct on the main monitor.
- If the PC's main monitor is not the one you are looking at, set it: Windows
  Settings → System → Display → select the screen → **Make this my main
  display**. Then restart the agent from the tray.
- If the cursor is on another monitor, the ring is not drawn. Move the mouse back
  to the main screen first.
- Mixed scaling (for example 150% on one screen and 100% on the other) can make
  movement feel different in speed, but it does not move the click position.

**The token is rejected.**
- Tap **Copy token** in the tray menu and paste it in full. Tokens are
  case-sensitive.
- If you changed `data/token.txt` by hand, restart the agent: **Restart** in the
  tray menu.
- The phone keeps the old token in `localStorage`. Open **Settings** in the page →
  **Forget token**, then enter the new token.
- Check that the phone opened the `http://` address, not a cached HTTPS one, and
  that no VPN app blocks private addresses.
- Removing spaces or line breaks at the end of the token when you paste it is
  not needed. The agent trims the file and the field.

## Run without the installer (development)

```powershell
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m agent.make_icons
.venv\Scripts\python -m agent.main
```

`start_agent.pyw` and `PC-Pocket.vbs` start it with no console window.
`PC-Pocket.vbs` uses `.venv\Scripts\pythonw.exe`.

By default the agent binds to the Tailscale address (or `127.0.0.1` when there
is none) on port 8765. Set `PC_POCKET_BIND=lan` or `PC_POCKET_BIND=both` for the
home network, or `PC_POCKET_HOST=192.168.1.20` for one exact address.

## Tests

```bash
python -m pytest -q
```

The smoke test runs without a display and without Windows. It checks the token,
`/api/ping`, `/api/apps`, `/api/shortcuts`, the page, the PWA files, control stop,
settings limits, power flags, the websocket token check, the three bind modes
(and that `0.0.0.0` is refused), and that the mDNS advertiser starts and stops and
keeps the token out of its TXT records. Screen capture, mouse and keyboard
injection, the tray icon, the QR window and the Start Menu/registry scan need
Windows and are not covered by the test.

## Limits

- Windows only. Screen capture, input injection and the tray icon use Windows
  features.
- One screen: the main monitor.
- About 12 frames per second. Set a lower quality and size on mobile data.
- The keyboard sheet types text and the named keys only. It is not a full layout
  mirror of the PC keyboard.
- A phone browser cannot browse mDNS. The page finds the PC with the saved
  addresses, the `.local` names and a typed address. The mDNS record is there for
  other tools and for name lookups the phone makes itself.
- LAN mode is for a trusted home network. Do not use it on public Wi-Fi.
