# --- common.py ---
"""
Shared configuration and helpers for the toolsets of this package.

All settings come from one JSON config: a file whose path is given with the MCP_TOOLS_CONFIG environment
variable, or the JSON itself in MCP_TOOLS_CONFIG_JSON, for a client that keeps the config in its memory and writes
no file. The config is loaded when this module is first imported, before any toolset, so that every toolset sees
exactly the same project folder, forbidden paths and output limit.
"""
import fnmatch
import inspect
import json
import os
import re
import subprocess
from pathlib import Path

from .locations import USER_CONFIG_PATH, default_backup_folder

# --- Constants & Config ---

# On Windows, every program the tools run gets no console window: a server started by a windowed client (one without
# a console) otherwise opened a new console window on top for each command, test run and git call. The output is
# captured either way. Zero elsewhere, where the flag does not exist.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

CONFIG_ENV_VAR = "MCP_TOOLS_CONFIG"
# The config itself as JSON, instead of a file: a client such as Local Fox gives it for a temporary project, where
# nothing is written into the project folder. There is no file then that the AI could change.
CONFIG_JSON_ENV_VAR = "MCP_TOOLS_CONFIG_JSON"
CONFIG_KEYS = {"project_dir", "forbidden_paths", "max_output_chars", "gitignore_path", "command_registry", "command_suggestions", "allowed_paths", "read_only_files", "ignored_dirs", "backup_folder", "disabled_toolsets", "disabled_tools", "instructions_file"}
USER_CONFIG_KEYS = {"ollama_api_key"}
# Settings that were renamed or moved, with what to do instead, shown when an old config uses them
MOVED_SETTINGS = {
    "commands_config": "it is now called 'command_registry'",
    "ollama_api_key": f"it belongs in the user config file {USER_CONFIG_PATH}, so that it is not committed with the project",
}
# The toolsets, each a module of this package, and their tools, in the order they are served.
# Used to check the disabled_toolsets and disabled_tools settings before any toolset is imported.
TOOLSETS = {
    "filesystem": ["write_file", "edit_file", "read_file_with_metadata", "read_image",
                   "move_file", "delete_file", "restore_file", "get_tools_config"],
    "outline": ["get_outline"],
    "search": ["search_text_in_files", "search_files_by_pattern", "search_relevant_files"],
    "git": ["get_git_diff", "get_git_history"],
    "commands": ["list_available_commands", "run_predefined_command", "suggest_command"],
    "web": ["web_search", "web_fetch"],
}
DEFAULT_MAX_OUTPUT_CHARS = 40000
MIN_MAX_OUTPUT_CHARS = 2000
PROTECTED_FILE_NAMES = {".mcp.json"}  # MCP server configuration, never accessible regardless of forbidden_paths
# Folder names the map and search tools skip at any depth, unless the tools config sets its own ignored_dirs
DEFAULT_IGNORED_DIRS = {
    "node_modules", ".git", "__pycache__", "dist", "build", ".next",
    ".venv", "venv", "env", ".pytest_cache", ".idea", ".vscode",
    "target", "out", ".mypy_cache", ".ruff_cache"
}

# Languages of fenced code blocks by file type, for syntax highlighting where responses are shown as Markdown
CODE_LANGUAGES = {
    ".py": "python", ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".jsx": "jsx",
    ".ts": "typescript", ".tsx": "tsx", ".md": "markdown", ".json": "json", ".css": "css", ".scss": "scss",
    ".html": "html", ".xml": "xml", ".yml": "yaml", ".yaml": "yaml", ".toml": "toml", ".sql": "sql",
    ".sh": "bash", ".ps1": "powershell", ".bat": "batch", ".cmd": "batch", ".rs": "rust"
}

# --- Config Loading ---

