# Claude Pet 🐾

<p align="center"><img src="docs/pet-walk.gif" width="190" alt="pet walking on the desktop"/></p>

**Turn your real pet into a desktop companion.** Snap a photo or a short video — fully-offline
AI matting (Apple's Vision framework, the same tech behind "lift subject" in Photos) cuts your
pet out and puts it on your Mac desktop, where it breathes, walks around, eats, sleeps — and
watches your [Claude Code](https://claude.com/claude-code) sessions work.

> **Not affiliated with or endorsed by Anthropic.** "Claude" is a trademark of Anthropic PBC.
> This community project only talks to the Claude Code CLI you already have installed;
> the pet itself is 100% offline — no accounts, no API keys, no telemetry.

## Features

- 🎬 **Animated pet from your photos/videos** — six activity slots (idle / walk / eat / sleep /
  play / happy). Upload a jpg/heic/mp4/mov per slot; on-device AI matting makes the background
  transparent in seconds. No cloud, no queue, no cost. Solid-color-background GIF/WebM are
  chroma-keyed automatically instead.
- 🚶 **Desktop wandering** — the pet strolls across your screen on its own, playing its walk
  animation and turning around; it pauses while you drag it or when it falls asleep.
- 🤖 **Claude Code integration** (optional) — a gear spins over its head while a session is
  running; it celebrates with confetti when work finishes; it hops and sends a notification
  when Claude is waiting for your reply. Click the pet to see all sessions and continue any
  conversation right from the panel.
- 🍗 **Tamagotchi-style care** — feed it, pet it, play ball, put it to sleep; hunger / mood /
  energy decay over time and it levels up with XP.
- 🖼 **3D models too** — ships with rigged fox & parrot; import your own `.glb/.gltf`
  (e.g. from image-to-3D tools like Tripo).
- 🧹 **Battle-tested transparency** — software compositing plus a multi-layer defense
  (seamless double-buffered surface rebuilds, presentation watchdog, lock-screen handling)
  against the classic "white ghost" artifacts of transparent WebEngine windows on macOS.

<p align="center"><img src="docs/menu.png" width="330" alt="care menu"/></p>
<table align="center">
  <tr>
    <td align="center"><img src="docs/panel.png" width="330" alt="Claude sessions panel"/></td>
    <td align="center"><img src="docs/slots.png" width="330" alt="activity-slot editor"/></td>
  </tr>
  <tr>
    <td align="center" width="360"><sub><b>Click the pet → session panel</b>: see which Claude sessions are running / waiting for you, in real time; continue chats inline</sub></td>
    <td align="center" width="360"><sub><b>🎬 Activity-slot editor</b>: one photo/video per action, matted on-device with live ✅ progress</sub></td>
  </tr>
</table>
<p align="center"><img src="docs/matting-demo.png" width="540" alt="photo in, transparent pet out"/></p>

## Install

1. Download the latest `ClaudePet-*.dmg` from [Releases](../../releases) (~216 MB — that's QtWebEngine)
2. Drag it into Applications
3. The app is unsigned: on first launch **right-click the app → Open → Open**
   (one time only), or run `xattr -cr "/Applications/Claude Pet.app"`

Requirements: macOS 14+ (AI matting uses the system Vision subject-lift API; macOS 13 runs
but without photo/video matting). Apple Silicon recommended. Claude Code is optional and only
needed for the session-watching features.

## Quick start

1. **Right-click the pet** → care menu (single-click = session panel, double-click = pet it, drag = move)
2. My Models → **🎬 Animated Pet** → upload a photo/video per activity slot (tap ↻ if the
   orientation comes out wrong)
3. Leave **🚶 Wander** on and let it roam while you code

## Run from source

```bash
git clone https://github.com/Sabrina-creater/claude-pet && cd claude-pet
./run.sh          # creates .venv, installs PySide6 + Pillow + pyobjc, launches
```

Package a standalone .app/.dmg: `./packaging/build-mac.sh` (PyInstaller; includes a fix for
PyInstaller misplacing QtWebEngine's Helpers/Resources inside the framework bundle).

## Privacy

Everything runs locally. The session panel only **reads** `~/.claude/projects/*.jsonl`
transcripts on your disk; matting runs on the Apple Neural Engine via the Vision framework.
The app makes zero network requests.

## License & credits

Code: MIT (see [LICENSE](LICENSE)). Third-party assets and what's *not* bundled (and why):
[NOTICE.md](NOTICE.md), [web/assets/README.md](web/assets/README.md).

---

📖 [中文文档 (full Chinese docs)](README.md)
