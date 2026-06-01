import os
from pathlib import Path

def build_tree(dir_path: Path, prefix: str = "", ignore_dirs=None) -> str:
    if ignore_dirs is None:
        ignore_dirs = {".git", "venv", "__pycache__", ".dev_center", ".idea", "assets"}

    tree_str = ""
    try:
        # Sort directories first, then files
        paths = sorted(dir_path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except PermissionError:
        return ""

    paths = [p for p in paths if p.name not in ignore_dirs and not p.name.endswith(".pyc")]

    for i, path in enumerate(paths):
        is_last = (i == len(paths) - 1)
        connector = "└── " if is_last else "├── "

        if path.is_dir():
            tree_str += f"{prefix}{connector}{path.name}/\n"
            extension = "    " if is_last else "│   "
            tree_str += build_tree(path, prefix + extension, ignore_dirs)
        else:
            tree_str += f"{prefix}{connector}{path.name}\n"

    return tree_str

def main():
    target_repo = Path("/home/dave/Progs/dev-center")
    output_file = target_repo / "dev_center_export.txt"

    # Folders and files we don't want to dump into the text file
    ignore_dirs = {".git", "venv", "__pycache__", ".dev_center", "assets", ".idea", "patches"}
    allowed_extensions = {".py", ".html", ".css", ".js", ".md", ".json", ".sh"}

    with open(output_file, "w", encoding="utf-8") as out:
        out.write("="*80 + "\n")
        out.write("DEV-CENTER CODEBASE EXPORT\n")
        out.write("="*80 + "\n\n")

        # 1. Write the File Structure Tree
        out.write("DIRECTORY STRUCTURE:\n")
        out.write(f"{target_repo.name}/\n")
        out.write(build_tree(target_repo, ignore_dirs=ignore_dirs))
        out.write("\n" + "="*80 + "\n\n")

        # 2. Append all File Contents
        for root, dirs, files in os.walk(target_repo):
            # Modify dirs in-place to skip ignored directories
            dirs[:] = [d for d in dirs if d not in ignore_dirs]

            for file in sorted(files):
                file_path = Path(root) / file

                # Skip the export file itself so it doesn't loop infinitely
                if file_path == output_file:
                    continue

                # Only include text/code files (or specific executables like run.sh)
                if file_path.suffix in allowed_extensions or file_path.name in ["run.sh"]:
                    relative_path = file_path.relative_to(target_repo)

                    out.write(f"\n{'='*80}\n")
                    out.write(f"FILE: {relative_path}\n")
                    out.write(f"{'='*80}\n\n")

                    try:
                        content = file_path.read_text(encoding="utf-8", errors="replace")
                        out.write(content)
                        if not content.endswith("\n"):
                            out.write("\n")
                    except Exception as e:
                        out.write(f"<Error reading file: {e}>\n")

    print(f"✅ Codebase successfully exported to: {output_file}")

if __name__ == "__main__":
    main()