def _load_config() -> tuple[Path | None, str, dict]:
    """
    Loads the config from the file named by MCP_TOOLS_CONFIG, or from the JSON given in MCP_TOOLS_CONFIG_JSON.
    Returns the file (None for a config given as JSON), the name of the config's source for messages, and the config.
    Raises an error if neither or both are set, the file does not exist, the config is not a JSON object, contains
    unknown settings or has no project_dir, so that the server never starts with a wrong configuration. A config
    given as JSON has no folder that a relative project_dir could be relative to, so its project_dir must be absolute.
    """
    raw_path = os.getenv(CONFIG_ENV_VAR)
    raw_json = os.getenv(CONFIG_JSON_ENV_VAR)
    if raw_path and raw_json:
        raise RuntimeError(f"Both '{CONFIG_ENV_VAR}' and '{CONFIG_JSON_ENV_VAR}' are set. Set only one: the path of the tools config file, or the config itself as JSON.")
    if raw_json:
        path, source = None, f"The tools config of {CONFIG_JSON_ENV_VAR}"
        try:
            config = json.loads(raw_json)
        except json.JSONDecodeError as e:
            raise ValueError(f"{source}: not valid JSON: {e}") from e
    else:
        if not raw_path:
            raise RuntimeError(f"Environment variable '{CONFIG_ENV_VAR}' is not set. Set it in .mcp.json to the path of the tools config file.")
        path = Path(raw_path).resolve()
        source = str(path)
        if not path.is_file():
            raise FileNotFoundError(f"{CONFIG_ENV_VAR}: config file not found: {path}")
        with open(path, "r", encoding="utf-8") as f:
            config = json.load(f)
    if not isinstance(config, dict):
        raise ValueError(f"{source}: the config file must contain a JSON object." if path else f"{source}: the config must be a JSON object.")
    moved = sorted(set(config) & set(MOVED_SETTINGS))
    if moved:
        raise ValueError(f"{source}: '{moved[0]}' is no longer a setting of the tools config file: {MOVED_SETTINGS[moved[0]]}.")
    unknown = set(config) - CONFIG_KEYS
    if unknown:
        raise ValueError(f"{source}: unknown settings {sorted(unknown)}. Valid settings: {sorted(CONFIG_KEYS)}.")
    if config.get("project_dir") in (None, ""):
        raise ValueError(f"{source}: 'project_dir' is required.")
    if path is None and (not isinstance(config["project_dir"], str) or not Path(config["project_dir"]).is_absolute()):
        raise ValueError(f"{source}: 'project_dir' must be an absolute path, as the config is not in a file that it could be relative to.")
    return path, source, config

def _load_user_config() -> dict:
    """
    Loads the user config file, or returns an empty dict if it does not exist. Raises an error if it is
    not a JSON object or contains unknown settings, as the tools config file does.
    """
    if not USER_CONFIG_PATH.is_file():
        return {}
    try:
        with open(USER_CONFIG_PATH, "r", encoding="utf-8") as f:
            config = json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError(f"{USER_CONFIG_PATH}: the user config file is not valid JSON: {e}") from e
    if not isinstance(config, dict):
        raise ValueError(f"{USER_CONFIG_PATH}: the user config file must contain a JSON object.")
    unknown = set(config) - USER_CONFIG_KEYS
    if unknown:
        raise ValueError(f"{USER_CONFIG_PATH}: unknown settings {sorted(unknown)}. Valid settings: {sorted(USER_CONFIG_KEYS)}.")
    return config

def _setting_path(key: str, base_dir: Path) -> Path | None:
    """
    Returns a path setting resolved against base_dir, or None if it is not set.
    """
    value = CONFIG.get(key)
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValueError(f"{CONFIG_SOURCE}: '{key}' must be a path string.")
    p = Path(value)
    return (p if p.is_absolute() else base_dir / p).resolve()

def _setting_paths(key: str, base_dir: Path) -> list[Path]:
    """
    Returns a list of paths setting resolved against base_dir, or an empty list if it is not set.
    """
    values = CONFIG.get(key) or []
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise ValueError(f"{CONFIG_SOURCE}: '{key}' must be a list of path strings.")
    paths = [Path(v.strip()) for v in values if v.strip()]
    return [(p if p.is_absolute() else base_dir / p).resolve() for p in paths]

def _setting_ignored_dirs() -> set[str]:
    """
    Returns the ignored_dirs setting as a set of folder names, or DEFAULT_IGNORED_DIRS if it is not set or null.
    A list given in the config replaces the defaults completely, so that a default such as 'build' can be un-ignored.
    """
    values = CONFIG.get("ignored_dirs")
    if values is None:
        return set(DEFAULT_IGNORED_DIRS)
    if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError(f"{CONFIG_SOURCE}: 'ignored_dirs' must be a list of folder names.")
    paths = [v for v in values if "/" in v or "\\" in v]
    if paths:
        raise ValueError(f"{CONFIG_SOURCE}: 'ignored_dirs' must contain folder names, not paths: {paths}. Folders with these names are skipped at any depth. To exclude one specific folder, add it to 'forbidden_paths' instead.")
    return {v.strip() for v in values}

