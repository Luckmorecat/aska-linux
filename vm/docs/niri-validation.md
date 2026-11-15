# Fresh Niri desktop validation

Validated on 15 November 2026 in two independent fresh Arch VMs, using
`--desktop niri --preset vm` and `--desktop niri-noctalia --preset vm`.
No repository integration fix or selected-profile package change was needed.

## Installation and source

Each guest started with a new blank 80 GiB qcow2 disk on the external USB SSD,
UEFI, four vCPUs, 4 GiB RAM, KVM, virtio-vga-gl/virgl at 1280×800, virtual HDA
sound and a dedicated guest-agent channel. Host QEMU was `11.1.1`, with
virglrenderer `1.3.0` and SPICE GTK `0.42`. Existing desktop guests, disks and
historical evidence were preserved. Host desktop, network and storage settings
were unchanged; no host packages were installed. SPICE and installer-only SSH
forwards bound exclusively to loopback, on separate ports for each guest.

The existing November Arch ISO was checked again against release fingerprint
`3E80CA1A8B89F69CBA57D98A76A5EF9054449A5C`, with a valid detached signature.
Its SHA256 was
`01bcdcf01af2f7d58f2794899c834770d25c9bfc945bd092b32bb66672a4a216`.
Repository `vm/install/partition-vm.sh --erase-empty-vm-disk`,
`install-base.sh --preset vm` and chroot configuration installed each base.
Installer key access was not copied into the installed account. Both bases
first booted without installer media, Aska state, desktop packages or OpenSSH.

The source snapshot was commit `86b3c243204c0977d181401f72ee328e63d458d6`.
The Git source archive SHA256 was
`340476e2fff485377477037c0b3e3b014c493b7887ed818a543b1260caccb032`;
the regular-file SHA256 manifest digest was
`a00d2de5cc138142c3ffd09008d8612ac6ce976f6fb17f56e8897d2b4e44bd75`.
Guest files were checked against that manifest. This validation changes only
documentation; all 95 operational files were also checked against the final
workspace manifest, whose SHA256 was
`c43d67d2f03f3a0ef4c3fdd82fa623925cfa5c8fc48bf7489b07227d695c6e33`.

From a password-authenticated local `admin` console, each guest ran the
following with its selected desktop, followed by graphical password login and
a new local password login with password-required sudo:

```sh
./setup.sh --desktop niri --preset vm --plan
sudo ./setup.sh --desktop niri --preset vm --apply
sudo ./setup.sh --desktop niri --preset vm --confirm
sudo ./setup.sh --desktop niri --preset vm --verify
```

The second guest substituted `niri-noctalia` in all four commands. Confirmation
completed within the transaction deadline. No installed SSH access was used.

## Results

| Check | Minimal Niri | Niri with Noctalia |
| --- | --- | --- |
| Native validation | `niri validate` passed | `niri validate` and `noctalia config validate` passed |
| Password login | Tuigreet started Niri; no autologin | Same greeter started Niri and native Noctalia; no autologin |
| Shell ownership | Swayidle and MATE polkit services; no rich shell | Native Noctalia; no standalone lock, idle or MATE agent |
| Keyboard/UI | Super+Enter opened Kitty | Super+Enter opened Kitty; Super+D opened the launcher |
| Manual lock | Super+L acquired Swaylock; one wrong password rejected by PAM, correct password unlocked | Super+L acquired the native lock; one wrong password showed authentication failure, correct password unlocked |
| Logind lock | `loginctl lock-session` acquired the lock, correct password unlocked | Same, using Noctalia's lock |
| Before-sleep policy | Swayidle held a sleep-delay inhibitor; configured `-w` and `swaylock -f` | Noctalia held a sleep-delay inhibitor, with lock-before-suspend enabled |
| Graphical authorization | MATE prompt authenticated harmless `pkexec /usr/bin/id`, returning uid 0 | Native Noctalia prompt authenticated the same action, returning uid 0 |
| Virtual audio | Generated tone played and sink-monitor PCM captured | Same |
| Screen sharing | Real browser and GNOME portal choices produced twelve consumed monitor frames | Same |
| Cold boot | Clean poweroff/restart changed boot ID; media absent and greeter appeared without a compositor before authentication | Same |
| Final checks | Native config, selected-profile verification and critical services passed; no failed units, pending transaction, rollback timer or TCP listeners | Same |

The configured idle policies were inspected: minimal Niri locks after 300 seconds
and powers monitors off after 600; Noctalia locks after 600 and powers monitors
off after 660. The full idle deadlines and suspend/resume were not timed or
exercised. The before-sleep result establishes configuration and actual inhibitor
ownership, not a completed suspend/resume cycle.

