# Changelog

The tools follow [semantic versioning](https://semver.org/): a patch version for fixes, small features and minor or
invisible changes, a minor version for a big, fully new feature, and a major version only for changes that break what
clients or projects rely on (a tool or parameter removed or renamed, a setting removed or renamed, a response format
that clients read changed, set-up projects no longer working).

## 1.0.3 (2026-12-01)

- **A config given by the client**: the `MCP_TOOLS_CONFIG_JSON` environment variable gives the tools config itself as
  JSON, instead of the path of a config file in `MCP_TOOLS_CONFIG`, for a client that keeps the config in its memory
  and writes nothing into the project folder (Local Fox's temporary projects). The same settings and checks apply;
  `project_dir` must be absolute, and setting both variables stops the server. `get_tools_config` shows its
  `config_file` as `null`, and there is no config file to protect. Errors name the config's source.

## 1.0.2 (2026-11-30)

- **The instructions template asks the model to reuse the project's existing functions** before writing a
  calculation, check or format, and says how to find them; that a type check or build alone is not a test run; and
  that a result must match the examples a request gives. Measured through Local Fox with qwen3.6:35b on Python,
  React/TypeScript and Rust projects with hidden tests: it reused the existing helpers more often and passed 9 of 10
  hidden tests instead of 8. Projects set up earlier keep their instructions.

## 1.0.1 (2026-11-30)

- **Rust outlines**: `.rs` files are outlined with tree-sitter (the new dependency `tree-sitter-rust`): functions,
  structs, enums, traits and impls with their methods, modules, type aliases, constants, statics and macros, with
  their doc comment summaries. So Rust files get section reads (`section='Parser.new'`), the outline after every
  write with its warnings about removed sections and new syntax errors, and the best-matching function in
  `search_relevant_files`.
- **Sections are also found by their label**, e.g. `struct Parser` apart from `impl Parser`; a name that matches
  sections of the same name lists their labels to choose from.
- **Cargo commands** in `commands-examples.json`: check (full and short), test, test by name, clippy, fmt check,
  add and the direct dependencies.
- Rust code blocks are marked as `rust` for highlighting.

## 1.0.0 (2026-11-14)

The first numbered release; the version was 0.1.0 until then.

- **Six toolsets**, each loaded unless disabled: `filesystem` (reading, editing and writing files, images, moving,
  deleting, `restore_file` to undo a change, `get_tools_config`), `outline` (the project's files with their
  classes, functions and headings), `search` (exact text, file name patterns, and relevance when the exact text is
  unknown), `git` (diffs and history), `commands` (predefined commands, such as tests, and suggesting new ones) and
  `web` (search and fetch, with an Ollama API key).
- **Made for small local models**: every response is limited in size and says how to get the rest; outlines and
  reads of a section instead of cut-off files; edits tolerate common copying mistakes (indentation, line number
  prefixes, code block fences) and show the closest lines when the text does not match; placeholder comments such
  as `// ... existing code ...` are refused; every failed change says that nothing was changed.
- **Edits are checked against what the AI has read**: the server remembers each file as the AI last saw it, so no
  hash is passed. An edit whose text matches is made, with a note of the lines changed since the read; a whole file
  is replaced only after the AI has read all of it, unchanged since.
- **Text search results name each file once**, above its lines.
- **Access rules in one config**: forbidden paths, allowed paths inside forbidden folders, read-only files (readable
  also outside the project), protected files and ignored folders, checked by the file, outline, search and git
  tools; every change is backed up for `restore_file`, outside the project.
- **Setting up a project** with `python -m ollmcp_tools init`: the tools config, `.mcp.json` and an instructions
  template with modes for answering, planning and implementing.
- **The recommended model is qwen3.6:35b** (gemma4:26b before), with ollmcp and with Local Fox.
