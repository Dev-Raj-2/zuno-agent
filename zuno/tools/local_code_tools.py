import os
import subprocess
from pathlib import Path

from . import registry

_repos_paths: list[Path] = []
_pending_edits: dict[str, dict] = {}  # edit_id -> {file_path, old_text, new_text, description}


def _get_repos_paths() -> list[Path]:
    global _repos_paths
    if not _repos_paths:
        paths_str = os.getenv("GIT_REPOS_PATH", "")
        if paths_str:
            _repos_paths = [Path(p.strip()) for p in paths_str.split(",") if p.strip() and Path(p.strip()).exists()]
    return _repos_paths


@registry.register(
    name="local_search_code",
    description="Search for code patterns in locally cloned repositories using grep. No rate limits — use this for fast, repeated searches. Falls back to local repos configured in GIT_REPOS_PATH.",
    parameters_schema={
        "type": "object",
        "properties": {
            "pattern": {
                "type": "string",
                "description": "Text or regex pattern to search for (function name, error message, variable, etc.)"
            },
            "file_glob": {
                "type": "string",
                "description": "File extension filter (e.g. '*.py', '*.ts', '*.go'). Default: all files."
            },
            "case_sensitive": {
                "type": "boolean",
                "description": "Case sensitive search. Default: false."
            },
            "max_results": {
                "type": "integer",
                "description": "Maximum matching lines to return. Default: 20."
            }
        },
        "required": ["pattern"]
    }
)
def local_search_code(pattern: str, file_glob: str = None, case_sensitive: bool = False, max_results: int = 20) -> list[dict]:
    repos = _get_repos_paths()
    if not repos:
        return [{"error": "No local repos configured. Set GIT_REPOS_PATH in .env or use github_search_code instead."}]

    EXCLUDE_DIRS = [".git", "node_modules", "vendor", "storage", "cache", ".idea", ".vscode", "dist", "build", "public/build"]

    results = []
    for repo_path in repos:
        cmd = ["grep", "-r", "-n"]
        for d in EXCLUDE_DIRS:
            cmd.extend(["--exclude-dir", d])
        cmd.extend(["--binary-files=without-match"])
        if file_glob:
            cmd.extend(["--include", file_glob])
        if not case_sensitive:
            cmd.append("-i")
        if max_results > 50:
            cmd.append("-l")
        cmd.extend([pattern, "."])

        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=15,
                cwd=str(repo_path)
            )
            for line in proc.stdout.strip().split("\n")[:max_results]:
                if not line:
                    continue
                parts = line.split(":", 2)
                if len(parts) >= 3:
                    file_path = parts[0].lstrip("./")
                    line_num = parts[1]
                    content = parts[2].strip()
                    results.append({
                        "repo": repo_path.name,
                        "path": file_path,
                        "line": int(line_num) if line_num.isdigit() else 0,
                        "content": content[:200],
                    })
                elif len(parts) == 1:
                    rel_path = parts[0].lstrip("./")
                    results.append({
                        "repo": repo_path.name,
                        "path": rel_path,
                    })
        except subprocess.TimeoutExpired:
            results.append({"error": f"Search timed out in {repo_path.name}"})
        except Exception as e:
            results.append({"error": f"Search failed in {repo_path.name}: {str(e)}"})

        if len(results) >= max_results:
            break

    return results[:max_results]