def _setting_names(key: str, valid: list[str]) -> set[str]:
    """
    Returns a list of names setting as a set, or an empty set if it is not set or null. Raises an error
    for names not in valid, so that a typo cannot leave a toolset or tool enabled.
    """
    values = CONFIG.get(key)
    if values is None:
        return set()
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise ValueError(f"{CONFIG_SOURCE}: '{key}' must be a list of names.")
    unknown = [v for v in values if v not in valid]
    if unknown:
        raise ValueError(f"{CONFIG_SOURCE}: '{key}' contains unknown names {unknown}. Valid names: {valid}.")
    return set(values)

def _user_secret(key: str) -> str | None:
    """
    Returns a secret string setting of the user config file, such as an API key, or None if it is not set, null or empty.
    """
    value = USER_CONFIG.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{USER_CONFIG_PATH}: '{key}' must be a string.")
    return value.strip() or None

def _setting_max_output_chars() -> int:
    """
    Returns the max_output_chars setting, at least MIN_MAX_OUTPUT_CHARS, or DEFAULT_MAX_OUTPUT_CHARS if it is not set or null.
    """
    value = CONFIG.get("max_output_chars")
    if value is None:
        return DEFAULT_MAX_OUTPUT_CHARS
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{CONFIG_SOURCE}: 'max_output_chars' must be a whole number.")
    return max(MIN_MAX_OUTPUT_CHARS, value)

# project_dir is relative to the folder of the config file, and every other path in it is relative to project_dir.
# CONFIG_PATH is None for a config given as JSON (MCP_TOOLS_CONFIG_JSON), whose project_dir is absolute.
CONFIG_PATH, CONFIG_SOURCE, CONFIG = _load_config()
CONFIG_DIR = CONFIG_PATH.parent if CONFIG_PATH else None
USER_CONFIG = _load_user_config()
# API key for Ollama's hosted web search and fetch (the web toolset). Never shown to the AI: the user config file is protected.
# A client that keeps the key in its own settings (Local Fox) gives it in API_KEY_ENV_VAR instead. Set at all, even
# empty, it decides and the user config file is not used: the client's setting is then the only place of the key. A
# name of the tools' own, not the ollama library's OLLAMA_API_KEY, so that a key set for other programs is never used unasked.
API_KEY_ENV_VAR = "MCP_TOOLS_OLLAMA_API_KEY"
KEY_FROM_CLIENT = API_KEY_ENV_VAR in os.environ
OLLAMA_API_KEY = (os.environ[API_KEY_ENV_VAR].strip() or None) if KEY_FROM_CLIENT else _user_secret("ollama_api_key")
NO_KEY = ("the client that started the tools gave no Ollama API key" if KEY_FROM_CLIENT
          else "'ollama_api_key' is not set in the user config file")
DISABLED_TOOLSETS = _setting_names("disabled_toolsets", list(TOOLSETS))
DISABLED_TOOLS = _setting_names("disabled_tools", [tool for tools in TOOLSETS.values() for tool in tools])
# A toolset whose tools are all disabled is not loaded either, so its settings are not checked
ENABLED_TOOLSETS = [name for name, tools in TOOLSETS.items()
                    if name not in DISABLED_TOOLSETS and not DISABLED_TOOLS.issuperset(tools)]
if not ENABLED_TOOLSETS:
    raise ValueError(f"{CONFIG_SOURCE}: 'disabled_toolsets' and 'disabled_tools' disable every tool.")
# Enabled toolsets that are not served, with the reason, shown by get_tools_config. Without an API key the web tools
# could only return an error, and every tool definition costs the model context on every request.
UNAVAILABLE_TOOLSETS = {"web": NO_KEY} if "web" in ENABLED_TOOLSETS and not OLLAMA_API_KEY else {}
ENABLED_TOOLSETS = [name for name in ENABLED_TOOLSETS if name not in UNAVAILABLE_TOOLSETS]
if not ENABLED_TOOLSETS:
    raise ValueError(f"{CONFIG_SOURCE}: the only enabled toolset is 'web', and {NO_KEY}"
                     + ("." if KEY_FROM_CLIENT else f" {USER_CONFIG_PATH}."))
