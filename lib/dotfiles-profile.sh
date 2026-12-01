# shellcheck shell=bash

# Read the package names first; publish nothing for a malformed manifest.
remote_ssh_dotfiles_profile_packages() {
  local line='' package selected
  local -a packages=()
  while IFS= read -r line || [[ -n "$line" ]]; do
    package="${line%%#*}"
    package="${package#"${package%%[![:space:]]*}"}"
    package="${package%"${package##*[![:space:]]}"}"
    [[ -n "$package" ]] || continue
    if [[ ! "$package" =~ ^[a-z0-9]+(-[a-z0-9]+)*$ ]]; then
      printf 'remote-ssh: invalid package in profiles/linux-remote: %s\n' "$package" >&2
      return 1
    fi
    for selected in ${packages[@]+"${packages[@]}"}; do
      if [[ "$selected" == "$package" ]]; then
        printf 'remote-ssh: duplicate package in profiles/linux-remote: %s\n' "$package" >&2
        return 1
      fi
    done
    packages+=("$package")
  done
  if [[ -z "${packages[0]-}" ]]; then
    printf 'remote-ssh: profiles/linux-remote selects no packages.\n' >&2
    return 1
  fi
  printf '%s\n' "${packages[@]}"
}

# Read from a Git tree so the manifest and newly selected packages need not
# be in the worktree yet. Return the directories for cone-mode sparse checkout.
remote_ssh_dotfiles_profile_paths_at() {
  local checkout="$1" revision="$2" entry manifest packages package
  local -a paths=(profiles)
  entry="$(git -C "$checkout" ls-tree "$revision" -- profiles/linux-remote)" || return 1
  case "$entry" in
    '100644 blob '*|'100755 blob '*) ;;
    *)
      printf 'remote-ssh: expected a regular profiles/linux-remote in %s at %s.\n' \
        "$checkout" "$revision" >&2
      return 1 ;;
  esac
  manifest="$(git -C "$checkout" cat-file blob "$revision:profiles/linux-remote")" || return 1
  packages="$(remote_ssh_dotfiles_profile_packages <<< "$manifest")" || return 1
  while IFS= read -r package; do
    if [[ "$(git -C "$checkout" cat-file -t "$revision:packages/$package" 2>/dev/null)" != tree ]]; then
      printf 'remote-ssh: profiles/linux-remote selects a missing package: %s\n' "$package" >&2
      return 1
    fi
    paths+=("packages/$package")
  done <<< "$packages"
  printf '%s\n' "${paths[@]}"
}

# Cone-mode narrowing may remove ignored files in tracked directories. Root
# files and direct children of packages/ are retained by the cone.
remote_ssh_dotfiles_sparse_safe() {
  local checkout="$1"; shift
  local directory file rest tracked status
  local -a excluded=(':(glob)*/**' ':(exclude,glob)packages/*')
  for directory; do excluded+=(":(exclude,literal)$directory/"); done
  while IFS= read -r -d '' file; do
    if [[ -z "$file" ]]; then
      IFS= read -r -d '' status || return 1
      return "$status"
    fi
    directory="${file%%/*}"
    if [[ "$directory" == packages ]]; then
      rest="${file#packages/}"
      directory="packages/${rest%%/*}"
    fi
    tracked="$(git -C "$checkout" ls-files -- ":(literal)$directory/")" || return 1
    if [[ -n "$tracked" ]]; then
      printf 'remote-ssh: cannot narrow sparse checkout with ignored local files in %s/%s.\n' \
        "$checkout" "$directory" >&2
      return 1
    fi
  done < <(
    status=0
    git -C "$checkout" ls-files -z --others --ignored --exclude-standard -- "${excluded[@]}" ||
      status=$?
    printf '\0%s\0' "$status"
  )
  return 1
}

remote_ssh_dotfiles_has_package() {
  local package="$1"
  [[ $'\n'"${REMOTE_SSH_DOTFILES_PACKAGES:-}"$'\n' == *$'\n'"$package"$'\n'* ]]
}
