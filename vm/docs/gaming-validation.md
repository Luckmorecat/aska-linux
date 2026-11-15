# Gaming preset VM validation

Validated on 15 November 2026 using a disposable overlay of the previously
accepted minimal Niri guest. Installation, confirmation, reapplication,
configuration rollback, Steam startup, rendering probes and virtual audio were
exercised. The run found a missing GOverlay runtime prerequisite, `which`, which
was added to the `game` manifest and retested through the actual setup runner.

This is an existing-desktop integration test, not a blank-disk installation or
a physical gaming acceptance test. No Steam account was used, so purchased
games, Proton game compatibility and multiplayer were not exercised.

## Image and source

The stopped source image was
`/mnt/aska-playground/aska-linux/niri-fresh-20261115/fresh.qcow2`.
The test image is an independent writable qcow2 overlay at
`/mnt/aska-playground/aska-linux/game-validation-20261115/game.qcow2`.
It retains the source guest's 80 GiB virtual disk, UEFI and Btrfs installation.
The test QEMU process used four vCPUs, 6 GiB RAM, virtual HDA audio, a guest-agent
channel and a loopback-only SPICE console. It used user-mode networking without
an inbound SSH forward. The original image and other VMs were preserved.

The initial virtual GPU used virgl for OpenGL and Lavapipe for Vulkan. A later
cold boot enabled Venus on this disposable VM to test Vulkan forwarding:

```text
-device virtio-vga-gl,hostmem=4G,blob=true,venus=true
-object memory-backend-memfd,id=mem0,size=6G,share=on
-machine memory-backend=mem0
-accel kvm,honor-guest-pat=on
```