PROJECT_DIR = _setting_path("project_dir", CONFIG_DIR or Path.cwd())
if not PROJECT_DIR.is_dir():
    raise NotADirectoryError(f"{CONFIG_SOURCE}: 'project_dir' is not an existing folder: {PROJECT_DIR}."
                             + (f" '{CONFIG['project_dir']}' is relative to the folder of the config file, {CONFIG_DIR}." if CONFIG_DIR else ""))
FORBIDDEN_PATHS = _setting_paths("forbidden_paths", PROJECT_DIR)
# Folders and files inside forbidden folders that the tools may use again, e.g. the AI's plans in .ollmcp-tools/context.
# The most specific path wins, so a forbidden path inside an allowed one stays forbidden.
ALLOWED_PATHS = _setting_paths("allowed_paths", PROJECT_DIR)
# Largest response size in characters (about 4 characters per token). Lower it for models with small context windows.
MAX_OUTPUT_CHARS = _setting_max_output_chars()
GITIGNORE_PATH = _setting_path("gitignore_path", PROJECT_DIR) or PROJECT_DIR / ".gitignore"
# The project instructions, for clients that give them to the model themselves (such as Local Fox). The tools only
# check that it is a path: they do not read it, and it is made read-only with 'read_only_files' like any other file.
_setting_path("instructions_file", PROJECT_DIR)
REGISTRY_PATH = _setting_path("command_registry", PROJECT_DIR)
# The file where suggest_command writes suggested commands for the user to review. It is never read as a registry.
COMMAND_SUGGESTIONS = _setting_path("command_suggestions", PROJECT_DIR)
# Files protected by their path: the tools config file, the user config file and the command registry. If the AI could
# change them, it could remove its own restrictions or register any command, which would take effect at the next server start.
# A config given as JSON has no file to protect.
PROTECTED_PATHS = ([CONFIG_PATH] if CONFIG_PATH else []) + [USER_CONFIG_PATH] + ([REGISTRY_PATH] if REGISTRY_PATH else [])
# Files the tools can read wherever they are, also in a forbidden folder or outside project_dir, but never change,
# such as the project instructions
READ_ONLY_FILES = _setting_paths("read_only_files", PROJECT_DIR)
IGNORED_DIRS = _setting_ignored_dirs()
BACKUP_DIR = _setting_path("backup_folder", PROJECT_DIR) or default_backup_folder(PROJECT_DIR)
if PROJECT_DIR.is_relative_to(BACKUP_DIR):
    raise ValueError(f"{CONFIG_SOURCE}: 'backup_folder' must not contain 'project_dir', as the backup folder is hidden from the tools: {BACKUP_DIR}")
if COMMAND_SUGGESTIONS and (COMMAND_SUGGESTIONS in PROTECTED_PATHS or COMMAND_SUGGESTIONS.name.lower() in PROTECTED_FILE_NAMES
                            or COMMAND_SUGGESTIONS.is_relative_to(BACKUP_DIR)):
    raise ValueError(f"{CONFIG_SOURCE}: 'command_suggestions' must be a file of its own, not the tools config file, the user config file, the 'command_registry', a '.mcp.json' file or in the backup folder: {COMMAND_SUGGESTIONS}")
for allowed in ALLOWED_PATHS:
    if not allowed.is_relative_to(PROJECT_DIR):
        raise ValueError(f"{CONFIG_SOURCE}: 'allowed_paths' must be inside 'project_dir', {PROJECT_DIR}: {allowed}")
    if not any(allowed != forbidden and allowed.is_relative_to(forbidden) for forbidden in FORBIDDEN_PATHS):
        raise ValueError(f"{CONFIG_SOURCE}: 'allowed_paths' must be inside a folder of 'forbidden_paths', as everything else in 'project_dir' is allowed already: {allowed}."
                         f" The paths are relative to 'project_dir', {PROJECT_DIR}.")
    if allowed in PROTECTED_PATHS or allowed.name.lower() in PROTECTED_FILE_NAMES or allowed.is_relative_to(BACKUP_DIR):
        raise ValueError(f"{CONFIG_SOURCE}: 'allowed_paths' cannot allow a protected file or the backup folder: {allowed}")
