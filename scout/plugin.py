import json, re, sys, tomllib
from pathlib import Path

MANIFEST_FIELDS={"name","version","description","author","license","keywords","skills","interface"}
INTERFACE_FIELDS={"displayName","shortDescription","longDescription","developerName","category","capabilities","defaultPrompt"}
REQUIRED_INTERFACE={"displayName","shortDescription","longDescription","developerName","category","capabilities"}
CAPABILITIES={"Interactive","Read","Write"}
SEMVER=re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
PRIVATE=re.compile(r"(?i)(private[-_]person[-_]example|https?://(?:www\.)?(?:instagram|tiktok)\.com/|api[_-]?key\s*[:=]|[p]assword\s*[:=]|authorization\s*:\s*bearer)")

def _nonempty(value): return isinstance(value,str) and bool(value.strip())
def parse_frontmatter(path):
    text=path.read_text()
    lines=text.splitlines()
    if not lines or lines[0].strip()!="---": raise ValueError(f"missing YAML frontmatter: {path}")
    try: end=next(i for i,line in enumerate(lines[1:],1) if line.strip()=="---")
    except StopIteration as exc: raise ValueError(f"unterminated YAML frontmatter: {path}") from exc
    values={}
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"): continue
        if ":" not in line: raise ValueError(f"invalid YAML frontmatter line: {path}")
        key,value=line.split(":",1); key=key.strip(); value=value.strip().strip('"\'')
        if key in values: raise ValueError(f"duplicate YAML frontmatter key: {path}")
        values[key]=value
    if set(values)!={"name","description"}: raise ValueError(f"frontmatter fields must be name and description: {path}")
    return values

def validate_plugin_source(root):
    root=Path(root).resolve(); errors=[]; manifest_path=root/".codex-plugin"/"plugin.json"
    if not manifest_path.is_file(): return ["plugin manifest missing"],[]
    try: manifest=json.loads(manifest_path.read_text())
    except json.JSONDecodeError as exc: return [f"plugin manifest malformed JSON: {exc.msg}"],[]
    if not isinstance(manifest,dict): return ["plugin manifest must be an object"],[]
    unknown=set(manifest)-MANIFEST_FIELDS
    if unknown: errors.append(f"plugin manifest unknown fields: {sorted(unknown)}")
    if manifest.get("name")!="visual-shoot-trend-scout": errors.append("plugin manifest wrong name")
    if root.name!="visual-shoot-trend-scout": errors.append("plugin folder/name mismatch")
    if not isinstance(manifest.get("version"),str) or not SEMVER.fullmatch(manifest["version"]): errors.append("plugin manifest bad semver")
    project_path=root/"pyproject.toml"
    if not project_path.is_file(): errors.append("pyproject.toml missing")
    else:
        try: project_version=tomllib.loads(project_path.read_text())["project"]["version"]
        except (tomllib.TOMLDecodeError,KeyError,TypeError): errors.append("pyproject.toml version invalid")
        else:
            if project_version!=manifest.get("version"): errors.append("manifest/pyproject version mismatch")
            if project_version!="1.0.0": errors.append("release version must be 1.0.0")
    for key in ("description","license"):
        if not _nonempty(manifest.get(key)): errors.append(f"plugin manifest missing {key}")
    keywords=manifest.get("keywords")
    if not isinstance(keywords,list) or not keywords or not all(_nonempty(value) for value in keywords): errors.append("plugin manifest keywords must be nonempty strings")
    author=manifest.get("author")
    if not isinstance(author,dict) or set(author)!={"name"} or not _nonempty(author.get("name")): errors.append("plugin manifest missing author.name")
    if manifest.get("skills")!="./skills/": errors.append("plugin manifest skills must be ./skills/")
    interface=manifest.get("interface")
    if not isinstance(interface,dict): errors.append("plugin manifest interface must be an object")
    else:
        if set(interface)-INTERFACE_FIELDS: errors.append(f"plugin manifest unknown interface fields: {sorted(set(interface)-INTERFACE_FIELDS)}")
        for key in REQUIRED_INTERFACE-{"capabilities"}:
            if not _nonempty(interface.get(key)): errors.append(f"plugin manifest missing interface.{key}")
        capabilities=interface.get("capabilities")
        if not isinstance(capabilities,list) or not capabilities or len(capabilities)!=len(set(capabilities)) or any(c not in CAPABILITIES for c in capabilities): errors.append("plugin manifest bad capabilities")
        prompts=interface.get("defaultPrompt")
        if not isinstance(prompts,list) or not 1<=len(prompts)<=3 or not all(_nonempty(value) and len(value)<=128 for value in prompts): errors.append("plugin manifest bad defaultPrompt")
    skills=[]; skills_root=(root/"skills").resolve()
    try: skills_root.relative_to(root.resolve())
    except ValueError: errors.append("skills path escapes package"); return errors,skills
    if not skills_root.is_dir(): errors.append("skills directory missing"); return errors,skills
    for folder in sorted(p for p in skills_root.iterdir() if p.is_dir()):
        skill_file=folder/"SKILL.md"
        if not skill_file.is_file(): errors.append(f"skill missing SKILL.md: {folder.name}"); continue
        try: meta=parse_frontmatter(skill_file)
        except ValueError as exc: errors.append(str(exc)); continue
        if meta["name"]!=folder.name: errors.append(f"skill name/folder mismatch: {folder.name}")
        if not _nonempty(meta["description"]): errors.append(f"skill description empty: {folder.name}")
        if PRIVATE.search(skill_file.read_text()): errors.append(f"skill contains forbidden private/external data: {folder.name}")
        skills.append(meta["name"])
    if len(skills)!=5: errors.append(f"expected 5 valid skills, found {len(skills)}")
    return errors,skills

def main(argv=None):
    root=Path(argv[0]) if argv else Path(__file__).resolve().parents[1]
    errors,skills=validate_plugin_source(root); print(json.dumps({"plugin_manifest":"passed" if not errors else "failed","skill_count":len(skills),"skills":skills,"errors":errors},sort_keys=True)); return int(bool(errors))
if __name__=="__main__": raise SystemExit(main(sys.argv[1:]))
