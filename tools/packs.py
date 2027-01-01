"""Optional domain packs (e.g. mobile UI/UX) so non-matching projects stay lean."""
from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path

KNOWN_PACK_SKILLS: dict[str, list[str]] = {
    "mobile": ["mobile-ui-ux"],
}

MOBILE_PACKAGE_DEPS = frozenset(
    {
        "react-native",
        "expo",
        "@capacitor/core",
        "@ionic/core",
        "@ionic/react",
        "@ionic/vue",
        "nativescript",
    }
)


def packs_root(source_root: Path) -> Path:
    return source_root / "packs"


def list_available_packs(source_root: Path) -> dict[str, list[str]]:
    """Return mapping of pack_name -> list of skill names included in that pack."""
    root = packs_root(source_root)
    result: dict[str, list[str]] = {}
    if not root.is_dir():
        return result
    for pack_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        skills_dir = pack_dir / "skills"
        if not skills_dir.is_dir():
            continue
        skills = sorted(s.name for s in skills_dir.iterdir() if s.is_dir() and (s / "SKILL.md").is_file())
        if skills:
            result[pack_dir.name] = skills
    return result


def detect_mobile_signals(target_root: Path) -> bool:
    """Detect whether an existing repository is a mobile app (iOS, Android, RN, Expo, Flutter)."""
    if (target_root / "pubspec.yaml").is_file() or (target_root / "Podfile").is_file():
        return True
    if (target_root / "ios").is_dir() or (target_root / "android").is_dir():
        return True
    if any(target_root.glob("*.xcodeproj")) or any(target_root.glob("*.xcworkspace")):
        return True

    app_json = target_root / "app.json"
    if app_json.is_file():
        try:
            data = json.loads(app_json.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "expo" in data:
                return True
        except (json.JSONDecodeError, OSError):
            pass

    pkg_json = target_root / "package.json"
    if pkg_json.is_file():
        try:
            pkg = json.loads(pkg_json.read_text(encoding="utf-8"))
            if isinstance(pkg, dict):
                deps = {
                    *dict(pkg.get("dependencies") or {}).keys(),
                    *dict(pkg.get("devDependencies") or {}).keys(),
                }
                if deps & MOBILE_PACKAGE_DEPS:
                    return True
        except (json.JSONDecodeError, OSError):
            pass

    return False


def resolve_requested_packs(
    requested: list[str] | None, source_root: Path, target_root: Path
) -> list[str]:
    available = list_available_packs(source_root)
    if not requested:
        return []
    resolved: list[str] = []
    for item in requested:
        for token in item.split(","):
            name = token.strip().lower()
            if not name or name == "none":
                continue
            if name == "auto":
                if (
                    "mobile" in available
                    and detect_mobile_signals(target_root)
                    and "mobile" not in resolved
                ):
                    resolved.append("mobile")
                continue
            if name not in available:
                known = ", ".join(sorted(available)) or "none"
                raise ValueError(f"Unknown pack '{name}'. Available packs: {known}")
            if name not in resolved:
                resolved.append(name)
    return resolved


def validate_pack_skills(
    root: Path,
    parse_frontmatter: Callable[[str, str], tuple[str, str]],
    extract_yaml_scalar: Callable[[str, str], str | None],
) -> None:
    """Validate SKILL.md frontmatter and bodies for every optional pack in packs/."""
    p_root = packs_root(root)
    if not p_root.is_dir():
        return
    for pack_dir in sorted(p for p in p_root.iterdir() if p.is_dir()):
        skills_dir = pack_dir / "skills"
        if not skills_dir.is_dir():
            continue
        for skill_dir in sorted(p for p in skills_dir.iterdir() if p.is_dir()):
            skill_md = skill_dir / "SKILL.md"
            if not skill_md.is_file():
                raise ValueError(f"Pack skill missing SKILL.md: {skill_dir.relative_to(root)}")
            text = skill_md.read_text(encoding="utf-8")
            front, body = parse_frontmatter(text, str(skill_md.relative_to(root)))
            name = extract_yaml_scalar(front, "name")
            desc = extract_yaml_scalar(front, "description")
            if name != skill_dir.name:
                raise ValueError(
                    f"Pack skill frontmatter name '{name}' does not match folder '{skill_dir.name}'"
                )
            if not desc:
                raise ValueError(f"Pack skill missing description: {skill_md.relative_to(root)}")
            if not body.strip():
                raise ValueError(f"Pack skill has empty body: {skill_md.relative_to(root)}")


def collect_pack_files(source_root: Path, pack_names: list[str]) -> dict[str, str]:
    """Return .agents/skills/... and .claude/skills/... files for selected optional packs."""
    files: dict[str, str] = {}
    for pack in pack_names:
        skills_dir = packs_root(source_root) / pack / "skills"
        if not skills_dir.is_dir():
            continue
        for item in sorted(skills_dir.rglob("*")):
            if item.is_file() and "__pycache__" not in item.parts:
                rel_inside = item.relative_to(skills_dir).as_posix()
                content = item.read_text(encoding="utf-8")
                files[f".agents/skills/{rel_inside}"] = content
                files[f".claude/skills/{rel_inside}"] = content
    return files


def enable_pack(source_root: Path, target_root: Path, pack_name: str) -> list[str]:
    available = list_available_packs(source_root)
    if pack_name not in available:
        known = ", ".join(sorted(available)) or "none"
        raise ValueError(f"Unknown pack '{pack_name}'. Available packs: {known}")
    skills_dir = packs_root(source_root) / pack_name / "skills"
    installed_skills: list[str] = []
    for skill_src in sorted(p for p in skills_dir.iterdir() if p.is_dir()):
        dest = target_root / ".agents/skills" / skill_src.name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(skill_src, dest)
        installed_skills.append(skill_src.name)
    return installed_skills


def disable_pack(source_root: Path, target_root: Path, pack_name: str) -> list[str]:
    available = list_available_packs(source_root)
    skill_names = available.get(pack_name)
    if skill_names is None and not packs_root(source_root).is_dir():
        skill_names = KNOWN_PACK_SKILLS.get(pack_name)
    if not skill_names:
        known = ", ".join(sorted(available or KNOWN_PACK_SKILLS)) or "none"
        raise ValueError(f"Unknown pack '{pack_name}'. Available packs: {known}")
    removed: list[str] = []
    for skill in skill_names:
        for base in (".agents/skills", ".claude/skills"):
            dest = target_root / base / skill
            if dest.is_dir():
                shutil.rmtree(dest)
                if skill not in removed:
                    removed.append(skill)
    return removed
