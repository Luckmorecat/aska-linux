# Lucid and Docker on fresh Arch

On 29 November 2026, a fresh x86-64 Arch QEMU/KVM guest installed the
working-tree CLI, logged into Lucid after a cold boot, and ran a Docker
container through password-authenticated sudo.

## Candidate and guest

The package was `aska-cli-0.2.0-1`, built from the working tree based on
`9b00ab890d1781e59b9e4253d413970b74f1d242`, including the uncommitted
installer fixes and Docker preset. All 122 source hashes in its build manifest
matched the checkout. The package SHA-256 was
`be51fb7e415d6426ba310ffc66ee59011f05e758b1e4324907e1177cccd4abcb`.

The guest used a new 40 GiB overlay of the official
`Arch-Linux-x86_64-cloudimg-20261101.620452.qcow2`, verified against the
recorded SHA-256. Before setup, the guest had no Aska state, managed account,
desktop, or Docker installation. It booted kernel `7.3.6-arch1-1` after a
full Arch upgrade. Setup ran from the root serial console using the packaged
`aska setup --user clitest --desktop lucid --preset docker --apply`.

An earlier disposable run was stopped during a slow upstream Lucid download.
For the completed fresh run, makepkg read the pinned source archive from its
cache, verified SHA-256 `53f662731ee81ebb3048027a46c81d1e8e59840fca693bc166828d01bfcf23e5`,
and built Lucid in the guest. The guest installed the other packages normally.

## Cold boot

The guest powered off and its QEMU process exited. Starting from the installed
disk changed the boot ID from `545d90ff-4c6f-40d9-b4c6-007c6f46067e` to
`ba3346f4-dc51-47bc-804c-c9f3be19f7a2`.

| Check | Observed result |
| --- | --- |
| Graphical password login | greetd opened an active Wayland session for `clitest`. Hyprland reported no configuration errors, Lucid's user service was active, and the default keyring was unlocked. |
| Console login and sudo | A separate serial password login succeeded. After `sudo -k`, the account authenticated with its password and `sudo id -u` returned `0`. |
| Installed selection | `aska verify` passed for Lucid and Docker. The guest ran Lucid 1.21-2 and Hyprland 0.57.2-2. |
| Container runtime | Docker 29.10.1 and containerd 2.4.2 were active and persistently enabled. The Docker socket was active. Compose 5.8.1 and Buildx 0.39.1 responded. A local image built from guest files ran on Docker's default network and printed the expected marker. |

A further cold login verified four mapped Quickshell surfaces belonging to the
Lucid session. The 1280×800 screenshot `lucid-rendered.png` shows the panel,
dock, and wallpaper. Rollback matched the baseline again after this check.

## Rollback

A pacman post-transaction hook captured the package-supplied service states
before Aska configured them. The earlier pre-install snapshot also recorded
which units were absent. Completed rollback retained installed packages and
restored the following baseline exactly.

| Resource | Before configuration and after rollback |
| --- | --- |
| Docker, containerd, Docker socket, Bluetooth, greetd | Disabled and inactive |
| `getty@tty1.service` | Enabled and active |
| Default boot target | `graphical.target` |
| GNOME Keyring user socket | Globally enabled |

A second apply started with Docker, containerd, and the Docker socket enabled
only under `/run`. Both daemons were inactive and only the socket was
listening. Rollback reproduced that snapshot exactly. After another poweroff
and start, all three units were disabled and inactive, the Docker socket path
was absent, and login and sudo still worked. Boot ID was
`d1197ea5-e4f1-425b-9599-37cc1c297fc3`.

Local evidence is under the ignored `.local/lucid-docker-cached-20261129/`
directory. The run exercised a local container on the default bridge.
Registry pulls, published-port reachability, and physical hardware were
outside this test.
