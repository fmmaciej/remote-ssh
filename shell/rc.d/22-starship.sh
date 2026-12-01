# shellcheck shell=bash

ensure_this_file_sourced

case $- in
  *i*) ;;
  *) return 0 ;;
esac

have starship || return 0

if [[ -n "${REMOTE_SSH_DOTFILES_PACKAGES:-}" ]] && remote_ssh_dotfiles_has_package starship; then
  export STARSHIP_CONFIG="$REMOTE_SSH_DOTFILES_DIR/packages/starship/.config/starship.toml"
elif [[ -f "$REMOTE_DOTS_DIR/starship.toml" ]]; then
  export STARSHIP_CONFIG="$REMOTE_DOTS_DIR/starship.toml"
fi

case "${BASH_VERSION:+bash}${ZSH_VERSION:+zsh}" in
  bash)
    eval "$(starship init bash)"
    ;;
  zsh)
    eval "$(starship init zsh)"
    ;;
esac
