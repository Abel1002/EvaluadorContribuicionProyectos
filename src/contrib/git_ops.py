"""Git operations for cloning repos and extracting commit/events data."""

from pathlib import Path
import subprocess


def clone_repo(url: str, local_path: str) -> str:
    """
    Clone a GitHub repository to a local path.
    
    Args:
        url: The GitHub URL (e.g., https://github.com/user/repo.git)
        local_path: Local directory to clone into
        
    Returns:
        Path string of the cloned repository.
        
    Raises:
        subprocess.CalledProcessError: If git clone fails.
    """
    path = Path(local_path)
    path.mkdir(parents=True, exist_ok=True)
    
    # Use absolute path for Windows compatibility
    abs_path = str(path.resolve())
    
    cmd = [
        "git", "clone",
        "--depth=1",  # Shallow clone to save space
        url,
        abs_path,
    ]
    
    subprocess.run(cmd, check=True)
    return abs_path


def get_events(repo_path: str, format_spec: str = "%H|%an|%ae|%ad") -> list[dict]:
    """
    Extract commit events from a git repository.
    
    Args:
        repo_path: Path to the cloned repository
        format_spec: Git log format specification
        
    Returns:
        List of dicts with keys: sha, author, email, date, message, files
    """
    path = Path(repo_path).resolve()
    
    # Get commit history
    cmd = [
        "git", "-C", str(path),
        "log", "--oneline", "--name-status"
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    
    if result.returncode != 0:
        print(f"Warning: Git log returned error: {result.stderr}")
        return []
    
    events = []
    current_commit = None
    
    for line in result.stdout.split("\n"):
        # Parse commit header
        parts = line.split(" ", 3)
        if len(parts) >= 2 and not line.startswith((" ", "\t")):
            # New commit
            sha, author, email, date = format_spec.split("|")
            current_commit = {
                "sha": None,
                "author": "",
                "email": "",
                "date": "",
                "message": "",
                "files": []
            }
        elif line.startswith("commit "):
            sha = line[7:40] if len(line) > 40 else ""
            current_commit["sha"] = sha[:7] if sha else None
        elif "|" in line and current_commit:
            parts = line.strip().split("|")
            if len(parts) >= 3:
                current_commit["author"] = parts[1].strip()
                current_commit["email"] = parts[2].strip()
                # Parse date (git output is YYYY-MM-DD format sometimes)
        elif line.startswith("(message:") and current_commit:
            end_idx = line.find(")")
            if end_idx > 0:
                current_commit["message"] = line[8:end_idx]
                current_commit["files"] = []
        elif line.startswith("\t") and current_commit:
            # File change line
            file_info = line.strip().split("\t", 1)
            if len(file_info) >= 2:
                action, filepath = file_info
                status = "modified" if "M" in action else \
                        "added" if "A" in action or "a" in action else \
                        "deleted" if "D" in action or "d" in action else \
                        "renamed"
                
                current_commit["files"].append({
                    "path": filepath.strip(),
                    "action": status,
                    "type": ""  # Will be filled by diff
                })
    
    # Filter out bot authors
    return [e for e in events if not _is_bot_author(e.get("author", ""))]


def get_file_diff(sha: str) -> list[dict]:
    """
    Get file diff statistics for a commit.
    
    Args:
        sha: Git commit SHA
        
    Returns:
        List of dicts with path, action, lines_added, lines_removed
    """
    cmd = [
        "git", "diff-tree", "--no-commit-id",
        "--root", "-R" if sha else "",  # -R for reverse (files added first)
    ]
    
    if sha:
        cmd.extend(["--", sha])
    
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    
    diffs = []
    current_file = None
    
    for line in result.stdout.split("\n"):
        if line.startswith("add:") or line.startswith("delete:") or line.startswith("rename:"):
            parts = line.strip().split(": ", 1)
            action = "added" if "add" in line.lower() else "deleted" if "delete" in line.lower() else "renamed"
            filepath = parts[1] if len(parts) > 1 else ""
            
            diffs.append({
                "path": filepath,
                "action": action,
                "lines_added": 0,
                "lines_removed": 0
            })
        elif line.startswith("diff --git") and current_file is not None:
            # New file block - reset counters (simplified)
            pass
    
    return diffs


def _is_bot_author(author: str) -> bool:
    """Check if author name indicates bot/automated contribution."""
    bot_patterns = [
        "dependabot[bot]", "renovate-bot", "github-actions[bot]",
        "pre-commit-ci[bot]", "claudedev[bot]", "copilot", "github copilot"
    ]
    author_lower = author.lower().strip()
    
    for pattern in bot_patterns:
        if pattern.lower() in author_lower:
            return True
    
    return False


def extract_commit_metadata(repo_path: str) -> list[dict]:
    """
    Extract detailed commit metadata using git log format.
    
    Args:
        repo_path: Path to repository
        
    Returns:
        List of dicts with sha, author, date, message
    """
    path = Path(repo_path).resolve()
    
    # Get commits with detailed info
    cmd = [
        "git", "-C", str(path),
        "log", "--format='%H|%an|%ae|%ad|%s'",
        "--date=short"
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    
    if result.returncode != 0:
        return []
    
    commits = []
    for line in result.stdout.strip().split("\n"):
        if "|" in line:
            parts = line.split("|", 4)
            if len(parts) >= 4:
                commits.append({
                    "sha": parts[0],
                    "author": parts[1],
                    "email": parts[2],
                    "date": parts[3][:10] if len(parts[3]) > 10 else parts[3],
                    "message": parts[4] if len(parts) > 4 else ""
                })
    
    return commits
