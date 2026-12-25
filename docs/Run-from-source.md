# Run from source

You need Python 3.12 or newer. Put the code inside your user folder, because other accounts on the PC can often change files in `C:\`.

```
pip install -r app/requirements.txt
python app/launcher.py
```

## Tests

```
python -m unittest discover tests
```

They use fake keyboard, mouse and clipboard modules and temp folders, so they never type on your PC or change it.

## Build the app

```
pip install -r requirements-build.txt
python -m PyInstaller PC-Remote.spec
```

The result is `dist/PC Remote.exe`.

## Check a download

Releases are built by GitHub from this code, not on my PC. Each one comes with a SHA-256 checksum and a signed record of where it was built. With the [GitHub CLI](https://cli.github.com), run:

```
gh attestation verify PC-Remote.exe --repo bastam04/pc-remote
```

## If something goes wrong

- **The phone can't open the page.** Use the same Wi-Fi on both, not a guest network, and turn off any VPN. If you once clicked Cancel when Windows asked about PC Remote and the firewall, delete its red block rule under Inbound Rules.
- **The phone keeps saying "Not ready yet".** On an iPhone, turn on the switch in Settings > General > About > Certificate Trust Settings. Installing the profile is not enough.
- **The browser's bars cover the buttons.** Open the page in Safari, tap ••• and then Share (older iPhones show Share right away), then Add to Home Screen, and open PC Remote from there. It asks for a new code once, because an iPhone keeps the Home Screen app apart from Safari.
- **Keys do nothing in one app.** That app probably runs as administrator, and Windows blocks input to it from normal programs.
- **Something else.** Right-click the icon next to the clock and select **Open server log**.
