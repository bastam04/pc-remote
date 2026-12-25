<div align="center">

<img src="docs/media/hero-dark.png" alt="PC Remote on three phones">

# PC Remote

Control your Windows PC from your phone. Mouse, keyboard, media and the whole screen, over your own Wi-Fi.

**[Download for Windows](../../releases/latest/download/PC-Remote.exe)**

<sub>Free and open source. Windows 10 and 11. iPhone, iPad and Android.</sub>

<br>

<img src="docs/media/demo-dark.gif" alt="Sending text from the phone to an email on the PC, then clicking Send with the touchpad">

<br><br>

<img src="docs/media/screen-dark.gif" alt="The PC screen on the phone, first upright and then sideways, and the app in three themes">

<br><br>

https://github.com/user-attachments/assets/999a825b-4b82-4db9-a0e3-2f98ddebfb76

<br><br>

<img src="docs/media/clipboard-dark.png" alt="Clipboard" width="32%">
<img src="docs/media/shortcuts-dark.png" alt="Shortcuts" width="32%">
<img src="docs/media/media-dark.png" alt="Media" width="32%">

<br><br>

<img src="docs/media/themes-dark.png" alt="The app in five different themes">

<br><br>

<img src="docs/media/setup-dark.png" alt="The PC Remote window on Windows">

<br><br>

<img src="docs/media/phones-dark.png" alt="The PC Remote window with its list of paired phones, each with a Remove button">

<br><br>

</div>

## What it does

- **Touchpad** with tap to click, two finger scroll, and press and hold to drag
- **Typing** with your phone's own keyboard, sent to the PC as you type
- **Your PC screen** on the phone. Tap, drag, zoom and type right on the picture, hear the PC's sound, or watch in full screen
- **Shortcuts** in plain words, media keys, a numpad and F1 to F12
- **Clipboard** in both directions
- **Sideways use** with a layout made for two thumbs
- **31 themes**, some only in their season, or your own with your colors and photo
- **Power**: sleep, restart or shut down, always with a question first

## Get started

1. [Download PC-Remote.exe](../../releases/latest/download/PC-Remote.exe) and open it. The app is not signed yet, so Windows may ask first. Select **More info**, then **Run anyway**.
2. Select **Set up**, and click **Yes** when Windows asks about the firewall.
3. Scan the QR code with your phone and follow the steps there.
4. On an iPhone, tap **•••** in Safari, then **Share**, then **Add to Home Screen**. Older iPhones show **Share** right away. Open PC Remote from there and type the code. Now it opens like an app, and no browser bars cover the buttons.

There is no app to install on the phone. It works in Safari and Chrome, after your phone trusts the PC's certificate once.

## Private by design

Your phone talks straight to your PC over your own Wi-Fi, and everything is encrypted. There is no cloud and no account. Every phone has its own key, and you can remove it at any time. The screen is only shared after you turn that on at the PC, and a sign on the PC tells you while a phone is watching or listening.

The only thing it asks the internet is whether GitHub has a newer version. You can turn that off.

[How it works](docs/How-it-works.md) &nbsp;·&nbsp; [Threat model](docs/Threat-model.md) &nbsp;·&nbsp; [Report a security problem](SECURITY.md)

## Questions

<details><summary>Does it work away from home?</summary><br>No, only on the same Wi-Fi. Please don't open its ports to the internet.</details>
<details><summary>Why does my iPhone ask me to install a profile?</summary><br>Your PC makes its own certificate, so the connection can be encrypted without a company in the middle. The profile tells your iPhone to trust it. <a href="docs/How-it-works.md">How it works</a> explains the details.</details>
<details><summary>The phone can't open the page. What now?</summary><br>Use the same Wi-Fi on both, not a guest network, and turn off any VPN. There are more tips in <a href="docs/Run-from-source.md#if-something-goes-wrong">If something goes wrong</a>.</details>
<details><summary>How do I update it?</summary><br>Open PC Remote and select <b>Updates</b>. Your phones stay paired. If you turn on <b>Install them automatically</b>, it updates by itself while no phone is connected.</details>
<details><summary>How do I remove it?</summary><br>Open PC Remote and select <b>Uninstall</b>. It also tells you how to remove the certificate from your phone.</details>

## For developers

PC Remote is written in Python with FastAPI, and plain HTML, CSS and JavaScript for the phone. No build step, no framework.

[Run from source](docs/Run-from-source.md) &nbsp;·&nbsp; [Contributing](CONTRIBUTING.md) &nbsp;·&nbsp; [Changelog](CHANGELOG.md)

## License

[MIT](LICENSE). The parts it builds on are listed in [Third party software](docs/Third-party.md).
