from __future__ import annotations

import fnmatch
import shlex
import shutil
import stat
import subprocess
import sys
import textwrap
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

DEV_DIR = Path(__file__).resolve().parents[1]
if str(DEV_DIR) not in sys.path:
    sys.path.insert(0, str(DEV_DIR))

RUNTIME_BASHES = tuple(
    dict.fromkeys(
        str(Path(path).resolve())
        for path in ("/bin/bash", shutil.which("bash"))
        if path and Path(path).is_file()
    )
)


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup(
        "navi-skim", "offline tests with pinned navi and skim binaries"
    )
    group.addoption("--navi-bin", help="Absolute path to the pinned navi executable")
    group.addoption("--skim-bin", help="Absolute path to the pinned sk executable")


@pytest.fixture(params=RUNTIME_BASHES, ids=lambda path: str(path))
def runtime_bash(request: pytest.FixtureRequest) -> str:
    """Select explicitly, including env-bash children, rather than trusting PATH."""
    return str(request.param)


@dataclass
class IsolatedEnv:
    home: Path
    bin_dir: Path
    env: dict[str, str]


@dataclass
class ToolStateEnv:
    home: Path
    config_dir: Path
    bin_dir: Path
    opt_dir: Path
    external_dir: Path
    env: dict[str, str]


@pytest.fixture(scope="session")
def repo_dir() -> Path:
    return Path(__file__).resolve().parents[2]


def public_test_env() -> dict[str, str]:
    """Minimal public process context; callers supply synthetic HOME and paths."""
    return {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C", "TZ": "UTC"}


@pytest.fixture
def isolated_env(tmp_path: Path) -> IsolatedEnv:
    home = tmp_path / "home"
    bin_dir = tmp_path / "bin"
    xdg_config_home = home / ".config"
    xdg_state_home = home / ".local" / "state"

    home.mkdir(parents=True)
    bin_dir.mkdir(parents=True)
    xdg_config_home.mkdir(parents=True)
    xdg_state_home.mkdir(parents=True)

    # Tests accept public runtime context explicitly. Ambient application and
    # credential variables must never enter a child or its failure traceback.
    env = public_test_env()
    env.update(
        {
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(xdg_config_home),
            "XDG_STATE_HOME": str(xdg_state_home),
            "GIT_CONFIG_GLOBAL": str(home / ".gitconfig"),
            "GIT_CONFIG_NOSYSTEM": "1",
            # General rc/guide tests may reference the real public checkout;
            # identity reads are opt-in only in synthetic ROOT/DOTS fixtures.
            "REMOTE_SSH_ENABLE_GIT_SESSION_IDENTITY": "0",
            "INSTALL_PREFIX": str(home / ".local/opt"),
            "INSTALL_BIN_DIR": str(home / ".local/bin"),
            "PATH": f"{bin_dir}:/usr/bin:/bin",
        }
    )

    return IsolatedEnv(home=home, bin_dir=bin_dir, env=env)


@pytest.fixture
def tool_env(isolated_env: IsolatedEnv) -> ToolStateEnv:
    config_dir = Path(isolated_env.env["XDG_CONFIG_HOME"])
    opt_dir = isolated_env.home / "opt"
    external_dir = isolated_env.home / "external"

    opt_dir.mkdir()
    external_dir.mkdir()

    env = isolated_env.env | {
        "INSTALL_PREFIX": str(opt_dir),
        "INSTALL_BIN_DIR": str(isolated_env.bin_dir),
        "PATH": f"{isolated_env.bin_dir}:/usr/bin:/bin",
    }

    return ToolStateEnv(
        home=isolated_env.home,
        config_dir=config_dir,
        bin_dir=isolated_env.bin_dir,
        opt_dir=opt_dir,
        external_dir=external_dir,
        env=env,
    )


def run_cmd(
    args: Sequence[str | Path],
    *,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(arg) for arg in args],
        cwd=str(cwd) if cwd is not None else None,
        env=dict(env) if env is not None else None,
        text=True,
        capture_output=True,
        check=False,
    )


