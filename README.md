# JoyDance

[![Release](https://img.shields.io/github/v/release/kzvdar42/joydance?include_prereleases&label=Release)](https://github.com/kzvdar42/joydance/releases)
[![Ruff](https://img.shields.io/github/actions/workflow/status/kzvdar42/joydance/code-style.yml?branch=dev&label=Ruff)](https://github.com/kzvdar42/joydance/actions/workflows/code-style.yml)
[![MIT License](https://img.shields.io/badge/License-MIT-blue)](LICENSE.md)

[![Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/W7W816C8NK)

Play supported Just Dance games with a Nintendo Switch Joy-Con or Switch Pro Controller. JoyDance runs on a Bluetooth-capable Windows, macOS, or Linux computer, and you control it from a web browser.

<p align="center">
    <a href="https://github.com/kzvdar42/joydance/releases"><img src="https://img.shields.io/badge/Download%20for%20Windows-blue" alt="Download for Windows"></a>
    <a href="#run-from-source"><img src="https://img.shields.io/badge/Run%20from%20source-555" alt="Run from source"></a>
    <a href="https://youtu.be/f_1IkUHFdH8"><img src="https://img.shields.io/badge/Watch%20the%20demo-555" alt="Watch the demo"></a>
</p>

<p align="center">
    <img src="assets/screenshot.webp" width="510" alt="JoyDance setup screen with a left Joy-Con and a Switch Pro Controller ready to connect">
</p>

## Features

- Play Just Dance Now in your browser without a phone. Search for songs, browse playlists, and switch between saved dancer profiles.
- Save game connections and discover compatible games on your local network.
- Recover from dropped Bluetooth connections. Use **Remove** to stop retrying a controller.
- Get rumble feedback for supported game events. JD23+ provides connection and menu feedback.

In our playtests, input felt immediate, connections stayed stable, and we scored higher with a Joy-Con than with a phone.

## Game compatibility

The table lists the game platforms. JoyDance itself runs on your computer.

| Game edition | Xbox Series X/S | Xbox One | PlayStation | Nintendo Switch | PC | Wii U |
|--------------|:---------------:|:--------:|:-----------:|:---------------:|:--:|:-----:|
| 2023 and later | ✅ | | PS5 | ✅ | | |
| 2020–2022 | ✅ | ✅ | PS4 / PS5 | ✅ | | |
| 2016–2019 | | ✅ | PS4 | ✅ | ✅ | ✅ |

Just Dance Now runs in a web browser. JDMO 2021 is supported through its own pairing option. JoyDance supports up to six controllers in JD 2016–2022. JD23+ allows one controller per computer.

## Start JoyDance

### Windows executable

Download `JoyDance.exe` from [GitHub Releases](https://github.com/kzvdar42/joydance/releases) and run it. Windows users can launch the executable without installing Python or uv.

For the latest development changes, [run from source](#run-from-source) or [build the Windows executable](#development).

### Run from source

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then clone this repository or extract its source archive. Run this command from the project folder.

```sh
uv run --locked dance.py
```

uv can install Python 3.14 and the locked dependencies automatically. See [controller troubleshooting](#controller-not-found) if Linux cannot see your controllers.

## Get playing

Pair each controller with the computer running JoyDance. Hold its [SYNC button](https://en-americas-support.nintendo.com/app/answers/detail/a_id/22634) until the lights start cycling, then select it in your computer’s Bluetooth settings.

After starting JoyDance, open [localhost:32623](http://localhost:32623) in your browser. From another device on the same network, use the JoyDance computer’s local IP address with port `32623`, for example `http://192.168.1.100:32623`. Use **Refresh controllers** if a paired controller is missing.

### Console and PC editions

1. Put the JoyDance computer and game console on the same local network. Open the game’s phone pairing screen.
2. Under **Connections**, choose **Scan network** to find a local game or **Add manually** to enter its details. Use the [pairing table](#pairing-methods) to pick a method and enter any required address or code.
3. Select the connection, then click **Connect** beside your controller.

Use **Save** to keep a game found by scanning. Open **Connections** to switch games or edit a saved entry.

### Just Dance Now

1. Open [Just Dance Now](https://justdancenow.com/) in the browser where you want to play and find its **Dance Room** number.
2. In the JoyDance web UI, add a connection with **Just Dance Now** as the pairing method and enter the room number.
3. Choose a saved **JDNow profile** or **New guest**, then click **Connect**.

To use an existing Ubisoft-linked dancer profile, open the JoyDance UI on the Windows computer running it. Disconnect any JDNow controllers, choose **Sign in with Ubisoft…**, and select the imported profile after signing in. Sign-in requires Microsoft Edge WebView2. Use this command for source runs.

```sh
uv run --locked --extra jdnow-sign-in dance.py
```

### Pairing methods

| Pairing method | Game | Address to enter | Code to enter |
|----------------|------|------------------|---------------|
| **Default** under **JD 20-22** | JD 2020–2022 | JoyDance computer’s private IP | Pairing code from the game |
| **Fast** under **JD 20-22** | JD 2020–2022 on Xbox One, PlayStation, or Nintendo Switch | Console’s private IP | — |
| **JD 16-19** | JD 2016–2019 | Game PC or console’s private IP | — |
| **JDMO 2021** | JD 2021 mod on PC | JoyDance computer’s private IP | 6-digit pairing code |
| **JD23+** | JD 2023 and later | — | 8-character pairing code |
| **Just Dance Now** | JDNow in a browser | — | Dance Room number |

Find the private IPv4 address in the relevant device’s network settings. Private IPv4 addresses begin with `10.`, `172.16.` through `172.31.`, or `192.168.`.

## Troubleshooting

### Controller not found

Check that the controller is awake and connected in your computer’s Bluetooth settings, then select **Refresh controllers**. A Bluetooth adapter with gamepad support may help if your built-in adapter is unreliable. See [the upstream ChromeOS/Crostini issue](https://github.com/redphx/joydance/issues/15) for its Bluetooth limitation.

<details>
  <summary>Previously tested Bluetooth setups</summary>

  - macOS Catalina 10.15 with a TP-Link UB400 adapter.
  - Raspberry Pi Zero 2 W on Bullseye (kernel 5.15) with an MPOW BH519A adapter and two Joy-Cons.
  - Windows 11 23H2 with an ORICO-BTA-408-PK adapter.

</details>

<details>
  <summary>Linux HID and udev setup</summary>

  If the default HID backend cannot find your controllers on Debian or Ubuntu, install `libhidapi-hidraw0` and try the [alternate HID backend](https://github.com/apmorton/pyhidapi).

  ```sh
  sudo apt install libhidapi-hidraw0
  uv run --locked --isolated --no-group hidapi --group linux-hid dance.py
  ```

  If you need to grant access to the controller, create `/etc/udev/rules.d/50-nintendo-switch.rules` with these [udev rules](https://www.reddit.com/r/Stadia/comments/egcvpq/using_nintendo_switch_pro_controller_on_linux/fc5s7qm/).

  ```
  # Left Joy-Con (Bluetooth)
  KERNEL=="hidraw*", SUBSYSTEM=="hidraw", ATTRS{idVendor}=="057e", ATTRS{idProduct}=="2006", MODE="0666"
  KERNEL=="hidraw*", SUBSYSTEM=="hidraw", KERNELS=="0005:057E:2006.*", MODE="0666"

  # Right Joy-Con (Bluetooth)
  KERNEL=="hidraw*", SUBSYSTEM=="hidraw", ATTRS{idVendor}=="057e", ATTRS{idProduct}=="2007", MODE="0666"
  KERNEL=="hidraw*", SUBSYSTEM=="hidraw", KERNELS=="0005:057E:2007.*", MODE="0666"

  # Switch Pro Controller (USB and Bluetooth)
  KERNEL=="hidraw*", SUBSYSTEM=="hidraw", ATTRS{idVendor}=="057e", ATTRS{idProduct}=="2009", MODE="0666"
  KERNEL=="hidraw*", SUBSYSTEM=="hidraw", KERNELS=="0005:057E:2009.*", MODE="0666"

  # Joy-Con charging grip (USB)
  KERNEL=="hidraw*", SUBSYSTEM=="hidraw", ATTRS{idVendor}=="057e", ATTRS{idProduct}=="200e", MODE="0666"
  ```

  Reload the rules and reconnect the controller.

  ```sh
  sudo udevadm control --reload-rules
  sudo udevadm trigger
  ```

  If you use a kernel older than 5.16, see [dkms-hid-nintendo](https://github.com/nicman23/dkms-hid-nintendo).

</details>

### Game not found on the network

Open the game’s phone pairing screen and run **Scan network** again. Discovery uses UDP ports `6000` and `7000` and takes about five seconds. A match for a saved connection appears as **Saved · Local**. Use **Add manually** for JD23+ and Just Dance Now.

With **JDMO 2021**, JoyDance first checks for a local game matching the code and verifies its WebSocket endpoint on port `8080`. If it finds no match within five seconds, it tries the online pairing service.

### Where JoyDance saves settings

JoyDance prefers a writable `config.cfg` beside `dance.py` or `JoyDance.exe`. It can also reuse a per-user configuration, or create one if the application folder is read-only. On Windows, the per-user location is `%APPDATA%\JoyDance\config.cfg`. Normal startup output shows which file is in use.

### Debug logs for bug reports

Use `--safe-debug` when collecting logs to share.

```sh
uv run --locked dance.py --safe-debug --logs_filepath joydance-share.log
```

For the Windows executable, run `.\JoyDance.exe --safe-debug --logs_filepath joydance-share.log`.

Safe debug mode masks private details in terminal and file logs and uses labels such as `[controller-1]` to distinguish controllers during a run. It requires a new log filename so the file contains only logs from that run. Review the relevant excerpt before posting it. Use `--debug` for detailed local troubleshooting.

## Development

See the [contribution guide](CONTRIBUTING.md) for Ruff, tests, and pull requests.

Run this command to build the Windows executable with JDNow Ubisoft sign-in support.

```sh
uv run --locked --isolated --group build --extra jdnow-sign-in pyinstaller JoyDance.spec
```

The executable is written to `dist/JoyDance.exe`.

## Future Work
Plans for future work:
- [ ] Add support for Wii Remote
- [ ] Add support for PS Move
- [ ] Add support for custom ESP32 controllers
- [ ] Standalone ESP32 version
- [ ] Docker container?

Share your ideas through the [feature request form](https://github.com/kzvdar42/joydance/issues/new?template=feature_request.yml).

## Support
If you'd like to support my efforts, you can do so through ko-fi or PayPal. However, please only contribute if you value the work that has been completed so far. I cannot promise ongoing support in the future. Currently, I am dedicated to refining and enhancing this project, but circumstances may change, such as personal issues, work deadlines, or the basic loss of motivation.

## FAQ
1. **What is the correct way to hold a Joy-Con?**  
  Please follow these images for [Joy-Con (L)](https://static.wikia.nocookie.net/justdance/images/2/20/Hold_joy-constrap_blue.png) and [Joy-Con (R)](https://static.wikia.nocookie.net/justdance/images/8/8a/Hold_joy-constrap_04.png).  
  
2. **How to control with Joy-Con (L)?**  

    | Joy-Con (L) | Joy-Con (R) |
    |-------------|-------------|
    | Up          | X           |
    | Right       | A           |
    | Down        | B           |
    | Left        | Y           |
    | L           | R           |
    | ZL          | ZR          |
    | Minus       | Plus        |

3. **How to exit JoyDance?**  
  Press `Ctrl + C` two times or close the Terminal window.

4. **Is it possible to port JoyDance to wearable devices like smart watches (Wear OS, watchOS...)?**  
  Yes. I tested on a tiny [M5StickC Plus](https://shop.m5stack.com/collections/stick-series/products/m5stickc-plus-esp32-pico-mini-iot-development-kit) and it worked! But remember, some movements require you to move only the palm of your hand won't be recognized correctly.

5. **Can I play Just Dance 2017 (PC) and run JoyDance on the same PC?**  
  Yes, you can.

6. **Why this is a fork?**
  Since the original creator of JoyDance, [redphx](https://github.com/redphx), is currently engaged in other projects, I decided to fork his work and carry it forward.

## Acknowledgements
- [Chakra Petch](static/licenses/chakra-petch.txt) and [Archivo](static/licenses/archivo.txt) are bundled under the SIL Open Font License 1.1.
-  [dekuNukem/Nintendo_Switch_Reverse_Engineering](https://github.com/dekuNukem/Nintendo_Switch_Reverse_Engineering)
-  [tocoteron/joycon-python](https://github.com/tocoteron/joycon-python)
-  [Davidobot/BetterJoy](https://github.com/Davidobot/BetterJoy)
-  [redphx/joydance up to v0.5.2](https://github.com/redphx/joydance)
- Pro Controller artwork adapted from [Switch Button Icons and Controls](https://zacksly.itch.io/switch-button-icons-and-controls) by [Zacksly](https://zacksly.itch.io), licensed under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). Cropped and recolored to match device colors; gradients simplified; logo and lettering removed. This artwork retains its CC BY 3.0 license.
