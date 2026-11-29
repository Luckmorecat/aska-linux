# Docker

The optional `docker` preset installs Arch's `docker`, `docker-compose`, and
`docker-buildx` packages, then enables and starts the Docker and containerd
system services. It requires only `base` and works with any desktop or without
one. Preview and apply it with your existing desktop and other presets:

```sh
aska setup --user alex --desktop niri --preset docker --plan
sudo aska setup --user alex --desktop niri --preset docker --apply
sudo aska setup --user alex --desktop niri --preset docker --verify
```

Replace `alex` and `niri` with your managed account and desktop. For a machine
without a desktop, omit `--desktop niri`.

Use the system daemon through password-protected sudo:

```sh
sudo docker info
sudo docker compose version
sudo docker buildx version
sudo docker run --rm hello-world
```

The last command downloads an image and runs a container; setup verification
only queries the local daemon and plugin versions, without pulling images or
creating containers. Verification explicitly targets `/run/docker.sock` rather
than a personal remote Docker context.

Aska does not add users to the `docker` group. Membership grants
[root-level privileges](https://docs.docker.com/engine/install/linux-postinstall/#manage-docker-as-a-non-root-user)
and would bypass the primary account's password-protected sudo policy.
Rootless Docker is outside this preset's scope. Existing daemon configuration,
images, containers, volumes, and personal CLI settings remain user-managed.

## Published ports and the firewall preset

Docker's bridge networking manages its own firewall rules. Published container
ports can [bypass UFW filtering](https://docs.docker.com/engine/network/packet-filtering-firewalls/#docker-and-ufw),
including when the `security` preset is selected. UFW's host policy does not
guarantee that Docker-published services are private. This preset does not add
custom Docker/UFW filtering rules or disable Docker's network rules.

For a local development service, bind published ports explicitly to loopback,
for example `-p 127.0.0.1:8080:80`, or `127.0.0.1:8080:80` in a Compose
`ports` entry. Review the network policy separately when exposing a container
to other machines.

## Recovery and validation

Masked Docker, Docker socket, or containerd units require manual review before
apply. Setup saves the prior enablement and activity of all three units for
rollback, including runtime-only enablement and an independently active Docker
socket. Recovery can stop the runtime and interrupt containers. Rollback covers
systemd unit state. Package upgrades, images, volumes, daemon networking, and
workloads require separate recovery.

Omitting `docker` on a later apply does not uninstall it or disable its services.
The [fresh Arch VM validation](../vm/docs/lucid-docker-validation.md) covers
installation alongside Lucid, a local container after a cold boot, and rollback
of both disabled and runtime-only units. External reachability of published
ports still needs separate validation.
