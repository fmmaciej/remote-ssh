# shellcheck shell=bash

# Ustawienia środowiska dla sesji remote-ssh.

# remote-ssh/shell/
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

# remote-ssh/
REMOTE_ENV_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

REMOTE_BIN_DIR="$REMOTE_ENV_DIR/bin"
REMOTE_DOTS_DIR="$REMOTE_ENV_DIR/dots"
REMOTE_LIB_DIR="$REMOTE_ENV_DIR/lib"
REMOTE_SHELL_DIR="$REMOTE_ENV_DIR/shell"

export REMOTE_ENV_DIR REMOTE_BIN_DIR REMOTE_DOTS_DIR REMOTE_LIB_DIR REMOTE_SHELL_DIR

# shellcheck disable=SC1091
[ -f "$REMOTE_LIB_DIR/guards.sh" ] && . "$REMOTE_LIB_DIR/guards.sh"

# shellcheck disable=SC1091
[ -f "$REMOTE_LIB_DIR/helpers.sh" ] && . "$REMOTE_LIB_DIR/helpers.sh"

if [ -f "$REMOTE_SHELL_DIR/config.lib.sh" ]; then
  # shellcheck disable=SC1091
  . "$REMOTE_SHELL_DIR/config.lib.sh"
  remote_ssh_config_load
fi

# Read by the tmux and Starship hooks later in shell startup.
# shellcheck disable=SC2034
REMOTE_SSH_DOTFILES_PACKAGES=''
if [[ -n "${REMOTE_SSH_DOTFILES_DIR:-}" ]]; then
  # shellcheck source=/dev/null
  . "$REMOTE_LIB_DIR/dotfiles-profile.sh"
  __remote_ssh_dotfiles_manifest="$REMOTE_SSH_DOTFILES_DIR/profiles/linux-remote"
  if [[ -f "$__remote_ssh_dotfiles_manifest" && -r "$__remote_ssh_dotfiles_manifest" &&
        ! -L "$__remote_ssh_dotfiles_manifest" ]]; then
    # shellcheck disable=SC2034
    REMOTE_SSH_DOTFILES_PACKAGES="$(
      remote_ssh_dotfiles_profile_packages < "$__remote_ssh_dotfiles_manifest"
    )" || :
  else
    printf 'remote-ssh: cannot read the dotfiles profile at %s\n' "$__remote_ssh_dotfiles_manifest" >&2
  fi
  unset __remote_ssh_dotfiles_manifest
fi

# Bootstrap wrzuca rzeczy tutaj
path_prepend "$HOME/.local/bin"

# Skrypty z repo (helpery do ssh, tmux, itp.)
path_prepend "$REMOTE_BIN_DIR"

export PATH
