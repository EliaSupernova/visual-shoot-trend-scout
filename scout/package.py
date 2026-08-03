import re
from pathlib import Path

ALLOWED_TOP={".codex-plugin","scout","tests","skills","schemas","examples","docs","README.md","SETUP.md","USE.md","CHANGELOG.md",".gitignore","LICENSE","NOTICE","THIRD_PARTY.md","pyproject.toml"}
ALLOWED_SUFFIXES={"", ".py", ".md", ".json", ".toml"}
FORBIDDEN_DIRS={"__pycache__",".pytest_cache","output","dist","build","runtime","private"}
FORBIDDEN_EXT={".db",".sqlite",".sqlite3",".log",".mp4",".mov",".jpg",".jpeg",".png",".wav",".mp3",".pem",".key",".pyc"}
PATTERNS=[r"(?i)(api[_-]?key|access[_-]?token|client[_-]?secret|[p]assword|github[_-]?token|slack[_-]?token)\s*[:=]\s*['\"][^'\"]+",r"(?i)authorization\s*:\s*[b]earer\s+[a-z0-9._-]+",r"https?://(?:www\.)?(?:instagram|tiktok)\.com/",r"(?i)private[-_]person[-_]example"]
PORTABILITY_PATTERNS=[r"/[U]sers/[^/]+/",r"/[h]ome/[^/]+/",r"(?i)[a-z]:\\[U]sers\\[^\\]+\\",r"\.[c]odex/skills/"]
ROOT_FILES={"README.md","SETUP.md","USE.md","CHANGELOG.md",".gitignore","LICENSE","NOTICE","THIRD_PARTY.md","pyproject.toml"}
EXAMPLE_FILES={"config.json","generic-creator-context.json","sample-cards.json","sample-report.md","synthetic-evidence.json"}
DOC_FILES={"ADAPTERS.md","PRIVACY.md","SECURITY.md","VALIDATION.md"}
SCHEMA_FILES={"evidence.schema.json","shoot-card.schema.json","decision.schema.json","creator-context.schema.json"}
SKILL_DIRS={"generate-shoot-cards","ingest-permitted-evidence","review-shoot-cards","run-synthetic-demo","validate-package"}
REQUIRED={".codex-plugin/plugin.json",".gitignore","CHANGELOG.md","LICENSE","NOTICE","README.md","SETUP.md","USE.md","THIRD_PARTY.md","pyproject.toml","scout/__init__.py","scout/__main__.py","scout/cli.py","scout/core.py","scout/package.py","scout/plugin.py","tests/test_scout.py","schemas/evidence.schema.json","schemas/shoot-card.schema.json","schemas/decision.schema.json","schemas/creator-context.schema.json","examples/config.json","examples/generic-creator-context.json","examples/synthetic-evidence.json","examples/sample-cards.json","examples/sample-report.md","docs/ADAPTERS.md","docs/PRIVACY.md","docs/SECURITY.md","docs/VALIDATION.md",*[f"skills/{name}/SKILL.md" for name in SKILL_DIRS]}
LICENSE_MARKERS=[*[f"{section}. " for section in range(1,10)],"END OF TERMS AND CONDITIONS"]
def allowed_dir(rel):
    parts=rel.parts
    if len(parts)==1: return parts[0] in {".codex-plugin","scout","tests","skills","schemas","examples","docs"}
    return len(parts)==2 and parts[0]=="skills" and parts[1] in SKILL_DIRS
def allowed_file(rel):
    parts=rel.parts
    if len(parts)==1: return parts[0] in ROOT_FILES
    if parts==(".codex-plugin","plugin.json"): return True
    if len(parts)==2 and parts[0]=="scout": return parts[1].endswith(".py")
    if len(parts)==2 and parts[0]=="tests": return parts[1].startswith("test_") and parts[1].endswith(".py")
    if len(parts)==3 and parts[0]=="skills": return parts[2]=="SKILL.md"
    if len(parts)==2 and parts[0]=="schemas": return parts[1] in SCHEMA_FILES
    if len(parts)==2 and parts[0]=="examples": return parts[1] in EXAMPLE_FILES
    if len(parts)==2 and parts[0]=="docs": return parts[1] in DOC_FILES
    return False

def check_package(root):
    errors=[]; root=Path(root)
    if not root.exists(): return ["package root does not exist"]
    if not root.is_dir(): return ["package root is not a directory"]
    files={str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and ".git" not in p.relative_to(root).parts}
    if not files: errors.append("package root is empty")
    errors.extend(f"missing required file: {name}" for name in sorted(REQUIRED-files))
    license_path=root/"LICENSE"
    if license_path.is_file():
        license_text=license_path.read_text(errors="replace")
        if len(license_text)<10000 or any(marker not in license_text for marker in LICENSE_MARKERS):
            errors.append("LICENSE is not the complete Apache License 2.0 text")
    from .plugin import validate_plugin_source
    plugin_errors,_=validate_plugin_source(root); errors.extend(plugin_errors)
    for path in root.rglob("*"):
        rel=path.relative_to(root)
        if ".git" in rel.parts: continue
        if rel.parts[0] not in ALLOWED_TOP: errors.append(f"not allowlisted: {rel}")
        if any(part in FORBIDDEN_DIRS for part in rel.parts): errors.append(f"forbidden directory: {rel}")
        if not path.is_file():
            if not allowed_dir(rel): errors.append(f"directory not allowlisted: {rel}")
            continue
        if not allowed_file(rel): errors.append(f"file path not allowlisted: {rel}")
        if path.suffix.lower() in FORBIDDEN_EXT: errors.append(f"forbidden extension: {rel}")
        elif path.suffix.lower() not in ALLOWED_SUFFIXES: errors.append(f"extension not allowlisted: {rel}")
        try: content=path.read_text()
        except UnicodeDecodeError: errors.append(f"binary file: {rel}"); continue
        if any(re.search(pattern,content) for pattern in PATTERNS): errors.append(f"forbidden content: {rel}")
        if any(re.search(pattern,content) for pattern in PORTABILITY_PATTERNS): errors.append(f"machine-specific/private path: {rel}")
    return sorted(set(errors))