def run_remote_ssh(
    repo_dir: Path,
    args: Sequence[str],
    *,
    env: Mapping[str, str],
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    return run_cmd(["bash", repo_dir / "bin" / "remote-ssh", *args], cwd=cwd, env=env)


def require_git() -> None:
    if shutil.which("git") is None:
        pytest.skip("git is required")


def require_zsh() -> None:
    if shutil.which("zsh") is None:
        pytest.skip("zsh is required")


# Exact implementation-owned public additions while the feature is untracked.
# Unknown untracked and ignored files are never fixture inputs.
PUBLIC_RUNTIME_ADDITIONS = (
    "lib/dotfiles-profile.sh",
    "tools/lib/managed.lib.sh",
    "tools/lib/commands/list.sh",
    "tools/lib/commands/check/environment.sh",
    "tools/lib/commands/check/render.sh",
    *(
        f"tools/lib/managed/{name}.sh"
        for name in (
            "state",
            "lock",
            "inventory",
            "migration",
            "journal",
            "recovery",
            "install",
            "uninstall",
            "update",
            "continue-update",
        )
    ),
)


def copy_public_tree(repo: Path, relative: str, destination: Path) -> None:
    """Copy tracked public inputs and exact owned additions, never local config."""
    tracked = subprocess.run(
        [
            shutil.which("git") or "/usr/bin/git",
            "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
            "-C",
            str(repo),
            "ls-files",
            "-z",
            "--",
            relative,
        ],
        text=True,
        capture_output=True,
        check=True,
        env=public_test_env()
        | {
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_OPTIONAL_LOCKS": "0",
        },
    ).stdout.split("\0")
    base = Path(relative)
    destination.mkdir(parents=True, exist_ok=True)
    for name in sorted(set(tracked) | set(PUBLIC_RUNTIME_ADDITIONS)):
        if not name or any(
            fnmatch.fnmatch(part, pattern)
            for part in Path(name).parts
            for pattern in (
                "*.local",
                ".env*",
                "*.env",
                ".aws",
                ".ssh",
                "credentials*",
                "secrets*",
                "__pycache__",
                ".venv",
                ".git",
                ".pytest_cache",
                ".mypy_cache",
                ".ruff_cache",
            )
        ):
            continue
        path = Path(name)
        if base != Path(".") and base not in path.parents:
            continue
        source = repo / path
        if not source.exists() and not source.is_symlink():
            continue
        target = destination / path.relative_to(base)
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_symlink():
            target.symlink_to(source.readlink())
        else:
            shutil.copy2(source, target)


def copy_repo_for_git_setup(repo_dir: Path, tmp_path: Path) -> Path:
    repo_copy = tmp_path / "repo"
    copy_public_tree(repo_dir, ".", repo_copy)
    return repo_copy


def run_git_setup(
    repo_dir: Path, *, env: Mapping[str, str]
) -> subprocess.CompletedProcess[str]:
    return run_remote_ssh(repo_dir, ["git", "setup"], env=env)


def run_ssh_setup(
    repo_dir: Path, *, env: Mapping[str, str]
) -> subprocess.CompletedProcess[str]:
    return run_remote_ssh(repo_dir, ["ssh", "setup"], env=env)


def run_setup(
    repo_dir: Path, *, env: Mapping[str, str]
) -> subprocess.CompletedProcess[str]:
    return run_remote_ssh(repo_dir, ["setup"], env=env)


def git_config(
    args: Sequence[str],
    *,
    env: Mapping[str, str],
) -> subprocess.CompletedProcess[str]:
    return run_cmd(["git", "config", *args], env=env)


def prepare_minimal_remote_tree(repo_dir: Path, root: Path) -> Path:
    remote = root / "remote"
    (remote / "lib").mkdir(parents=True)
    (remote / "bin").mkdir()
    (remote / "shell" / "rc.d").mkdir(parents=True)

    shutil.copy2(repo_dir / "lib" / "guards.sh", remote / "lib" / "guards.sh")
    shutil.copy2(repo_dir / "lib" / "helpers.sh", remote / "lib" / "helpers.sh")
    shutil.copy2(repo_dir / "shell" / "env.sh", remote / "shell" / "env.sh")
    shutil.copy2(repo_dir / "shell" / "aliases.sh", remote / "shell" / "aliases.sh")
    shutil.copy2(repo_dir / "shell" / "rc.sh", remote / "shell" / "rc.sh")
    return remote


def assert_ok(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode == 0, (
        f"exit={result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )


def assert_failed(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode != 0, (
        f"expected command to fail\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )


def init_git_repo(path: Path, *, env: Mapping[str, str]) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    result = run_cmd(["git", "init", "-q"], cwd=path, env=env)
    assert_ok(result)
    return path


def write_git_user_local(
    dots_dir: Path,
    *,
    name: str = "Session User",
    email: str = "session@example.com",
) -> Path:
    path = dots_dir / "git" / "user.local"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        textwrap.dedent(
            f"""
            [user]
                name = {name}
                email = {email}
            """
        ).lstrip(),
        encoding="utf-8",
    )
    return path


def output_of(result: subprocess.CompletedProcess[str]) -> str:
    return result.stdout + result.stderr


def write_executable(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content).lstrip(), encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_fake_runme_git(bin_dir: Path) -> None:
    write_executable(
        bin_dir / "git",
        r"""
        #!/usr/bin/env bash
        if [[ -n "${RUNME_GIT_LOG:-}" ]]; then
          printf 'git %s\n' "$*" >>"$RUNME_GIT_LOG"
        fi

        if [[ "${1:-}" == "-C" && "${3:-}" == "fetch" && "${4:-}" == "--depth" && "${5:-}" == "1" && "${6:-}" == "origin" && -n "${7:-}" ]]; then
          exit 0
        fi

        if [[ "${1:-}" == "-C" && "${3:-}" == "checkout" && "${4:-}" == "--force" && "${5:-}" == "--detach" && "${6:-}" == "FETCH_HEAD" ]]; then
          exit 0
        fi

        if [[ "${1:-}" == "-C" && "${3:-}" == "rev-parse" && "${4:-}" == "--abbrev-ref" && "${5:-}" == "--symbolic-full-name" && "${6:-}" == "@{upstream}" ]]; then
          printf '%s\n' "${FAKE_UPSTREAM:-origin/main}"
          exit 0
        fi

        if [[ "${1:-}" == "-C" && "${3:-}" == "fetch" && "${4:-}" == "origin" && "${5:-}" == "main" ]]; then
          exit "${FAKE_FETCH_EXIT:-0}"
        fi

        if [[ "${1:-}" == "-C" && "${3:-}" == "reset" && "${4:-}" == "--hard" && "${5:-}" == "${FAKE_UPSTREAM:-origin/main}" ]]; then
          exit "${FAKE_RESET_EXIT:-0}"
        fi

        if [[ "${1:-}" == "-C" && "${3:-}" == "ls-files" && "${4:-}" == "--others" && "${5:-}" == "--exclude-standard" ]]; then
          if [[ -n "${FAKE_UNTRACKED:-}" ]]; then
            printf '%s\n' "$FAKE_UNTRACKED"
          fi
          exit 0
        fi

        printf 'unexpected git args: %s\n' "$*" >&2
        exit 99
        """,
    )


def write_fake_update_git(bin_dir: Path) -> None:
    write_executable(
        bin_dir / "git",
        r"""
        #!/usr/bin/env bash
        if [[ "${1:-}" == "-C" ]]; then
          shift 2
        fi

        case "${1:-}" in
          pull)
            printf 'unexpected git pull\n' >&2
            exit 99
            ;;
          fetch)
            if [[ -n "${FAKE_GIT_LOG:-}" ]]; then
              printf 'git fetch %s %s\n' "${2:-}" "${3:-}" >>"$FAKE_GIT_LOG"
            fi
            exit "${FAKE_FETCH_EXIT:-0}"
            ;;
          reset)
            if [[ "${2:-}" == "--hard" ]]; then
              if [[ -n "${FAKE_GIT_LOG:-}" ]]; then
                printf 'git reset --hard %s\n' "${3:-}" >>"$FAKE_GIT_LOG"
              fi
              exit "${FAKE_RESET_EXIT:-0}"
            fi
            ;;
          ls-files)
            if [[ "${2:-}" == "--others" && "${3:-}" == "--exclude-standard" ]]; then
              if [[ -n "${FAKE_GIT_LOG:-}" ]]; then
                printf 'git ls-files --others --exclude-standard\n' >>"$FAKE_GIT_LOG"
              fi
              if [[ -n "${FAKE_UNTRACKED:-}" ]]; then
                printf '%s\n' "$FAKE_UNTRACKED"
              fi
              exit 0
            fi
            ;;
          clean)
            printf 'unexpected git clean\n' >&2
            exit 99
            ;;
          rev-parse)
            case "${2:-}" in
              --is-inside-work-tree)
                printf 'true\n'
                exit 0
                ;;
              HEAD)
                printf '%s\n' "${FAKE_LOCAL_HEAD:-local-head}"
                exit 0
                ;;
              --abbrev-ref)
                if [[ "${FAKE_NO_UPSTREAM:-0}" == "1" ]]; then
                  exit 1
                fi
                printf '%s\n' "${FAKE_UPSTREAM:-origin/main}"
                exit 0
                ;;
            esac
            ;;
          symbolic-ref)
            printf '%s\n' "${FAKE_BRANCH:-main}"
            exit 0
            ;;
          ls-remote)
            if [[ "${FAKE_LS_REMOTE_FAIL:-0}" == "1" ]]; then
              printf 'network down\n' >&2
              exit 128
            fi
            printf '%s\trefs/heads/main\n' "${FAKE_REMOTE_HEAD:-${FAKE_LOCAL_HEAD:-local-head}}"
            exit 0
            ;;
        esac

        printf 'unexpected git args: %s\n' "$*" >&2
        exit 99
        """,
    )


def write_fake_ssh_add(bin_dir: Path, output: str, exit_code: int = 0) -> None:
    write_executable(
        bin_dir / "ssh-add",
        f"""
        #!/usr/bin/env bash
        printf '%s\\n' {shlex.quote(output)}
        exit {exit_code}
        """,
    )


def write_fake_ssh(bin_dir: Path, output: str, exit_code: int) -> None:
    write_executable(
        bin_dir / "ssh",
        f"""
        #!/usr/bin/env bash
        printf '%s\\n' {shlex.quote(output)} >&2
        exit {exit_code}
        """,
    )


def write_expected_tools(tool_env: ToolStateEnv, tools: Sequence[str]) -> Path:
    path = tool_env.config_dir / "remote-ssh" / "expected-tools"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(tools) + "\n", encoding="utf-8")
    return path


def make_managed_tool(
    tool_env: ToolStateEnv,
    tool: str,
    version: str,
    *,
    binary: str | None = None,
    link_name: str | None = None,
    content: str | None = None,
) -> Path:
    binary_name = binary or tool
    symlink_name = link_name or binary_name
    release_dir = tool_env.opt_dir / f"{tool}-{version}"
    executable = release_dir / binary_name

    write_executable(
        executable,
        content or f"#!/usr/bin/env bash\nprintf {shlex.quote(binary_name)}\n",
    )
    mark_managed_release(release_dir, tool, version, executable=binary_name)
    link = tool_env.bin_dir / symlink_name
    if link.exists() or link.is_symlink():
        link.unlink()
    link.symlink_to(executable)
    return executable


def mark_managed_release(
    release_dir: Path,
    tool: str,
    version: str,
    *,
    executable: str | None = None,
    layout: str = "binary",
) -> None:
    executable = executable or tool
    if not (release_dir / executable).exists():
        write_executable(release_dir / executable, "#!/bin/sh\nexit 0\n")
    (release_dir / ".remote-ssh-release").write_text(
        f"format=1\ntool={tool}\nversion={version}\nlayout={layout}\nexecutable={executable}\n"
    )


def make_external_tool(
    tool_env: ToolStateEnv,
    name: str,
    *,
    content: str | None = None,
) -> Path:
    executable = tool_env.external_dir / name
    write_executable(
        executable,
        content or f"#!/usr/bin/env bash\nprintf {shlex.quote(name)}\n",
    )
    return executable


def prepare_runme_checkout(install_dir: Path, output_file: Path) -> None:
    install_dir.joinpath(".git").mkdir(parents=True)
    remote_ssh = install_dir / "bin" / "remote-ssh"
    quoted_output = shlex.quote(str(output_file))
    write_executable(
        remote_ssh,
        f"""
        #!/usr/bin/env bash
        printf '%s\\n' "$@" >{quoted_output}
        """,
    )


@pytest.fixture
def engine(repo_dir: Path, isolated_env: IsolatedEnv, runtime_bash: str):
    # Lazy import keeps this optional focused fixture out of unrelated tests.
    from managed_fixture import make_engine

    return make_engine(repo_dir, isolated_env, runtime_bash)
