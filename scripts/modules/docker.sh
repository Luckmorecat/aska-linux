#!/usr/bin/env bash

module_docker_plan() {
  printf '  - Install Docker Engine, Compose and Buildx; enable Docker and containerd.\n'
  printf '  - Use sudo docker for the system daemon at /run/docker.sock.\n'
  if has_step firewall; then
    printf '  - Docker-published ports bypass UFW; bind local development ports to 127.0.0.1 explicitly.\n'
  fi
}

module_docker_preflight() {
  [[ $1 == privileged ]] || return 0
  local unit status result
  for unit in containerd.service docker.socket docker.service; do
    result=0
    status=$(systemctl is-enabled "$unit") || result=$?
    case "$result:$status" in
      0:enabled|0:enabled-runtime|1:disabled|4:not-found) ;;
      *:masked|*:masked-runtime) die "Review masked $unit before enabling Docker" ;;
      *) die "Cannot determine restorable enablement for $unit (status '$status', exit $result)" ;;
    esac
  done
}

module_docker_backup() {
  # Docker requires its socket and can activate containerd. Restore Docker
  # before containerd so an independently stopped runtime stays stopped.
  save_unit docker.socket start
  save_unit docker.service start
  save_unit containerd.service start
}

module_docker_configure() {
  systemctl enable --now containerd.service docker.service
}

module_docker_cli() {
  # Verify the local system daemon even when the caller uses a remote context,
  # TLS settings, or a pinned API version for their personal Docker commands.
  env -u DOCKER_HOST -u DOCKER_CONTEXT -u DOCKER_TLS -u DOCKER_TLS_VERIFY \
    -u DOCKER_CERT_PATH -u DOCKER_API_VERSION \
    docker --host unix:///run/docker.sock "$@"
}

module_docker_verify() {
  local unit enabled
  for unit in containerd.service docker.service; do
    enabled=$(systemctl is-enabled "$unit") && [[ $enabled == enabled ]] ||
      die "$unit must be persistently enabled"
    module_unit_report "$unit" active
  done
  module_unit_report docker.socket active
  module_docker_cli info >/dev/null
  module_docker_cli compose version
  module_docker_cli buildx version
}