Venus exposed `Virtio-GPU Venus (AMD Radeon RX 9060 XT (RADV GFX1200))`.
This remains a virtual graphics path; neither physical GPU preset was installed
in the guest. The [Mesa Venus requirements](https://docs.mesa3d.org/drivers/venus.html)
guided that temporary QEMU configuration. No host packages, driver settings,
network configuration or desktop settings were changed.

The source started with the contents of commit
`390ab2569b7b7b2a474bd0140f74814a4a9ba42d`, then incorporated the `which` dependency
fix and its gaming-guide explanation. Both source archives and SHA256 manifests
were copied to the guest, and every included source file matched its manifest.
The final 141-file source archive SHA256 was
`39321fddbe9745b4954ea89ff1a42a60a426309598fb01edd148a59a88d63380`;
its file-manifest SHA256 was
`5a60af06bb05b1fc0e5b92dca7a42781448ac21cd3292124c66f26af7635e551`.
This validation record and its navigation links were added afterward.

## Installation and lifecycle

1. The real root preview rejected `game` while multilib was disabled, reporting
   the repository prerequisite before creating any pending transaction.
2. Multilib was enabled explicitly in the disposable guest. A full Arch upgrade
   installed the test GPU providers: `lib32-mesa`, `vulkan-swrast` and
   `lib32-vulkan-swrast`. The later Venus test added `vulkan-virtio` and
   `lib32-vulkan-virtio`. These are VM-only providers, not additions to `game`.
3. From a password-authenticated `admin` serial console, the actual runner
   performed non-root preview and interactive apply:

   ```sh
   ./setup.sh --desktop niri --preset vm --preset game --plan
   sudo ./setup.sh --desktop niri --preset vm --preset game --apply
   ```

4. A fresh console login authenticated password-required sudo and completed
   matching `--confirm` and `--verify` operations within the rollback deadline.
5. A second apply followed by explicit `--rollback` succeeded. The six recorded
   pacman, greetd, desktop marker, sudo and personal Niri configuration files
   retained their exact SHA256 values. Installed gaming packages remained, as
   expected for configuration-only rollback.
6. A clean poweroff/restart changed the boot ID and returned to the password
   greeter with no compositor running before login, no installer media, and no
   pending transaction. Selected-profile verification passed after that boot.
7. After the dependency fix, `which` was removed from the test guest and the
   final source was applied again. The actual preset installed it, and a fresh
   console login again confirmed and verified the result.

`mesa-utils`, `lib32-mesa-demos`, `alsa-utils` and their unneeded dependencies
were temporary diagnostic tools. They were removed after the rendering/audio
probes, including the extra `lib32-gtk3` and image libraries introduced by the
32-bit demos. Steam and GOverlay were restarted after this cleanup so those
probe dependencies could not mask their final startup requirements.

Wine, Wine Staging, Winetricks and Protontricks were absent throughout the final
checks. Both `hardware-amd + game` and `hardware-nvidia + game` resolved against
the synchronized Arch package databases using read-only `pacman -Sp`; those
plans do not establish physical driver compatibility.

## Application results

| Check | Observed result |
| --- | --- |
| Steam | Downloaded its normal runtime/client update and displayed its account-name/QR login screen as `admin`; no account authenticated. Startup was retested after diagnostic cleanup. |
| 64-bit Vulkan and MangoHud | A real `vkcube` window rendered with the frame-time overlay on Lavapipe. |
| 32-bit rendering | `es2_info32` established a 32-bit EGL/OpenGL ES context on virgl. `vkgears32` rendered and reported frames with the 32-bit MangoHud overlay. Process mappings confirmed `/usr/lib32/mangohud/libMangoHud.so` and `/usr/lib32/libvulkan_lvp.so`. |
| GOverlay | Initially displayed a false missing-MangoHud warning. Installing `which` removed the warning; the corrected main interface was retested. |
| GameMode | Basic/dual-client, supervisor and client activation checks worked; `gamemoderun sleep 5` activated the daemon. The full self-test returned 255 because the VM has no CPU governor controls. |
| PipeWire/PulseAudio | The regular user's PulseAudio connection reported PipeWire, with the expected virtual HDA sink. |
| ALSA compatibility | `aplay -D default` played a generated tone through `pipewire-alsa`; sink-monitor capture confirmed actual audio flow. |
| Gamescope, plain Wayland backend | With Venus, `gamescope --backend wayland -- vkcube --wsi xcb` displayed the cube. The bounded test was then terminated by its timeout. |
| Gamescope, SDL/MangoApp | Not accepted: Lavapipe lacked `VK_KHR_present_id` and `VK_KHR_present_wait`; Venus attempts with SDL/MangoApp or Wayland/MangoApp logged `vkCreateImage` failures (`-1000158000`) and terminated abnormally. |

The Gamescope results establish one working nested path, not general success
for every backend or overlay combination. The virtual-image failures did not
justify changing physical-machine defaults. Cursor confinement, HDR/VRR and
physical AMD/NVIDIA behavior remain unvalidated. Gamescope also reported its
normal-priority fallback without `CAP_SYS_NICE`; no capability override was
applied.

MangoHud's frame overlay worked, but virtual GPU statistics and CPU temperature
sensors were unavailable. These measurements are smoke-test evidence, not
physical gaming benchmarks.

Both native PipeWire and ALSA playback probes captured 240,000 stereo frames
at 48 kHz. One channel contained 143,760 nonzero samples, RMS 4381.47 and a
measured 440 Hz amplitude of 7999.43. As in the earlier Niri checkpoint,
`pw-record` returned 1 at its requested sample limit with an empty recorder
diagnostic; the decoded PCM establishes the audio result. No host microphone
or host audio was captured.

## GOverlay dependency and startup behavior

The initial guest had no `which` executable. MangoHud itself was installed,
reported `v0.8.4`, and rendered in both architectures. GOverlay invokes the
external `which` command when detecting tools, so its package-presence check
failed. Adding `which` to `packages/presets/game.txt` fixed the actual UI warning.
No separate gaming module or profile was needed.

GOverlay 1.9.4 also downloaded OptiScaler and associated graphics components
into the test user's profile on first launch. Those network downloads happen
inside GOverlay, outside pacman's dependency transaction. No game settings were
saved or applied through its interface. Steam likewise manages downloaded
client/runtime content separately from Aska's package manifest.

## Final state and evidence

The final preset contained thirteen packages. Recorded versions were Steam
`1.0.0.87-3`, Gamescope `3.17.0-1`, MangoHud/lib32-MangoHud `0.8.4-1`, GOverlay
`1.9.4-1`, which `2.25-1`, GameMode `1.8.2-3`, lib32-GameMode `1.8.2-1`, Vulkan
tools `1.4.363.0-1`, PipeWire ALSA `1:1.6.11-1`, OpenAL `1.25.2-2`, GStreamer
base libraries `1.28.9-1` and Liberation fonts `2.1.5-2`. The guest used Linux
`7.3.4-arch1-2`, Niri `26.04-1` and Mesa `1:26.2.7-1`.

Final source/package verification passed, the root password remained locked,
critical services were active, and no failed system units, pending transaction
or active rollback timer remained. The 108-test repository suite also passed
after the dependency fix. No new unit test was added for the package-list change;
the real missing-command/UI reproduction and actual-runner retest provide its
regression evidence.

Ignored `.local/game-validation-20261115/` retains source archives, file hashes,
console records, root/session checks, package-resolution plans, decoded audio
measurements and screenshots. `goverlay-main.png` shows the original false
warning and `goverlay-fixed.png` its removal. `final-steam-login.png` and
`final-goverlay.png` record startup after diagnostic cleanup. The failed and
successful Gamescope paths have separate logs/screenshots.

The test console helper initially crashed without a host display environment;
explicitly selecting the existing display restored its offscreen capture.
That helper failure was not counted as a guest failure. The cold-cycle helper
was interrupted after restarting QEMU; independent agent/QMP checks completed
the boot-ID, greeter and transaction-state verification.

Physical gaming, Steam authentication, actual Proton titles, anti-cheat,
controllers, suspend/resume and monitor behavior remain separate acceptance
work. The test overlay is retained for reproduction and was shut down cleanly
after evidence collection; the original backing image's SHA256 was checked
again for preservation.