for read_only in READ_ONLY_FILES:
    if not read_only.is_file():
        raise FileNotFoundError(f"{CONFIG_SOURCE}: 'read_only_files' names a file that does not exist: {read_only}."
                                f" The paths are relative to 'project_dir', {PROJECT_DIR}.")
    if read_only in PROTECTED_PATHS or read_only.name.lower() in PROTECTED_FILE_NAMES or read_only.is_relative_to(BACKUP_DIR):
        raise ValueError(f"{CONFIG_SOURCE}: 'read_only_files' cannot contain a protected file or a file in the backup folder: {read_only}")
# How the outline and search tools treat a path (see visibility)
SHOWN, THROUGH, HIDDEN = "shown", "through", "hidden"

# --- Shared Helpers ---

def is_protected(path: Path) -> bool:
    """
    Checks if the given path is a protected file: a file named in PROTECTED_FILE_NAMES or in PROTECTED_PATHS,
    also through a symlink or a Windows alias of the name, such as a trailing dot or a '::$DATA' stream suffix.
    """
    names = [path.name]
    try:
        if path.is_symlink():
            names.append(path.resolve().name)
    except OSError:
        return True
    for name in names:
        name = name.lower()
        if os.name == "nt":
            name = name.split(":")[0].rstrip(" .")
        if name in PROTECTED_FILE_NAMES:
            return True
        for protected in PROTECTED_PATHS:
            if name == protected.name.lower():
                try:
                    if path.resolve() == protected:
                        return True
                except OSError:
                    return True
    return False

def is_backup(path: Path) -> bool:
    """
    Checks if the given path is in the backup folder, which only restore_file may change.
    """
    try:
        return path.resolve().is_relative_to(BACKUP_DIR)
    except OSError:
        return True

def _deepest(path: Path, roots: list[Path]) -> int:
    """
    Returns the number of parts of the deepest of roots that contains path, or -1 if none does.
    """
    return max((len(root.parts) for root in roots if path.is_relative_to(root)), default=-1)

def is_forbidden(path: Path) -> bool:
    """
    Checks if the given path is a protected file, in the backup folder, a forbidden file or is located within a forbidden
    folder. The most specific path wins: a path in an allowed path inside a forbidden folder is not forbidden, unless
    a forbidden path inside the allowed one contains it.
    """
    if is_protected(path) or is_backup(path):
        return True
    if not FORBIDDEN_PATHS:
        return False
    try:
        resolved = path.resolve()
    except OSError:
        return True
    return _deepest(resolved, FORBIDDEN_PATHS) > _deepest(resolved, ALLOWED_PATHS)

def is_read_only(path: Path) -> bool:
    """
    Checks if the given path is one of the read_only_files, which the tools can read but never change.
    """
    try:
        return path.resolve() in READ_ONLY_FILES
    except OSError:
        return False

def contains_read_only(path: Path) -> bool:
    """
    Checks if the given path is a read-only file or a folder containing one, which cannot be moved or deleted.
    """
    try:
        resolved = path.resolve()
    except OSError:
        return True
    return any(read_only.is_relative_to(resolved) for read_only in READ_ONLY_FILES)

def contains_forbidden(path: Path) -> bool:
    """
    Checks if the given directory contains any forbidden or protected files or folders.
    Used to stop recursive operations (delete, move) from touching forbidden or protected paths.
    """
    try:
        resolved = path.resolve()
    except OSError:
        return True
    if any(forbidden.is_relative_to(resolved) for forbidden in FORBIDDEN_PATHS):
        return True
    if any(protected.is_relative_to(resolved) for protected in PROTECTED_PATHS) or BACKUP_DIR.is_relative_to(resolved):
        return True
    if resolved.is_dir():
        for dirpath, _, filenames in os.walk(resolved):
            if any(is_protected(Path(dirpath) / name) for name in filenames):
                return True
    return False

def resolve_path(path: str) -> Path:
    """
    Resolves a path given to a tool. Relative paths are resolved against PROJECT_DIR.
    """
    p = Path(path)
    return (p if p.is_absolute() else PROJECT_DIR / p).resolve()

