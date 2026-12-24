# Knightmare Arcade — Core License Audit

Verified against upstream/libretro sources, Dec 23, 2026. **Not legal
advice** — a pre-release audit so the sellable build never ships a core it
has no right to sell. Re-verify the exact pinned core builds (and their
bundled sub-components) before any commercial release, and get counsel
before charging money.

Primary source: libretro's own license summary,
<https://docs.libretro.com/development/licenses/> — it explicitly lists
the non-commercial cores and states they "may not be sold, nor may they
be used in a commercial product or activity without copyright holders'
approval."

## The three models, in order of legal cleanliness

1. **Shell + server only (current model).** Arcade ships no cores; the
   user installs RetroArch and downloads cores themselves. No core
   license attaches to our code at all. Sellable today.
2. **Embedded sellable cores (below).** Ship only GPL/MPL/MIT/ISC cores,
   meet each obligation. Sellable with source-offer discipline.
3. **Embedded non-commercial cores.** Snes9x / Genesis Plus GX /
   PicoDrive in a paid product = license violation without written
   permission from each copyright holder. Never ship this.

## Per-core verdicts

| System | Core | License | Sell in a paid product? | Obligations / notes |
|---|---|---|---|---|
| SNES | **Snes9x** (all variants: 2002/2005/2010/Current) | Snes9x license — **non-commercial** | **NO** | "Freeware for PERSONAL USE only. Commercial users should seek permission of the copyright holders first." Commercial use expressly includes charging for software derived from it, bundling it in commercial game bundles, and using it to promote a commercial product. |
| SNES | **bsnes** (incl. bsnes-mercury, bsnes 2014) | GPLv3 | Yes, with GPL duties | Accuracy/performance profiles; heavier than Snes9x — test on 32-bit Fire Stick. Beetle bsnes is GPLv2 (Mednafen fork). |
| SNES | ares | ISC (permissive) | Yes | Most permissive SNES option, but no maintained libretro core and very heavy; a native port is a project, not a drop-in. |
| NES | **FCEUmm** | GPLv2 | Yes, with GPL duties | Broad mapper coverage. |
| NES | **Nestopia** | GPLv2 | Yes, with GPL duties | More accurate, slightly heavier. Mesen (GPLv3) is another option. |
| GB/GBC | **Gambatte** | GPLv2 | Yes, with GPL duties | |
| GB/GBC | **SameBoy** | MIT | Yes | Cleanest GB option — notice only. Verify boot-ROM handling in the exact build before shipping. |
| GBA | **mGBA** | MPL-2.0 | Yes | File-level copyleft: publish source of MPL-covered files (incl. modifications), keep notices; the rest of the app may stay proprietary. Easiest copyleft to live with. |
| Genesis | **Genesis Plus GX** | **Non-commercial** | **NO** | On libretro's non-commercial list. Bundles some LGPL/BSD/CC0 parts, but the core as a whole is non-commercial. |
| Genesis | **PicoDrive** | MAME-style **non-commercial** | **NO** | ⚠️ Corrects the earlier plan note ("may need PicoDrive GPL") — PicoDrive is *also* non-commercial. It does not fix Genesis. |
| Genesis | **BlastEm** | GPLv3 (or later) | Yes, with GPL duties | Recommended Genesis replacement: highly accurate, libretro core exists, MS/GG/MD/CD/32X. Verify armeabi-v7a build + performance on Fire Stick; Sega CD BIOS is user-supplied. |
| Genesis | ClownMDEmu | AGPLv3 | Yes, with AGPL duties | AGPL adds network-use source offer; fine for a local app, but GPL BlastEm is simpler. |
| N64 | **Mupen64Plus-Next** | GPLv2-or-later per core repos; libretro docs list Mupen64Plus as GPLv3 | Yes, with GPL duties | ⚠️ Version discrepancy across sources — audit the exact build's components (GLideN64, ParaLLEl-RDP is MIT, cxd4 is CC0) and comply with the strictest applicable terms. |
| PSX | **PCSX ReARMed** | GPLv2 | Yes, with GPL duties | Fast on ARM; BIOS user-supplied, never bundled. |
| PSX | **Beetle PSX** (Mednafen) | GPLv2 | Yes, with GPL duties | More accurate, much slower; better fit for PC than Fire Stick. Strict BIOS naming. |
| Jaguar | **Virtual Jaguar** | GPLv3 | Yes, with GPL duties | Current libretro core embeds boot ROM/CD BIOS images — verify rights in those embedded images for a commercial build, or require user-supplied BIOS. |