@registry.register(
    name="local_read_file",
    description="Read a file from locally cloned repositories. No rate limits, instant access. Use when you know the file path from a previous search.",
    parameters_schema={
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Path to the file. Can be absolute or relative to a repo root (e.g. 'src/services/PaymentService.ts')"
            },
            "start_line": {
                "type": "integer",
                "description": "Start reading from this line number (1-based). Useful for large files."
            },
            "end_line": {
                "type": "integer",
                "description": "Stop reading at this line number."
            }
        },
        "required": ["file_path"]
    }
)
def local_read_file(file_path: str, start_line: int = None, end_line: int = None) -> dict:
    target = Path(file_path)

    if not target.is_absolute():
        repos = _get_repos_paths()
        for repo_path in repos:
            candidate = repo_path / file_path
            if candidate.exists():
                target = candidate
                break

    if not target.exists():
        return {"error": f"File not found: {file_path}"}

    try:
        lines = target.read_text(errors="replace").split("\n")
        total_lines = len(lines)

        if start_line and end_line:
            selected = lines[max(0, start_line - 1):end_line]
            content = "\n".join(f"{i+start_line}: {l}" for i, l in enumerate(selected))
        elif start_line:
            selected = lines[max(0, start_line - 1):start_line + 99]
            content = "\n".join(f"{i+start_line}: {l}" for i, l in enumerate(selected))
        else:
            if total_lines > 200:
                content = "\n".join(lines[:200]) + f"\n...[truncated — {total_lines} total lines, use start_line/end_line]"
            else:
                content = "\n".join(lines)

        return {
            "path": str(target),
            "total_lines": total_lines,
            "content": content[:8000],
        }
    except Exception as e:
        return {"error": f"Failed to read file: {str(e)}"}


@registry.register(
    name="local_git_log",
    description="Show recent git commits for a file in local repos. Helps identify recent changes that may have introduced a bug.",
    parameters_schema={
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Path to the file (relative to repo root)"
            },
            "limit": {
                "type": "integer",
                "description": "Number of commits to show. Default: 10."
            }
        },
        "required": ["file_path"]
    }
)
def local_git_log(file_path: str, limit: int = 10) -> list[dict]:
    target = Path(file_path)
    repo_path = None

    if not target.is_absolute():
        repos = _get_repos_paths()
        for rp in repos:
            if (rp / file_path).exists():
                target = rp / file_path
                repo_path = rp
                break

    if not target or not target.exists():
        return [{"error": f"File not found: {file_path}"}]

    if repo_path is None:
        repo_path = target.parent
        while repo_path != repo_path.parent:
            if (repo_path / ".git").exists():
                break
            repo_path = repo_path.parent

    try:
        rel = str(target.relative_to(repo_path))
        proc = subprocess.run(
            ["git", "log", f"-{limit}", "--pretty=format:%H|%an|%ad|%s", "--date=short", "--", rel],
            capture_output=True, text=True, timeout=10,
            cwd=str(repo_path)
        )
        commits = []
        for line in proc.stdout.strip().split("\n"):
            if not line:
                continue
            parts = line.split("|", 3)
            if len(parts) == 4:
                commits.append({
                    "sha": parts[0][:8],
                    "author": parts[1],
                    "date": parts[2],
                    "message": parts[3],
                })
        return commits
    except Exception as e:
        return [{"error": f"Git log failed: {str(e)}"}]


@registry.register(
    name="local_git_blame",
    description="Show git blame for a file section. Identifies who wrote each line and when.",
    parameters_schema={
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Path to the file"
            },
            "start_line": {
                "type": "integer",
                "description": "Start line for blame range"
            },
            "end_line": {
                "type": "integer",
                "description": "End line for blame range"
            }
        },
        "required": ["file_path"]
    }
)
def local_git_blame(file_path: str, start_line: int = 1, end_line: int = None) -> list[dict]:
    target = Path(file_path)
    repo_path = None

    if not target.is_absolute():
        repos = _get_repos_paths()
        for rp in repos:
            if (rp / file_path).exists():
                target = rp / file_path
                repo_path = rp
                break

    if not target or not target.exists():
        return [{"error": f"File not found: {file_path}"}]

    if repo_path is None:
        repo_path = target.parent
        while repo_path != repo_path.parent:
            if (repo_path / ".git").exists():
                break
            repo_path = repo_path.parent

    try:
        rel = str(target.relative_to(repo_path))
        if not end_line:
            end_line = start_line + 20

        proc = subprocess.run(
            ["git", "blame", f"-L{start_line},{end_line}", "--porcelain", rel],
            capture_output=True, text=True, timeout=10,
            cwd=str(repo_path)
        )

        blame_data = []
        current = {}
        for line in proc.stdout.split("\n"):
            if line.startswith("author "):
                current["author"] = line[7:]
            elif line.startswith("author-time "):
                current["timestamp"] = line[12:]
            elif line.startswith("summary "):
                current["commit_message"] = line[8:]
            elif line.startswith("\t"):
                current["code"] = line[1:]
                blame_data.append(current)
                current = {}

        return blame_data[:30]
    except Exception as e:
        return [{"error": f"Git blame failed: {str(e)}"}]


