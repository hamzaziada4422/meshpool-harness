# Set up meshpool

About five minutes. meshpool is in beta and is not yet signed by Apple or Microsoft, so your computer asks you to confirm it once. Each step below says what you will see.

## 1. Pick the right download

| Your computer | How to tell | Download |
|---|---|---|
| Mac with Apple silicon (M1, M2, M3, M4) | Apple menu, About This Mac shows **Chip: Apple M…** | [Meshpool.dmg](https://github.com/hamzaziada4422/meshpool-harness/releases/latest/download/Meshpool.dmg) |
| Mac with Intel | About This Mac shows **Processor: … Intel** | [Meshpool-Intel.dmg](https://github.com/hamzaziada4422/meshpool-harness/releases/latest/download/Meshpool-Intel.dmg) |
| Windows 10 or 11 | | [Meshpool-Setup.exe](https://github.com/hamzaziada4422/meshpool-harness/releases/latest/download/Meshpool-Setup.exe) |
| Linux, 64-bit Intel or AMD | `uname -m` prints **x86_64** | [Meshpool-Linux-x64.tar.gz](https://github.com/hamzaziada4422/meshpool-harness/releases/latest/download/Meshpool-Linux-x64.tar.gz) |

Macs, Apple silicon and Intel, need macOS 11 Big Sur or later (browser use needs macOS 13).

## 2. Install on a Mac

**The quickest way: one command, no security prompts.** Open Terminal (press Cmd+Space, type Terminal, press Return), paste this line and press Return:

```sh
curl -fsSL https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.sh | bash -s -- --app
```

It downloads meshpool into Applications and opens it. Skip to step 4.

**Or from the download:**

1. Open **Meshpool.dmg** (or Meshpool-Intel.dmg) from your Downloads folder.
2. Drag **meshpool** onto the **Applications** folder in the window that opens.

   ![Illustration: the meshpool disk image window, with an arrow from the meshpool icon to the Applications folder](setup/mac-dmg-drag.png)
3. Open your Applications folder and double-click **meshpool**. macOS says it cannot verify that meshpool is free of malware and does not open it. Click **Done**. (Do not click Move to Bin.)

   ![Illustration: the macOS alert "meshpool" Not Opened, with the Done button highlighted above Move to Bin](setup/mac-not-opened.png)
4. Open **System Settings, Privacy & Security** and scroll down to **Security**. You will see "meshpool was blocked to protect your Mac". Click **Open Anyway**, enter your Mac password, then click **Open Anyway** once more.

   ![Illustration: System Settings, Privacy and Security, with the Open Anyway button circled next to the line saying meshpool was blocked](setup/mac-open-anyway.png)

meshpool now opens, and opens normally from then on.

On macOS 14 Sonoma and earlier there is a shorter way for step 4: in Applications, right-click (or Control-click) **meshpool**, choose **Open**, then **Open**.

## 3. Install on Windows

1. Run **Meshpool-Setup.exe** from your Downloads folder.
2. If Windows shows "Windows protected your PC", click **More info**, then **Run anyway**.

   ![Illustration: the Windows protected your PC screen, with the More info link circled](setup/windows-smartscreen.png)

   ![Illustration: the same screen after More info, with the Run anyway button circled](setup/windows-smartscreen-run-anyway.png)
3. Follow the installer. meshpool opens when it finishes, and is in the Start menu as **meshpool** from then on.

Or with one command in PowerShell (Start, type PowerShell, Enter):

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.ps1))) -App
```

or, with the same short form as the terminal version:

```powershell
$env:MESHPOOL_APP = "1"; irm https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.ps1 | iex
```

Pictures of the macOS and Windows prompts are illustrations; the wording on your computer may differ slightly.

## 3b. Install on Linux

1. Download **Meshpool-Linux-x64.tar.gz** (64-bit Intel or AMD; Ubuntu 22.04, Debian 12, Fedora 38 or newer, or any
   desktop Linux with glibc 2.35 or later).
2. Unpack it where you keep apps and set it up:

   ```sh
   tar -xzf ~/Downloads/Meshpool-Linux-x64.tar.gz -C ~/.local/share
   ~/.local/share/Meshpool/install.sh
   ```

   This adds meshpool to your applications menu and the `meshpool` command to `~/.local/bin`, for your user only.
   `install.sh --uninstall` removes both; your data in `~/.local/share/meshpool` stays (the same folder the terminal command uses).
3. Open **meshpool** from the menu. It opens in its own window, using the browser engine that ships inside it.

LibreOffice, Chromium, Node.js, Git and Python ship inside the folder. meshpool uses the graphics, font and printing
libraries every desktop Linux has (X11 or XWayland, fontconfig, NSS, GLib, Cairo, Pango, ALSA, CUPS and Avahi). On a
server with no desktop, install those first. Updates: meshpool tells you when a new version is out; download the new
file and unpack it over the old folder.

## 4. First launch

1. **Sign in.** Press **Sign in with meshpool**. Your browser opens meshpool's sign-in page; sign in with your meshpool account (create one at [meshpool.ai](https://meshpool.ai)), and meshpool connects this computer. There is no API key to copy or paste. The terminal setup (`meshpool setup`) and `meshpool login` sign in the same way.

   ![meshpool's first screen: Sign in to meshpool, with one Sign in with meshpool button](setup/first-launch-key.png)
2. **Choose where meshpool can work.** (Step 2 of 2, on the web card and in the terminal.) You can start without a folder, add folders you choose, or allow your whole home folder. It reads and writes only in the places you allow.

   ![meshpool's second screen: choose where meshpool can work, with no folder, folders you choose, or your whole home folder](setup/first-launch-folder.png)
3. Ask for something, for example "Build a 10-slide board deck from sales.xlsx" or "Summarise this PDF into a one-page memo".

   ![The meshpool main window, ready for a request, with sample suggestions and the message box](setup/main-window.png)

## 5. Updates

meshpool tells you when a new version is out. Click the update bar, or open **Settings, About, Check for updates**, then **Update now**. Updates download inside the app, so there is no security prompt.

![meshpool Settings, About, with the Check for updates button](setup/settings-about-updates.png)

## If something goes wrong

- **"meshpool is damaged and can't be opened"** (Mac): open Terminal and run the line below, then open meshpool again.

  ```sh
  xattr -dr com.apple.quarantine /Applications/meshpool.app
  ```

- **No Open Anyway button in Privacy & Security:** open meshpool from Applications once more first; the button appears for about an hour after macOS blocks the app.
- **Anything else:** click **Report this** next to the error, or the **Beta** badge in the app, or [open an issue](https://github.com/hamzaziada4422/meshpool-harness/issues/new/choose).
