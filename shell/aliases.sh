# shellcheck shell=bash

ensure_this_file_sourced

alias rcrc='source "$REMOTE_SHELL_DIR/rc.sh"'

alias rhelp='remote-ssh guide'

alias rssh="cd ~/.local/share/remote-ssh"

alias l="ls"
alias ..="cd .."
alias ...="cd ../.."
alias ....="cd ../../.."

if have eza; then
  alias ls="eza"
  alias ll="eza -alF --group-directories-first"
  alias la="eza -a --group-directories-first"
else
  alias ll="ls -alF"
  alias la="ls -A"
fi

if have nvim; then
  alias nvim='command nvim -u ${REMOTE_DOTS_DIR}/vimrc'
  alias vim='command nvim -u ${REMOTE_DOTS_DIR}/vimrc'
elif have vim; then
  alias vim='command vim -u ${REMOTE_DOTS_DIR}/vimrc'
fi

have ripgrep && alias rg="ripgrep"
have yazi && alias y="yazi"
if have tmux; then
  if [[ -n "${REMOTE_SSH_DOTFILES_PACKAGES:-}" ]] && remote_ssh_dotfiles_has_package tmux; then
    remote_ssh_dotfiles_tmux() {
      local config_home="$REMOTE_SSH_DOTFILES_DIR/packages/tmux"
      local remaining="$config_home" source_home='' char
      # tmux source-file treats its argument as a glob, even when quoted.
      while [[ -n "$remaining" ]]; do
        char="${remaining:0:1}"
        case "$char" in \\|\*|\?|\[|\]) source_home="$source_home\\" ;; esac
        source_home="$source_home$char"
        remaining="${remaining:1}"
      done
      if [[ ! -r "$config_home/.tmux.conf" ]]; then
        printf 'remote-ssh tmux: cannot read %s\n' "$config_home/.tmux.conf" >&2
        return 1
      fi
      DOTFILES_TMUX_HOME="$source_home" REMOTE_SSH_TMUX_SHELL="$REMOTE_BIN_DIR/remote-ssh" \
        command tmux -L remote-ssh -f "$config_home/.tmux.conf" "$@"
    }
    alias tmux=remote_ssh_dotfiles_tmux
  else
    alias tmux='tmux -f "$REMOTE_DOTS_DIR/tmux.conf"'
  fi
fi

alias f2='find . -mindepth 1 -maxdepth 2 -not -path "./.git*" -print'
