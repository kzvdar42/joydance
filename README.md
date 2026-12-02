# JoyDance

[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/W7W816C8NK)


> [!WARNING]
> Some platforms are still untested. Please report bugs in [GitHub Issues](https://github.com/kzvdar42/joydance/issues).

<p align="center">
    <img src="assets/screenshot.png" height="550">
</p>

## Demo
https://youtu.be/f_1IkUHFdH8

## Features
- Play Just Dance 2016+ on all platforms with Joy-Cons.
- Play Just Dance Now in your browser with a Joy-Con, without a phone.
- Playing with a Joy-Con (+ its strap) is safer and more comfortable than holding a phone.
- No latency.
- Better score than using a phone (hopefully).
- No random disconnection.
- Support up to 6 players in JD2016-2022. JD23+ currently supports one controller per computer; connecting another will disconnect the first.
- Rumble feedback for supported game events. JD23+ supports connection and menu feedback, but no Beat, star or Gold Move rumble.
- Support all platforms:

|              | Xbox Series | Xbox One | PS4/5 | NSW | PC | Wii U |
|--------------|:-----------:|:--------:|:-----:|:---:|:--:|:-----:|
| 2023+        | ✅          |          | PS5   | ✅  |    |       |
| 2020-2022    | ✅          | ✅       | ✅    | ✅  |    |       |
| 2016-2019    |             | ✅       | ✅    | ✅  | ✅ | ✅    |

  
## How does it work?
It pretends to be the [Just Dance Controller app](https://play.google.com/store/apps/details?id=com.ubisoft.dance.justdance2015companion), sends movements of the Joy-Con to your game console.

## Tested on
- MacOS Catalina 10.15 with [TP-Link Bluetooth 4.0 Nano USB Adapter UB400](https://www.tp-link.com/us/home-networking/usb-adapter/ub400/).
- Raspberry Pi Zero 2 W (Bullseye, kernel 5.15) with [MPOW BH519A Bluetooth 5.1 USB Adapter](https://www.xmpow.com/products/mpow-bh519a-bluetooth-5-1-usb-adapter-for-pc). Tested with 2 Joy-Cons and it worked just fine.
- Windows 11 23H2 with ORICO-BTA-408-PK (BT 4.0)

## Requirements
- PC/Mac/Linux with bluetooth support. Doesn't work with Chrome OS/Crostini ([#15](../../issues/15)).
- [uv](https://docs.astral.sh/uv/getting-started/installation/) for running from source. It can install Python 3.14 automatically.
- 1 to 6 Joy-Cons.
- It's **RECOMMENDED** to:
  - Use a Bluetooth dongle, because built-in Bluetooth sucks (or you will get disconnected constantly while playing). Make sure you buy a dongle with game controllers support, not just for audio devices. Not all dongles support Mac/Linux, so remember to check compatibility before buying.
  - Use a Nintendo Switch to update Joy-Con to the latest firmware & calibate its motion sensors. Ask your friends or bring it to the game shop if you don't have one.


> [!WARNING]
> Bluetooth 5.0+ dongles seem to not be able to re-connect to previosly paired JoyCons, at least on Windows


## Installation

1. Clone this repository or download and extract its source archive.
2. Open that folder in Terminal or Command Prompt and install the locked dependencies:
   ```sh
   uv sync --locked
   ```
  
#### Extra steps for Linux users
<details>
  <summary>Click to expand!</summary>

  1. If the default HID backend cannot find your Joy-Cons, try the [`hid`](https://github.com/apmorton/pyhidapi) backend. On Debian and Ubuntu, install its system library first:
     ```sh
     sudo apt install libhidapi-hidraw0
     ```
     Then use this command in place of the standard launch command:
     ```sh
     uv run --locked --isolated --no-group hidapi --group linux-hid dance.py
     ```

  2. Create a new udev rule file at `/etc/udev/rules.d/50-nintendo-switch.rules` ([Source](https://www.reddit.com/r/Stadia/comments/egcvpq/using_nintendo_switch_pro_controller_on_linux/fc5s7qm/))
  ```
  # Switch Joy-con (L) (Bluetooth only)
  KERNEL=="hidraw*", SUBSYSTEM=="hidraw", KERNELS=="0005:057E:2006.*", MODE="0666"

  # Switch Joy-con (R) (Bluetooth only)
  KERNEL=="hidraw*", SUBSYSTEM=="hidraw", KERNELS=="0005:057E:2007.*", MODE="0666"

  # Switch Pro controller (USB and Bluetooth)
  KERNEL=="hidraw*", SUBSYSTEM=="hidraw", ATTRS{idVendor}=="057e", ATTRS{idProduct}=="2009", MODE="0666"
  KERNEL=="hidraw*", SUBSYSTEM=="hidraw", KERNELS=="0005:057E:2009.*", MODE="0666"

  # Switch Joy-con charging grip (USB only)
  KERNEL=="hidraw*", SUBSYSTEM=="hidraw", ATTRS{idVendor}=="057e", ATTRS{idProduct}=="200e", MODE="0666"
  ```

  Reload udev rules:
  ```
  sudo udevadm control --reload-rules
  sudo udevadm trigger
  ```

  3. Install [`dkms-hid-nintendo`](https://github.com/nicman23/dkms-hid-nintendo) (Joy-Con driver) if you're running Linux kernel older than 5.16.
</details>

## Usage

1. Open the phone pairing screen on Just Dance.

2. Connect your PC/Mac/Linux to the same Wi-Fi or LAN network as your game console.

3. Start JoyDance:
    ```sh
    uv run --locked dance.py
    ```

4. Open http://localhost:32623 (not https://...) in a web browser (32623 = DANCE). You can also open JoyDance on another device (connected to the same network) with this link: `http://[JOYDANCE_DEVICE_IP]:32623` (for example: `http://192.168.1.100:32623`).

5. Turn on Bluetooth and pair with Joy-Con by holding down the [SYNC button](https://en-americas-support.nintendo.com/app/answers/detail/a_id/22634) until the light move up and down. Press the "Refresh" button until your Joy-Con shows up.

6. To set up your first connection, press **Scan network** or **Add manually**. If you already have a connection, open it under **Connections** to choose a different game or use **Add connection**. Use **Edit** to update a saved entry (including a changed pairing code), or **Delete** to remove it. Saved connections are shared across browsers.

    - **Configuration file**: the local `config.cfg` lives beside `dance.py` for source runs, or beside the executable for packaged runs. An existing writable local config takes precedence; otherwise JoyDance reuses an existing writable per-user config. With neither file present, it tries the local folder first and falls back to the user data folder (`%APPDATA%\JoyDance\config.cfg` on Windows). A read-only local config seeds a new user config once if needed. Each run loads and saves one selected file; startup output shows the paths used.

    - For **local discovery**, press **Scan network**.. Select a found game to use it immediately, or press **Save** to keep it. Older games use their advertised local address. Newer games supply a pairing code, which is resolved through the selected pairing service. For JDMO 2021, choose its pairing method when saving the result. Custom ports and paths are preserved in saved entries. Scanning uses UDP ports 6000/7000 and takes about five seconds.
      Multiple addresses for the same game on the JoyDance computer are grouped, preferring the configured host address. A saved entry matching any detected address is shown as **Saved · Local**.

    - **Pairing Method**:

      |                    | JD 20-22      | Fast      | JD 16-19              | JDMO 2021          | JD23+             | Just Dance Now (testing) |
      |--------------------|---------------|-----------|-----------------------|--------------------|-------------------|-------------------------|
      | Platforms          | All supported | X1/PS/NSW | All, incl. PC & Wii U | PC                 | XSX/S, PS5, NSW   | Web browser             |
      | Game versions      | 2020-2022     | 2020-2022 | 2016-2019             | 2021 mod           | 2023+             | Now                     |
      | Pairing Speed      | Slow          | Fast      | Fast                  | Varies             | Service-dependent | Service-dependent       |
      | Pairing Code       | Require       |           |                       | Require (6 digits) | Require (8 chars) | Dance Room (4–9 digits)  |
      | Private IP Address | Host          | Console   | PC/Console            | Host               | Not required      | Not required            |

    - **Host Private IP**:
      - The private IP address of your PC/Mac/Linux running JoyDance. Find this in the Wi-Fi settings.
      - Uses a private IPv4 address: `10.x.x.x`, `172.16.x.x` through `172.31.x.x`, or `192.168.x.x`.
    - **PC/Console Private IP**:
      - The private IP address of your PC/console. Find this in the Wi-Fi settings on PC/console.
      - Uses a private IPv4 address: `10.x.x.x`, `172.16.x.x` through `172.31.x.x`, or `192.168.x.x`.
    - **Pairing Code**: get this from the game.

    - **JDMO 2021**: select **JDMO 2021: Pairing code** under Mods, enter the code shown by the game, and use the IP address of the computer running JoyDance as Host Private IP. JoyDance first looks for a local game with the matching code using UDP ports 6000/7000 and verifies its plaintext V2 WebSocket endpoint on port 8080 before selecting it, so a phone relay is not mistaken for the game. If no matching local game is found within five seconds, it uses JDMO's online pairing service and follows the address returned by it.

    - For **Just Dance Now**, enter the **Dance Room** number shown in your browser. Pick a saved guest or **New guest** before connecting.
      - Ubisoft sign-in on Windows requires Microsoft Edge WebView2. If you run JoyDance from source, launch it with `uv run --locked --extra jdnow-sign-in dance.py`. Disconnect your JDNow controllers, click **Sign in with Ubisoft** in the local JoyDance UI, then choose the imported profile from the profile picker.

7. Press the "Connect" button next to Joy-Con to start the pairing process.

8. 💃🕺

### Debug logs for bug reports

Use `--safe-debug` when collecting logs to share.

```sh
uv run --locked dance.py --safe-debug --logs_filepath joydance-share.log
```

For the Windows executable, run `.\JoyDance.exe --safe-debug --logs_filepath joydance-share.log`.

Safe debug mode masks private details in terminal and file logs and uses labels such as `[controller-1]` to distinguish controllers during a run. It requires a new log filename so the file contains only logs from that run. Review the relevant excerpt before posting it. Use `--debug` for detailed local troubleshooting.

## Development

See the [contribution guide](CONTRIBUTING.md) for setup, bug reports, and pull requests.

Run the Python tests with `uv run --locked python -m unittest discover -s tests`.

Format and lint the Python files you changed. GitHub Actions checks the whole project on pull requests.

```sh
uv run --locked --only-group style ruff format path/to/file.py
uv run --locked --only-group style ruff check path/to/file.py
```

Build the Windows executable in `dist/` with JDNow Ubisoft sign-in support.

```sh
uv run --locked --isolated --group build --extra jdnow-sign-in pyinstaller JoyDance.spec
```

## Future Work
Plans for future work:
- [ ] Smooth out bugs
- [ ] Better support for reconnecting JoyCons
- [ ] Improve Just Dance 2016-2019 compatibility (not all input is supported)
- [ ] Add debug flag
- [ ] Proper executables and Docker container for ease of use

Maybe also this?
- [ ] Add support for Wii Remote?
- [ ] Support JDEXE?

Leave your suggestions in [issues](https://github.com/kzvdar42/joydance/issues)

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
