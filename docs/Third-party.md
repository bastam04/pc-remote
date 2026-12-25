# Third party software

`PC-Remote.exe` contains these projects. Thank you to everyone who works on them. The exact versions are in [requirements.txt](../app/requirements.txt).

| Project | License |
|---|---|
| Python | PSF-2.0 |
| FastAPI, pydantic, pydantic_core, anyio, h11, six, annotated-types, annotated-doc, typing-inspection | MIT |
| uvicorn, Starlette, websockets, click, idna, pyperclip, segno, pycparser | BSD-3-Clause |
| cryptography | Apache-2.0 or BSD-3-Clause |
| cffi | MIT-0 |
| Pillow | MIT-CMU |
| typing_extensions | PSF-2.0 |
| pynput, pystray | LGPL-3.0 |

pynput and pystray are used without changes. You can replace them with your own versions: change them in `app/requirements.txt` and [build the app](Run-from-source.md#build-the-app).

The app is packed with PyInstaller, which allows this for programs under any license.

The music in the demo video is played with recorded notes from the VCSL and VSCO 2 CE libraries, both CC0.