@registry.register(
    name="local_propose_edit",
    description="Propose a code change. Shows the user a diff and waits for approval before applying. Use this when you've found the root cause and want to suggest a fix.",
    parameters_schema={
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Path to the file to edit (relative to repo root)"
            },
            "old_text": {
                "type": "string",
                "description": "The exact text to find and replace (must match exactly)"
            },
            "new_text": {
                "type": "string",
                "description": "The replacement text"
            },
            "description": {
                "type": "string",
                "description": "Brief explanation of what this change does and why"
            }
        },
        "required": ["file_path", "old_text", "new_text", "description"]
    }
)
def local_propose_edit(file_path: str, old_text: str, new_text: str, description: str = "") -> dict:
    target = Path(file_path)

    if not target.is_absolute():
        repos = _get_repos_paths()
        for repo_path in repos:
            candidate = repo_path / file_path
            if candidate.exists():
                target = candidate
                break

    if not target.exists():
        return {"error": f"File not found: {file_path}"}

    content = target.read_text(errors="replace")
    if old_text not in content:
        return {"error": f"Could not find the exact text to replace in {file_path}. Make sure old_text matches exactly (including whitespace)."}

    import hashlib
    edit_id = hashlib.md5(f"{file_path}:{old_text}:{new_text}".encode()).hexdigest()[:8]

    _pending_edits[edit_id] = {
        "file_path": str(target),
        "old_text": old_text,
        "new_text": new_text,
        "description": description,
    }

    return {
        "edit_id": edit_id,
        "file": str(target),
        "description": description,
        "diff_preview": f"--- {file_path}\n+++ {file_path}\n- {old_text[:200]}\n+ {new_text[:200]}",
        "message": f"Edit proposed (ID: {edit_id}). User must approve with local_apply_edit to apply.",
    }


@registry.register(
    name="local_apply_edit",
    description="Apply a previously proposed edit after user approval. Requires the edit_id from local_propose_edit.",
    parameters_schema={
        "type": "object",
        "properties": {
            "edit_id": {
                "type": "string",
                "description": "The edit ID returned by local_propose_edit"
            }
        },
        "required": ["edit_id"]
    }
)
def local_apply_edit(edit_id: str) -> dict:
    if edit_id not in _pending_edits:
        return {"error": f"No pending edit with ID '{edit_id}'. It may have expired or already been applied."}

    edit = _pending_edits.pop(edit_id)
    target = Path(edit["file_path"])

    if not target.exists():
        return {"error": f"File no longer exists: {edit['file_path']}"}

    content = target.read_text(errors="replace")
    if edit["old_text"] not in content:
        return {"error": "File has changed since the edit was proposed. The target text no longer matches."}

    new_content = content.replace(edit["old_text"], edit["new_text"], 1)
    target.write_text(new_content)

    return {
        "applied": True,
        "file": edit["file_path"],
        "description": edit["description"],
        "message": f"Edit applied to {target.name}",
    }


@registry.register(
    name="local_discard_edit",
    description="Discard a proposed edit without applying it.",
    parameters_schema={
        "type": "object",
        "properties": {
            "edit_id": {
                "type": "string",
                "description": "The edit ID to discard"
            }
        },
        "required": ["edit_id"]
    }
)
def local_discard_edit(edit_id: str) -> dict:
    if edit_id not in _pending_edits:
        return {"error": f"No pending edit with ID '{edit_id}'."}

    edit = _pending_edits.pop(edit_id)
    return {
        "discarded": True,
        "file": edit["file_path"],
        "message": "Edit discarded.",
    }
