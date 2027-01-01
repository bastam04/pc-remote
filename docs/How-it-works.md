# How it works

PC Remote is a small web server for Windows, written in Python with FastAPI. The phone opens a page from it and sends key presses, touchpad moves and clipboard text over an encrypted WebSocket. The PC replays them as real input.

Anyone who can reach this program could type on my computer, so I treated it as a security project first.

## Who gets in

- **Its own certificate authority.** Public companies don't sign certificates for home addresses. The app makes a small CA, signs one server certificate with it, and never saves the CA key. Nobody can steal that key later and use it to fake other sites to your phone.
- **Two ports with very different powers.** Port 8443 is the app, and it is HTTPS only. Port 8000 is plain HTTP and only shows the setup steps, only while a pairing code is active. It can't reach the keyboard, the token or pairing.
- **Pairing with a code.** The phone trades a random 6 digit code for a long random token of its own. The code works once, expires after 15 minutes, and is cancelled after five wrong guesses, no matter how many devices they come from.
- **One token for each phone.** The PC only saves a SHA-256 fingerprint of each token, so a copy of the list opens nothing. **Phones** in the app shows who is paired and connected. Remove cuts that phone off at once, also in the middle of what it is typing, and the others keep working. A phone that was away for 90 days has to pair again.
- **Lockout without a race.** My first version checked the lockout only before it waited for the guess, so opening 200 connections early got around it. Now it checks again after the wait, and a test repeats that attack.
- **Host and Origin checks.** The app only answers to an IP address, the PC's own name, or names in an optional `allowed_hosts.txt`. That stops DNS rebinding, where a website points its own name at your PC.
- **Pages that only run their own code.** A Content Security Policy lists the fingerprint of every script, so the browser refuses any other one. The pages can't be shown inside another site.

The [threat model](Threat-model.md) lists who could attack it, what stops them, and what does not.

## What a phone can do

- Themes stay on the phone. A photo you choose as a background is never sent to the PC.
- It sends the names of keys and actions, never commands. Unknown names are ignored.
- Force close only ends the app in focus, asks first, and refuses system programs.
- PC Remote doesn't need to run as administrator. It asks for permission only to add its firewall rule, and again to remove it.

## Seeing the screen

- It is off until you turn on **Show my screen on my phone** in the PC Remote window or in the menu of the icon next to the clock. No message from a phone changes that switch.
- While a phone is watching, a small sign stays on top of the PC screen with a **Stop** button. Stop ends the view and turns the switch off. If the sign can't be shown, no picture is sent. You can drag the sign to another place, but not off the screen.
- The pictures go over their own WebSocket (`/screen`) with the same token, lockout and Host and Origin checks. They are JPEG, and PC Remote does not save them.
- The sound works the same way, over a third WebSocket (`/sound`), with the same checks, switch and Stop button. It only starts after someone taps **Sound** on the phone, and then the sign says "Your phone sees and hears this PC".
- It is what the speakers play, taken from Windows (WASAPI loopback) and sent as plain 16 bit sound inside the encrypted connection. The microphone is never used, nothing is saved, and nothing is sent while the PC is locked.
- The PC sends at most two pictures ahead of the phone's answer, skips pictures that did not change, and makes them smaller on a slow connection.
- A tap on the picture puts the pointer at that spot. This only works while the switch is on.

## Updates

- Once a day, PC Remote asks GitHub which version is the latest. It sends nothing about the PC or the phones, but GitHub sees the PC's internet address, like any website does. **Updates** in the app turns this off.
- A new version is only installed after you select **Update**, unless you turn on **Install them automatically**. Then it waits until no phone is connected and the window is closed.
- The file has to come over HTTPS from this project's releases on GitHub. Its size and SHA-256 have to match what GitHub lists for it. The version number inside the file has to be the new one, so nobody can pass off an old version with a known hole as an update. If anything is wrong, the file is deleted and never started.
- A paired phone or the local page can't start an update with a message. Only the PC Remote window and the icon next to the clock can.

## Staying up

On Windows, Python can stop listening for good after a burst of reset connections, so anyone on the Wi-Fi could have taken the server down. `serve.py` works around that, and a test proves it.

## What it changes on your PC

| What | Where |
|---|---|
| The app, the list of phones, certificate and log | `%LOCALAPPDATA%\PC Remote` |
| A firewall rule named `PCRemote` for TCP 8000 and 8443, home network only | Windows Defender Firewall |
| Start at login, a Start menu entry, and an entry in Settings > Apps | Your user account |
| Your network marked as Private, only if it was Public and you said yes | Windows network settings |

**Uninstall** in the app removes the first three, and tells you how to remove the certificate from your iPhone.

## Known limits

- The first time you set up a phone, it downloads the certificate over plain HTTP, because it has nothing to trust yet. Someone actively changing your Wi-Fi traffic in those minutes could swap it. **Page won't open?** in the app shows the real fingerprint so you can compare.
- A paired phone controls your mouse, so it could turn the screen switch on by clicking it on the PC. The sign still appears when someone watches.
- The screen view can't show the lock screen or UAC prompts, and some protected video shows as black.
- Whoever holds an unlocked, paired phone controls your keyboard, and can see your screen while the switch is on. If you lose a phone, remove it in the app.
- If a phone just disappears from the Wi-Fi, a key it was holding stays down for up to about 12 seconds.
- Many idle connections from inside your network can still use up memory.
- It can't type into administrator windows, UAC prompts or the lock screen. That is Windows doing its job.
- Only one Windows user on a PC can use it at a time.
- An update is as safe as the GitHub account it comes from. Whoever takes over that account could publish a bad version.
- Never forward these ports to the internet.

## The code

| File | Job |
|---|---|
| `app/launcher.py` | The window |
| `app/one_window.py` | Keeps it to one window |
| `app/setup_pc.py` | Everything it changes on the PC, and how it is undone |
| `app/updater.py` | Finds, checks and starts updates |
| `app/client.py` | How the window talks to the running app |
| `app/serve.py` | Runs both ports |
| `app/server.py` | Login, pairing and input |
| `app/screen.py`, `app/screen.js` | The screen view, on the PC and on the phone |
| `app/sound.py` | The PC's sound for the phone |
| `app/hdr.py` | The picture of a monitor in HDR mode, with its brightness corrected |
| `app/com.py` | Small helper to talk to Windows, for the sound and HDR |
| `app/certmaker.py` | The CA and the certificate |
| `app/pair.py` | Pairing codes |
| `app/phones.py` | The paired phones and their tokens |
| `app/tray.py` | The icon next to the clock |
| `app/index.html`, `app/setup.html` | The two pages the phone sees |
| `app/wide.css`, `app/themes.js`, `app/theme-details.css`, `app/effects.js`, `app/glass.js` | The layout for a phone on its side, the themes, their special styles, the moving pictures, and Liquid Glass |