def is_path_allowed(path: Path) -> bool:
    """
    Checks if the given path is within PROJECT_DIR and not forbidden. Read-only files are checked separately.
    """
    try:
        return path.resolve().is_relative_to(PROJECT_DIR) and not is_forbidden(path)
    except (ValueError, OSError):
        return False

def is_path_readable(path: Path) -> bool:
    """
    Checks if the read tools may read the given path: an allowed path, or a read-only file wherever it is.
    """
    return is_path_allowed(path) or (is_read_only(path) and not is_protected(path) and not is_backup(path))

def access_denied_message(path: Path, label: str = "Path") -> str:
    """
    Returns the reason why access to the given path was denied.
    """
    if is_protected(path):
        return f"{label} is protected: '{path.name}' contains the MCP server, tools or user configuration or the command registry, and cannot be accessed."
    if is_backup(path):
        return f"{label} is protected: it is in the backup folder of restore_file, which cannot be accessed directly."
    if is_read_only(path):
        return f"{label} is read-only: it is one of the read_only_files, which the tools can read but not change. Tell the user if it needs a change."
    if is_forbidden(path):
        return f"{label} is forbidden: {display_path(path, PROJECT_DIR)}"
    return f"{label} is not within the project folder: {PROJECT_DIR.as_posix()}"

def display_path(path: Path, base_dir: Path) -> str:
    """
    Returns the path relative to base_dir if it is inside it, otherwise the absolute path.
    """
    if path.is_relative_to(base_dir):
        return path.relative_to(base_dir).as_posix()
    return path.as_posix()

