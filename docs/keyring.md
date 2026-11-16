# Shared desktop credential storage

Every Aska desktop includes GNOME Keyring and libsecret through `desktop-core`.
This applies to minimal Hyprland, Waybar, Lucid, minimal Niri and Noctalia.
Base-only, security-only and standalone Chrome selections do not select it.
GNOME's desktop is not required. The keyring service stores secrets requested
by compatible applications; `libsecret` is the client library, and includes
`secret-tool` for deliberate tests. Seahorse is an optional graphical manager.

## Login and password changes

Log in through greetd with your normal account password. The optional
`pam_gnome_keyring.so` authentication hook passes that password directly to
GNOME Keyring; the session hook starts/unlocks it after the normal Arch session
setup. Aska enables the packaged `gnome-keyring-daemon.socket` globally for user
managers, using the distribution's service and D-Bus activation. SSH key login
does not supply a password and does not automatically unlock the keyring.

The Hyprland and Niri portal starter files route the Secret portal to
`gnome-keyring`, alongside their existing screen-sharing and file-chooser
backends. Aska preserves existing personal portal configuration. When updating
an existing profile, add `org.freedesktop.impl.portal.Secret=gnome-keyring` to
its `[preferred]` section, then log out and back in.

On a fresh profile, PAM creates the Login keyring using the login password.
Existing keyrings, passwords and default-collection choices are preserved. If
the default collection is not Login, unlocking Login alone may not make an
application's stored secrets available. Review the default using a keyring
manager; do not delete or replace an existing collection to suppress prompts.

Change your password as your regular user with `passwd`. The managed password
hook uses the old and new authentication tokens to update the Login keyring.
An administrator's password reset, direct password-hash change, or a different
existing keyring password cannot follow this path automatically. Retain the old
keyring password and change it explicitly using a keyring manager. Forgetting
it can make its stored secrets unrecoverable.

Aska never accepts a password argument, writes a password into its configuration,
or provisions a blank-password keyring. PAM hooks are optional: a keyring failure
must not remove the normal password login or sudo recovery route.

## Verify the session

After applying and confirming setup, start a new password-authenticated desktop
session. As the desktop user, without sudo, run:

```sh
aska-keyring-check
```

The command checks the live Secret Service provider and whether its default
collection is unlocked. It does not retrieve, print, create, or unlock secrets.
It reports an absent service, a different provider, a missing default collection
or a locked collection separately. A package check or root `setup.sh --verify`
cannot prove that the user's keyring unlocked: the latter verifies managed PAM
files, the helper, the PAM module and global socket enablement only.

For troubleshooting, inspect the user's service with
`systemctl --user status gnome-keyring-daemon.service` and the greetd journal
with `sudo journalctl -b -u greetd`. Use Seahorse for intentional keyring changes;
it can be installed with a full upgrade, `sudo pacman -Syu seahorse`.

## Applications and protection boundaries

Noctalia uses the default collection for calendar credentials and encryption
keys protecting its persistent clipboard/notification/calendar storage. GNOME
Keyring supplies that backend; Noctalia's own feature settings remain separate.
See [Noctalia Secret Service documentation](https://docs.noctalia.dev/noctalia/v5.5.0/configuration/secret-service/).

Application support still matters. Chrome can select libsecret with
`--password-store=gnome-libsecret`; Chromium documents fallback to basic storage
when the requested backend is unavailable. A successful keyring check does not
prove a particular browser profile uses it or migrate existing browser data.
Git HTTPS needs a compatible credential helper configured separately. This
module does not replace SSH-agent configuration or migrate arbitrary tokens.
See [Chromium's backend documentation](https://chromium.googlesource.com/chromium/src/+/HEAD/docs/linux/password_storage.md).

Screen locking does not lock the keyring. It stays available to applications
while the user session remains active; this module adds no suspend/locker hooks.
An application running with your user privileges can access unlocked secrets.
Keyring encryption complements disk encryption and application isolation.
Back up the encrypted keyring files with your private home backup and retain
their password. See [GNOME's PAM documentation](https://wiki.gnome.org/Projects/GnomeKeyring/Pam)
and [security explanation](https://wiki.gnome.org/Projects/GnomeKeyring/SecurityFAQ).

## Managed configuration and recovery

The module adopts only the known Arch greetd/passwd PAM stacks or its own
configuration. Custom stacks, symlinked managed files, masked global keyring
units and custom Secret Service activation overrides require review before
application. A provider selected elsewhere in an existing user's environment
is also detected by the session check; Aska does not remove it automatically.

Managed files are `/etc/pam.d/greetd`, `/etc/pam.d/passwd` and
`/usr/local/bin/aska-keyring-check`. The pending setup transaction saves their
previous contents and the global keyring socket enablement. Rollback restores
these settings, preserving personal keyrings. Package installation and secrets
created by applications are outside configuration rollback. Start a new login
session after changes; Aska does not restart existing user managers or kill
their keyring services. Review PAM `.pacnew` files during upgrades, preserving
both the upstream authentication policy and the optional keyring hooks.

See [fresh-install VM validation](../vm/docs/keyring-validation.md) for the
tested login, password-change, persistence, portal and recovery behavior.
