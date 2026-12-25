# Threat model

What I protect: control of the keyboard and mouse, the clipboard, and the picture and sound of the PC. Whoever gets those can do anything the user can do.

What I trust: Windows, the user's own account on the PC, and phones the user paired.

## Who could attack it

| Attacker | What they could try | What stops it |
|---|---|---|
| Someone on the same Wi-Fi | Read the traffic | TLS for everything except the setup steps, which hold no secret |
| | Guess the pairing code | Five wrong guesses cancel it, counted across all devices. That is 5 chances in 1,000,000 |
| | Guess a token | 256 random bits, and a lockout after five wrong tries |
| | Open many connections before the lockout counts | Checked again after every wait, and at most 30 waiting connections from one address |
| | Fill the disk through the log | The log is limited to two files of 1 MB |
| A website the user visits | Connect to the PC from the browser (cross site WebSocket) | Origin check, and it has no token |
| | Point its own name at the PC (DNS rebinding) | Host check on every request |
| | Show the page in a hidden frame and steal taps | `frame-ancestors 'none'` |
| Someone with a stolen or old phone | Use its token | Remove it in the app. It is cut off at once. Unused phones stop working after 90 days |
| Someone who gets a copy of the files on the PC | Take a token | Only SHA-256 fingerprints are saved |
| | Sign certificates for other sites | The CA key is never saved |
| | Pretend to be this PC to a phone | **Not stopped.** The server key is in the user's folder, because the server has to start by itself |
| Someone between the PC and GitHub | Swap an update for another program | HTTPS to GitHub only, also after a redirect, and the SHA-256 has to match |
| | Offer an old version with a known hole as new | The version number inside the file is checked too |
| Someone who takes over the GitHub account | Publish a bad update | **Not stopped.** Automatic updates are off unless the user turns them on |
| Another Windows user on the PC | Ask the app to quit, or list and remove phones | That needs a key from the user's own folder |

## What it does not stop

- **Malware on the PC.** A program that runs as the user can already type and read the screen without PC Remote.
- **A paired phone in the wrong hands.** Until it is removed, it has full control. It could even click the screen switch on. The sign on the PC still appears.
- **An attacker who changes the Wi-Fi traffic during the first setup.** The certificate comes over plain HTTP that one time. The app shows its real fingerprint to compare.
- **Someone on the network who only wants to be a nuisance.** Many open connections can slow the app down.

## How it is checked

The tests in `tests/` repeat the attacks: 200 early guesses at the pairing code, 20 early wrong tokens, DNS rebinding, bursts of reset connections, damaged lists of phones, changed and outdated update files, and a phone that is removed while it watches the screen.