def load_gitignore_patterns() -> list[str]:
    """
    Loads the patterns from the .gitignore file at GITIGNORE_PATH.
    """
    if not GITIGNORE_PATH.exists():
        return []

    patterns = []
    try:
        with open(GITIGNORE_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                patterns.append(line)
    except Exception:
        pass
    return patterns

def _matches_ignored(path: Path, base_dir: Path, ignored_dirs: set[str], gitignore_patterns: list[str]) -> bool:
    """
    Checks if a path is excluded by ignored_dirs or .gitignore patterns.
    Only the part of the path within base_dir is compared, so that a project located in a folder
    named like an ignored folder (e.g. 'C:/work/out/project') is not ignored as a whole.
    """
    try:
        rel_parts = path.relative_to(base_dir).parts
    except ValueError:
        return False

    if any(ignored in rel_parts for ignored in ignored_dirs):
        return True

    rel_path = "/".join(rel_parts)
    for pattern in gitignore_patterns:
        if fnmatch.fnmatch(rel_path, pattern) or \
           fnmatch.fnmatch(f"{rel_path}/", pattern) or \
           any(fnmatch.fnmatch(part, pattern) for part in rel_parts):
            return True

    return False

def visibility(path: Path, base_dir: Path, gitignore_patterns: list[str], inside_hidden: bool = False) -> str:
    """
    Returns how the outline and search tools treat an absolute path within base_dir: SHOWN; THROUGH for a hidden
    folder (forbidden, in ignored_dirs or matched by .gitignore) that is entered only to show the allowed paths
    and read-only files in it; or HIDDEN. ignored_dirs and .gitignore do not hide allowed paths and read-only files:
    inside an allowed path, only the part of the path below it is compared with them. inside_hidden is True for
    the contents of a THROUGH folder, which are only shown if they are allowed paths or read-only files.
    Protected files and the backup folder are hidden by is_forbidden, as no allowed path or read-only file can be one.
    """
    if path in READ_ONLY_FILES:
        return SHOWN
    if not is_forbidden(path):
        roots = [allowed for allowed in ALLOWED_PATHS if path.is_relative_to(allowed)]
        if roots:
            if not _matches_ignored(path, max(roots, key=lambda root: len(root.parts)), IGNORED_DIRS, gitignore_patterns):
                return SHOWN
        elif not inside_hidden and not _matches_ignored(path, base_dir, IGNORED_DIRS, gitignore_patterns):
            return SHOWN
    if any(p != path and p.is_relative_to(path) for p in ALLOWED_PATHS + READ_ONLY_FILES) and path.is_dir():
        return THROUGH
    return HIDDEN

def walk(base_dir: Path, gitignore_patterns: list[str], start_dir: Path, max_depth: int | None = None):
    """
    Yields (path, is_dir) for the folders and files within start_dir that are shown (see visibility), in sorted order.
    Hidden folders are skipped without being entered, which keeps large folders such as node_modules fast, unless
    they contain an allowed path or a read-only file: then only those are shown.
    Folders deeper than max_depth levels below start_dir are not entered.
    """
    through = {start_dir} if start_dir != base_dir and visibility(start_dir, base_dir, gitignore_patterns) == THROUGH else set()
    for dirpath, dirnames, filenames in os.walk(start_dir):
        current_dir = Path(dirpath)
        inside_hidden = current_dir in through
        depth = len(current_dir.relative_to(start_dir).parts)
        kept = []
        for name in sorted(dirnames, key=str.lower):
            state = visibility(current_dir / name, base_dir, gitignore_patterns, inside_hidden)
            if state == THROUGH:
                through.add(current_dir / name)
            if state != HIDDEN:
                kept.append(name)
        dirnames[:] = kept
        for name in dirnames:
            yield current_dir / name, True
        if max_depth is not None and depth + 1 >= max_depth:
            dirnames[:] = []
        for name in sorted(filenames, key=str.lower):
            path = current_dir / name
            if visibility(path, base_dir, gitignore_patterns, inside_hidden) == SHOWN:
                yield path, False

def get_repo_root(directory: Path) -> Path | None:
    """
    Returns the root of the git repository containing the directory, or None if it is not in a repository.
    """
    try:
        result = subprocess.run(
            ["git", "-c", "core.quotePath=false", "rev-parse", "--show-toplevel"],
            cwd=directory, capture_output=True, encoding="utf-8", errors="replace", check=False, creationflags=NO_WINDOW
        )
    except Exception:
        return None
    if result.returncode != 0:
        return None
    return Path(result.stdout.strip()).resolve()

def prepare_tools(server) -> None:
    """
    Prepares a server's tools for small models, after they are defined:
    - Removes the docstring indentation from the descriptions, which is sent to the model as it is
      (about 90 prompt tokens for all tools). The wording is not changed.
    - Shortens the parameter schemas, which are sent to the model with every request: removes the titles
      generated from the parameter names, and turns 'anyOf: [type, null]' of optional parameters into the type.
    - Makes an argument given as null use the parameter's default, as small models often send null for
      optional parameters they do not use. A required parameter given as null is reported as missing.
    Uses the server's tool manager, as MCPServer has no options for this. Arguments are still validated
    from the function signatures.
    """
    manager = server._tool_manager
    for tool in manager.list_tools():
        if tool.description:
            tool.description = inspect.cleandoc(tool.description)
        schema = tool.parameters
        schema.pop("title", None)
        for prop in schema.get("properties", {}).values():
            prop.pop("title", None)
            types = [option for option in prop.get("anyOf", []) if option.get("type") != "null"]
            if "anyOf" in prop and len(types) == 1:
                del prop["anyOf"]
                prop.update(types[0])

    call_tool = manager.call_tool

    async def call_tool_without_nulls(name, arguments, *args, **kwargs):
        return await call_tool(name, {key: value for key, value in (arguments or {}).items() if value is not None}, *args, **kwargs)

    manager.call_tool = call_tool_without_nulls

# --- Response Formatting ---
# ollmcp shows a text response as Markdown if it contains enough Markdown-like patterns, and otherwise
# as plain text. Responses are written to read well both ways: header lines as a list, so that Markdown
# does not join them into one paragraph, and file content and other line-based output in fenced code
# blocks, so that it keeps its lines and '#' comments do not become headings.

def code_language(path: Path | str) -> str:
    """
    Returns the language of a fenced code block for the file type of path, or 'text'.
    """
    return CODE_LANGUAGES.get(Path(path).suffix.lower(), "text")

def code_block(text: str, language: str = "text") -> str:
    """
    Returns text as a fenced code block. The fence is longer than any run of backticks in the text,
    so that text containing code blocks, such as a Markdown file, stays inside it.
    """
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}{language}\n{text}\n{fence}"

def text_response(header: list[str], *parts: str) -> str:
    """
    Returns a text response: the header lines as a list, followed by the parts (such as code blocks),
    separated by blank lines. Empty lines and parts are left out.
    """
    blocks = ["\n".join(f"- {line}" for line in header if line)] + list(parts)
    return "\n\n".join(block for block in blocks if block)
