# Claude Pet 🐾

<p align="center"><img src="docs/pet-walk.gif" width="190" alt="pet walking on the desktop"/></p>

**Turn your real pet into a desktop companion.** Snap a photo or a short video — fully-offline
AI matting (Apple's Vision framework, the same tech behind "lift subject" in Photos) cuts your
pet out and puts it on your Mac desktop, where it breathes, walks around, eats, sleeps — and
watches both [Claude Code](https://claude.com/claude-code) and Codex sessions work.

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
- 🤖 **Claude Code + Codex session manager** (optional) — one local view for both providers,
  with provider filters, the actual model, live status, history, and originating channel.
  Click a card to focus its original VS Code workspace and reopen the exact session in Claude/Codex App, VS Code, or Terminal. The pet spins
  a gear while AI is working, celebrates when work finishes, and notifies you when it needs you.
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
    <td align="center" width="360"><sub><b>Click the pet → AI sessions</b>: filter Claude/Codex, see model, status, and channel, then jump back to the exact App, VS Code, or Terminal session</sub></td>
    <td align="center" width="360"><sub><b>🎬 Activity-slot editor</b>: one photo/video per action, matted on-device with live ✅ progress</sub></td>
  </tr>
</table>
<p align="center"><img src="docs/matting-demo.png" width="540" alt="photo in, transparent pet out"/></p>

## Install

1. Download the latest `ClaudePet-*.dmg` from [Releases](../../releases) (~130 MB, mostly QtWebEngine)
2. Drag it into Applications
3. The app is unsigned: on first launch **right-click the app → Open → Open**
   (one time only), or run `xattr -cr "/Applications/Claude Pet.app"`

Requirements: macOS 14+ (AI matting uses the system Vision subject-lift API; macOS 13 runs
but without photo/video matting). Apple Silicon recommended. Claude Code and Codex CLI are
independently optional; neither is required for the desktop-pet features.

### Upgrading to v1.5.2

1. Choose **检查更新** (Check for Updates) in the tray, or download [v1.5.2](https://github.com/Sabrina-creater/claude-pet/releases/tag/v1.5.2). For a manual upgrade, quit the old pet and replace the App in Applications. Keep your local settings, imported assets and wake queue.
2. Open **唤醒 → 安装 / 修复** (Wake → Install / Repair). This release supports Claude Code **2.1.270** and retains **2.1.263** compatibility; other versions need a matching pet adapter.
3. Once the original VS Code requests finish and drafts are saved, run **Developer: Reload Window**. Keep the original Claude tab open, use **检查原页** (Check Original Page), then enable monitoring as needed.

If you previously disabled Claude Code's **Auto Update** for a temporary downgrade, re-enable it. Long-term version pinning or downgrading is not required; compatibility updates belong in Claude Pet. See the [release notes and validation scope](https://github.com/Sabrina-creater/claude-pet/releases/tag/v1.5.2).

## Quick start

1. **Right-click the pet** → care menu (single-click = session panel, double-click = pet it, drag = move)
2. My Models → **🎬 Animated Pet** → upload a photo/video per activity slot (tap ↻ if the
   orientation comes out wrong)
3. Leave **🚶 Wander** on and let it roam while you code

## Resume after quota recovery (experimental in v1.5.2)

Open the pet's session panel → **唤醒** (Wake) to enable monitoring. It is off by default.
For Claude VS Code, click **安装 / 修复** (Install / Repair), then run **Developer: Reload
Window** in the original VS Code window and keep the original Claude tab open. Claude Pet
v1.5.2 selects an adapter for Claude extension **2.1.270** or **2.1.263**, verifies the
vendor file hashes and backs up the original files. It uses the original page's send
function and Claude channel, so background sending needs neither keyboard focus nor
Accessibility permission.

Upgrade Claude Code normally, then update Claude Pet, run **Install / Repair** and reload
the original VS Code window. Pinning or downgrading Claude Code is not required. An unknown
extension version needs a new Claude Pet adapter; the installer refuses to guess private
interfaces or overwrite unrecognized files. Future versions are not automatically compatible.

Explicit quota failures enter a persistent queue. At the estimated reset time, the pet
checks the original session, page and idle state, and submits a continuation through that
page. Existing drafts and attachments are preserved; manual progress
cancels the old request. An uncertain submission is held for review instead of being resent.
Codex account limits are read through the local CLI; no quota-reset credits are redeemed.

Keep the pet, original client and original tab running, and keep the Mac awake. Claude VS
Code supports background sending while locked; system sleep pauses execution. Other App / VS
Code channels still use Accessibility and require an unlocked desktop. Automatic sending to
terminal tabs is not included. A real macOS screen-lock test passed on 2026-09-09 with Claude
Pet v1.5.1 and Claude extension 2.1.263: the original session received one background request
and replied about five seconds later,
while the screen remained locked. Session, page and channel IDs were unchanged. The full
quota-reset cycle and other clients still need validation.
See the [implementation and validation notes](docs/ai-quota-wakeup-design.md).

## Run from source

```bash
git clone https://github.com/Sabrina-creater/claude-pet && cd claude-pet
./run.sh          # creates .venv, installs PySide6 + Pillow + pyobjc, launches
```

Package a standalone .app/.dmg: `./packaging/build-mac.sh` (PyInstaller; includes a fix for
PyInstaller misplacing QtWebEngine's Helpers/Resources inside the framework bundle).

## Privacy

Session scanning only **reads** Claude files under `~/.claude` and Codex's local read-only
index/rollouts under `~/.codex`; matting runs through Apple's Vision framework. Queue state and
logs stay on the Mac. Codex quota checks use the local CLI to query the account. When enabled,
wakeup messages are sent by the original client to its AI provider. The app also checks GitHub
for updates; there is no telemetry.

## License & credits

Code: MIT (see [LICENSE](LICENSE)). Third-party assets and what's *not* bundled (and why):
[NOTICE.md](NOTICE.md), [web/assets/README.md](web/assets/README.md).

---

📖 [中文文档 (full Chinese docs)](README.md)