## What the obligations actually require

- **GPLv2 / GPLv3 cores:** you may charge money. In exchange, anyone who
  receives the binary must be able to get the complete corresponding
  source of the GPL components (including your modifications and build
  scripts), with license notices intact and no extra restrictions.
  GPLv3 additionally bars locking the user out of installing modified
  versions on their device (anti-tivoization) — relevant on locked-down
  TV sticks; sideloadable builds are the safe shape.
  - ⚠️ **Linking question:** loading GPL cores as separate `.so` modules
    via the MIT-licensed libretro API into a proprietary frontend is the
    common industry shape, but whether the combined work must be GPL is
    genuinely debated. Safest postures, in order: (a) cores downloaded
    by the user, not shipped (model 1); (b) publish the frontend source
    under GPLv3 too; (c) process isolation. Decide deliberately, with
    counsel, before embedding — do not drift into it.
- **MPL-2.0 (mGBA):** publish source of the MPL files you ship/modify,
  keep notices; proprietary frontend is explicitly fine.
- **MIT / ISC (SameBoy, ares, libretro API):** keep the copyright/license
  notice. Nothing else.
- **AGPLv3 (ClownMDEmu):** GPL duties plus source offer to network users.
- **Non-commercial (Snes9x, Genesis Plus GX, PicoDrive):** no sale, no
  paid bundle, no use promoting a paid product, without written
  permission from the copyright holders. "The app is free, the server is
  paid" style splits around these cores are exactly what their licenses
  are written to catch — don't.

## Recommended sellable embedded set

| System | Ship this | Why |
|---|---|---|
| SNES | bsnes (performance profile) | GPLv3; only viable libretro SNES core we may sell. Perf-test on stick first. |
| NES | Nestopia (or FCEUmm) | GPLv2 either way. |
| GB/GBC | SameBoy | MIT — zero copyleft. |
| GBA | mGBA | MPL-2.0 — frontend stays proprietary. |
| Genesis | BlastEm | GPLv3; replaces *both* non-commercial Sega cores. |
| N64 | Mupen64Plus-Next | GPL; pin + audit components. |
| PSX | PCSX ReARMed | GPLv2; ARM-fast. |
| Jaguar | Virtual Jaguar | GPLv3; resolve embedded-BIOS question. |

Personal/free builds may keep using Snes9x + Genesis Plus GX via
RetroArch (model 1) — the restriction is on *selling*, not on Adam's
own TVs.

## Beyond cores (already tracked, restated for the release gate)

- **ROMs/BIOS:** never bundled, hosted, or linked. User-supplied only.
- **Cover art:** libretro-thumbnails art is fetched per-user and cached
  locally; a commercial release needs an art-source review
  (user-supplied art / licensed metadata API / placeholder-first).
- **Trademarks:** console names used nominatively only; no manufacturer
  logos; stylized console art. Trademark review before launch.
- **RetroArch itself:** GPLv3 — we ship none of its code in the shell;
  if that ever changes, its duties attach.

## Sources

- Libretro license summary + non-commercial list:
  <https://docs.libretro.com/development/licenses/>
- Snes9x license text (non-commercial / personal use):
  <https://en.wikipedia.org/wiki/Snes9x>
- bsnes/higan GPLv3: <https://emulation.gametechwiki.com/index.php/Bsnes>
- ares ISC: <https://emulation.gametechwiki.com/index.php/Ares>
- BlastEm GPLv3 / ClownMDEmu AGPLv3:
  <https://docs.libretro.com/library/clownmdemu/>
- Beetle PSX GPLv2: <https://docs.libretro.com/library/beetle_psx/>
- Virtual Jaguar GPLv3: <https://docs.libretro.com/library/virtual_jaguar/>
- Gambatte GPL-2.0 / SameBoy MIT / mGBA MPL-2.0 / FCEUmm + Nestopia
  GPLv2 / Mupen64Plus-Next + PCSX ReARMed GPL: libretro summary above,
  cross-checked against distro package metadata (Alpine) and core docs.