No Hyprland, Hyprland portal, Waybar, Mako, Fuzzel, Quickshell or Chrome was
selected or installed. Minimal Niri excluded Noctalia; the rich guest excluded
Swaylock, Swayidle and MATE polkit. GNOME's portal dependencies pulled OpenSSH
through `gcr-4` in both desktops. It remained disabled and inactive, with no
provisioned account keys or listening TCP sockets. Package presence is distinct
from enabling remote access.

## Media evidence and temporary tools

Each audio probe generated a three-second 440 Hz stereo WAV, played it with
`pw-play`, and recorded five seconds from the selected virtual HDA **sink
monitor**, not a microphone. Each recording contained 240,000 frames at 48 kHz,
143,760 nonzero samples in one channel, RMS 4381.47 and measured 440 Hz amplitude
7999.43. Playback exited successfully. `pw-record` exited 1 at its requested
sample limit with empty diagnostic output; the decoded PCM and tone measurement
establish the audio-flow result. Physical speaker quality remains untested.

A temporary GIO/PipeWire client displayed the GNOME chooser and opened the
portal-granted remote, but its mapped-memory consumer could not negotiate with
stable Niri 26.04's DMA-BUF stream. This was a probe limitation, not evidence of
an Aska failure. Upstream describes the later shared-memory fallback in
[Niri issue 455](https://github.com/niri-wm/niri/issues/455).

For actual frame consumption, official Arch Chromium `157.0.8103.38-1` ran as
`admin` with its sandbox intact, using only these validation flags:

```sh
chromium --ozone-platform=wayland --no-first-run --no-default-browser-check \
  --disable-background-networking \
  --user-data-dir=/home/admin/.local/state/aska-browser-validation \
  http://127.0.0.1:8765
```

A temporary loopback-only page required a real button click for
`getDisplayMedia({video: true, audio: false})`. The browser's Entire Screen
choice and GNOME's monitor chooser were accepted explicitly. The page consumed
twelve `requestVideoFrameCallback` frames, drew actual video into a canvas,
measured the RGB bytes and saved a PNG from that granted stream. Both tracks
reported `displaySurface: monitor`, 1280×800 and 30 fps. Minimal Niri recorded
36,850,799 nonzero RGB bytes (FNV32 `6c9cac3a`); Noctalia recorded 36,848,891
(FNV32 `225c6d38`). Niri's journal also recorded successful BGRx DMA-BUF
negotiation and transition to Streaming.

Chromium and its five new dependencies (`double-conversion`, `libxss`, `minizip`,
`simdutf`, `ttf-liberation`) were removed afterward. The exact package-name sets
matched the saved pre-probe baselines before cold boot. No validation package
was added to an Aska manifest. No host audio or microphone was captured.

## Versions and retained evidence

Both guests used Linux `7.3.4-arch1-2`, Niri `26.04-1`, Kitty `0.50.0-1`, Mesa
`26.2.7-1`, PipeWire `1.6.11-1`, WirePlumber `0.5.19-1`, portal frontend
`1.22.1-2`, GNOME portal `51.0-1`, GTK portal `1.15.3-2` and Xwayland Satellite
`0.8.3-1`. Minimal Niri used Swaylock `1.8.6-1`, Swayidle `1.9.1-1` and MATE
polkit `1.28.1-4`; the rich guest used native Noctalia `5.5.0-1`.

Ignored `.local/niri-validation/{niri,niri-noctalia}/` contains the actual
`cold-greeter.png`, `desktop.png`, `locked.png`, `share-chooser.png`,
`browser-portal-chooser.png` and `shared-frame.png` screenshots, plus console,
PAM, native validation, media, package cleanup, source and cold-cycle records.
Noctalia's `launcher.png` and `lock-rejected.png` show its native UI. The minimal
lock image shows an unsubmitted dummy keystroke so the normal indicator remains
visible; its PAM log records the actual incorrect-password rejection.
Credentials are private and excluded from Git. Both guests were shut down
cleanly after final checks; disks are retained at:

- `/mnt/aska-playground/aska-linux/niri-fresh-20261115/fresh.qcow2`
- `/mnt/aska-playground/aska-linux/niri-noctalia-fresh-20261115/fresh.qcow2`

The existing 103-test repository suite passed. No new regression test was
added because validation found no Aska code defect. This record proves the
specified virtual hardware and package versions. Physical GPUs, output quality,
multiple monitors, hardware suspend/resume, Bluetooth and Wi-Fi remain outside
its scope. A GTK file chooser was not separately exercised in this run.
