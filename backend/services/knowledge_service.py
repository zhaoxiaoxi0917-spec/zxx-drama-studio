"""Admin-Controlled Short-Drama Skills & Film Knowledge Hub + 0-Token Risk Router."""
from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from backend.config import (
    CUSTOM_KNOWLEDGE_ROOT,
    GLOBAL_SKILLS_ROOT,
    RESEARCH_DOCS_ROOT,
    SKILLS_ROOT,
    WORKSPACE_ROOT,
)


def get_custom_knowledge_root() -> Path:
    env_override = os.environ.get("ZXX_CUSTOM_KNOWLEDGE_ROOT", "").strip()
    return Path(env_override) if env_override else CUSTOM_KNOWLEDGE_ROOT

# Risk definitions: 0-Token regex/keyword triggers -> R01–R24 clauses + mandatory checklists
RISK_RULES: list[dict[str, Any]] = [
    {
        "id": "crowd_multi_person",
        "label": "多人/群戏/礼堂/酒会",
        "severity": "P0",
        "patterns": [
            r"(?:群演|宾客|围观|观众|记者|粉丝|保镖|保安|人群|全场|礼堂|酒会|宴会|发布会|舞台|比赛|剧组|众人|警卫)",
            r"\b(?:crowd|guests|audience|reporters|paparazzi|guards|security|bystanders|hall|ballroom|stage|party|banquet|crew|everyone|mob|goons)\b",
        ],
        "r_codes": ["R03", "R04–06", "R15", "R18"],
        "checklist": "必建【三层人数表】（总人数/本镜允许人数/阵营人数）+【活动区/禁入区/高度差】，严防多生反派、分身或观众越界；长对白优先人脸与听者反应。",
        "refs": ["historical-repair-kb.md", "short-drama-patterns.md"],
    },
    {
        "id": "car_vehicle",
        "label": "车辆/马车/上下车",
        "severity": "P0",
        "patterns": [
            r"(?:豪车|轿车|迈巴赫|劳斯莱斯|座驾|车内|车门|副驾|后座|驾驶座|司机|马车|起步|刹车|停稳|上车|下车|车窗|方向盘)",
            r"\b(?:car|vehicle|limo|limousine|sedan|suv|driver|backseat|passenger seat|carriage|steering wheel|car door|window|pull up|brake)\b",
        ],
        "r_codes": ["R07", "R04–06", "R08–09"],
        "checklist": "必锁【车身实际左右座次】（以车头为准，不随反打镜像）+【七态运动机】（静止→起步→行驶→减速→停稳→下车→重新行驶）+【窗外背景同步】，未停稳严禁递物或下车。",
        "refs": ["historical-repair-kb.md", "seven-fields.md"],
    },
    {
        "id": "phone_call_ui",
        "label": "手机/通话/屏幕/文件UI",
        "severity": "P0",
        "patterns": [
            r"(?:手机|电话|通话|来电|短信|微信|屏幕|热搜|弹窗|消息|拨打|挂断|拉黑|删好友|拍照|录像|监控|新闻|标题|微博|朋友圈)",
            r"\b(?:phone|call|calling|screen|text message|sms|notification|popup|hang up|dial|block|delete contact|trending|headline|video call|facetime|camera phone)\b",
        ],
        "r_codes": ["R10–11", "R13", "R15"],
        "checklist": "必写【五步 UI 状态机】（操作前页→正确按钮→手指触点→成功反馈页→后续不倒退），明确区分剧情画内字与禁用字幕条，补足通话端/收件人反应。",
        "refs": ["historical-repair-kb.md", "short-drama-patterns.md"],
    },
    {
        "id": "irreversible_prop_state",
        "label": "不可逆道具/肢体接触/打斗递物",
        "severity": "P0",
        "patterns": [
            r"(?:泼|洒|湿透|碎|砸|倒塌|撕碎|撕毁|烧|流血|伤口|巴掌|扇|耳光|推倒|摔|抱起|扶|挽臂|递给|接过|盖章|签字|红酒|香槟|合同|文件|杯子|戒指|项链)",
            r"\b(?:slap|pour|spill|soaked|wet|shatter|smash|tear|rip|burn|blood|wound|shove|push|fall|hug|carry|hold|hand over|stamp|sign|wine|champagne|contract|ring|necklace|glass)\b",
        ],
        "r_codes": ["R08–09", "R10–11", "R12"],
        "checklist": "必走【七步动作因果链】（触发→准备→接近→执行→结果→反应→解除），明确手部归属与承重转移；湿衣/碎物/翻页/盖章等不可逆状态在后续镜头严禁自动复原。",
        "refs": ["historical-repair-kb.md", "seven-fields.md"],
    },
    {
        "id": "cross_door_axis",
        "label": "过门/走廊/电梯/轴线与台阶",
        "severity": "P0",
        "patterns": [
            r"(?:推门|进门|出门|关门|门外|门内|门口|门缝|走廊|过道|电梯|楼梯|台阶|上台|下台|转身|背身|回头|门口偷听)",
            r"\b(?:door|doorway|enter|exit|corridor|hallway|elevator|lift|stairs|steps|stage|turn around|behind|threshold|knock|eavesdrop)\b",
        ],
        "r_codes": ["R04–06", "R12", "R14", "R23"],
        "checklist": "严防病房/走廊/门内外空间融合与左右互换；写清门洞阻隔透视（谁在门内/门外、听不听得见）与知情边界（背身不可看见身后手势），跨段必交【跨段状态卡】。",
        "refs": ["historical-repair-kb.md", "seven-fields.md"],
    },
    {
        "id": "inner_voice_vo",
        "label": "内心独白/OS/画外音/旁白",
        "severity": "P0",
        "patterns": [
            r"(?:内心|心声|独白|旁白|画外音|OS|O\.S\.|V\.O\.|VO|心想|暗想|声音从门外传来)",
            r"\b(?:voiceover|voice-over|inner voice|off-screen|narrator|narration|v\.o\.|o\.s\.)\b",
        ],
        "r_codes": ["R13", "R23"],
        "checklist": "【心声不张嘴铁律】：内心 OS / V.O. 时角色嘴唇必须闭合，仅靠眼神与微动作承载情绪；画外音须明确声源方位与 J-cut/L-cut 听程逻辑。",
        "refs": ["historical-repair-kb.md", "review.md"],
    },
    {
        "id": "multi_scene_transition",
        "label": "跨场转场/时空切换/闪回",
        "severity": "P1",
        "patterns": [
            r"(?:转场|切至|次日|第二天|随后|与此同时|回忆|闪回|片刻后|几分钟后|外景|内景|日景|夜景)",
            r"\b(?:cut to|flashback|meanwhile|later|next day|next morning|int\.|ext\.|transition|scene \d+)\b",
        ],
        "r_codes": ["R04–06", "R12", "R21", "R22"],
        "checklist": "跨场切换须明确独立场景锚点与光色温差（防场景雷同与空间融合）；30 秒内严控容量（英文对白≤55 词），不为了凑镜数碎切。",
        "refs": ["historical-repair-kb.md", "short-drama-patterns.md"],
    },
]

CORE_P0_CODES = ["R01", "R02", "R13", "R20", "R24"]

# Fallback concise R-rule dictionary in case historical-repair-kb.md is absent
FALLBACK_R_RULES: dict[str, str] = {
    "R01": "P0 零改词、不漏剧情/动作，严禁擅改原剧情或覆盖最新返修。",
    "R02": "P0 锁定人物身份与造型版本，严禁变脸、跨剧混用 IP 或旧图号残留。",
    "R03": "P0 锁定人物数量与阵营，严禁多生反派或复制分身。",
    "R04–06": "P0 严禁空间融合、站位左右互换、台上台下/观众区越界。",
    "R07": "P0 锁定车辆/马车方向与车身实际左右座次，未停稳严禁递物或下车。",
    "R08–09": "P0 严禁动作瞬移与隔空接触，明确手部归属与抱人承重转移。",
    "R10–11": "P0 严禁道具换主、不可逆状态自动复原（湿衣/碎物/倒塌）及手机 UI 错乱。",
    "R12": "P0 严守跨段/跨集首尾连续性（姿位/手位/持物/衣物干湿/声尾）。",
    "R13": "P0 英文对白逐字逐标点保留，严禁漏词、截尾、错说话人、心声张嘴或代说。",
    "R14": "P0 严守人物知情边界，背身不可看见身后手势，未见者不可直接认脸。",
    "R15": "P1 补齐发现/信息接收/动作/情绪/群体/结尾六类关键人物反应。",
    "R18": "P1 人脸永远是第一重心，长对白严禁拍腿拍衣挤掉面部与听者反应。",
    "R20": "P1 正文严禁出现三脚架、摄影机、滑轨、分体机头等器材实体词。",
    "R21": "P1 光影材质统一，防纯黑死背景、塑料蜡质肤质、脸部发亮与色温漂移。",
    "R22": "P1 30秒容量与节拍合理（对白≤55词），能连续完成的表演不碎切。",
    "R23": "P1 声音须有空间与剪辑逻辑（J-cut/L-cut、门洞透视、听程与环境声）。",
    "R24": "P1 后段不得降质简化；禁止无证据自打高分；程序可验项必须实跑脚本。",
}


def _resolve_research_root() -> Path | None:
    if RESEARCH_DOCS_ROOT.exists():
        return RESEARCH_DOCS_ROOT
    fallback = WORKSPACE_ROOT / "zxx-project-director-25" / "前期研究"
    if fallback.exists():
        return fallback
    return None


def _parse_frontmatter(md_text: str, fallback_name: str) -> tuple[str, str]:
    """Parse YAML frontmatter name & description from SKILL.md."""
    name = fallback_name
    desc = ""
    if md_text.startswith("---"):
        parts = md_text.split("---", 2)
        if len(parts) >= 3:
            try:
                meta = yaml.safe_load(parts[1]) or {}
                if isinstance(meta, dict):
                    name = str(meta.get("name") or fallback_name).strip()
                    desc = str(meta.get("description") or "").strip()
            except Exception:
                pass
    if not desc:
        for line in md_text.splitlines():
            s = line.strip()
            if s and not s.startswith("#") and not s.startswith("---"):
                desc = s[:220]
                break
    return name, desc


def _extract_heading(md_text: str, fallback: str) -> str:
    for line in md_text.splitlines():
        s = line.strip()
        if s.startswith("# "):
            return s[2:].strip()
    return fallback


def _index_skill_dir(skill_dir: Path, source_group: str) -> dict[str, Any] | None:
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists():
        return None
    try:
        text = skill_md.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return None
    name, desc = _parse_frontmatter(text, skill_dir.name)
    refs: list[dict[str, Any]] = []
    ref_dir = skill_dir / "references"
    if ref_dir.exists() and ref_dir.is_dir():
        for rf in sorted(ref_dir.rglob("*.md")):
            try:
                rtext = rf.read_text(encoding="utf-8", errors="ignore")
                refs.append({
                    "name": rf.name,
                    "title": _extract_heading(rtext, rf.stem),
                    "path": str(rf),
                    "char_count": len(rtext),
                })
            except Exception:
                continue
    scripts: list[str] = []
    scripts_dir = skill_dir / "scripts"
    if scripts_dir.exists() and scripts_dir.is_dir():
        scripts = sorted(p.name for p in scripts_dir.iterdir() if p.is_file() and not p.name.startswith("."))

    return {
        "id": skill_dir.name,
        "name": name,
        "description": desc,
        "source_group": source_group,
        "skill_md_path": str(skill_md),
        "char_count": len(text),
        "references": refs,
        "scripts": scripts,
    }


def load_r_rules_table() -> dict[str, dict[str, str]]:
    """Parse R01–R24 from 02-七栏短剧导演-项目版/references/historical-repair-kb.md (read-only)."""
    kb_path = SKILLS_ROOT / "02-七栏短剧导演-项目版" / "references" / "historical-repair-kb.md"
    rules: dict[str, dict[str, str]] = {}
    if kb_path.exists():
        text = kb_path.read_text(encoding="utf-8", errors="ignore")
        # Parse P0 table rows: | **R01** | err | case |
        for line in text.splitlines():
            m = re.match(r"^\|\s*\*\*(R\d+(?:[–\-]\d+)?)\*\*\s*\|\s*([^|]+)\|\s*([^|]+)\|", line.strip())
            if m:
                code = m.group(1).strip()
                rules[code] = {
                    "code": code,
                    "severity": "P0",
                    "summary": m.group(2).strip(),
                    "cases": m.group(3).strip(),
                }
                continue
            # Parse P1 bullet rows: - **R15 关键人物反应缺失**：...
            m2 = re.match(r"^-\s*\*\*(R\d+)\s+([^*]+)\*\*[：:]\s*(.+)$", line.strip())
            if m2:
                code = m2.group(1).strip()
                rules[code] = {
                    "code": code,
                    "severity": "P1",
                    "summary": f"{m2.group(2).strip()}：{m2.group(3).strip()}",
                    "cases": "",
                }

    # Ensure fallback coverage for all core codes
    for code, summary in FALLBACK_R_RULES.items():
        if code not in rules:
            rules[code] = {
                "code": code,
                "severity": "P0" if summary.startswith("P0") else "P1",
                "summary": summary,
                "cases": "",
            }
    return rules


def build_knowledge_index() -> dict[str, Any]:
    """Read-only index of ALL project skills, global short-drama skills, research docs & R01–R24 KB."""
    project_skills: list[dict[str, Any]] = []
    if SKILLS_ROOT.exists():
        for d in sorted(SKILLS_ROOT.iterdir()):
            if d.is_dir() and not d.name.startswith("."):
                entry = _index_skill_dir(d, "project_migration")
                if entry:
                    project_skills.append(entry)

    global_skills: list[dict[str, Any]] = []
    preferred_global = {
        "zxx-screenwriting-studio",
        "script-character-assets",
        "image-asset-prompt-director",
        "zhao-xiaoxi-film-encyclopedia",
        "cecil-screenplay-research",
        "zxx-project-scene-prompt-25",
    }
    if GLOBAL_SKILLS_ROOT.exists():
        for d in sorted(GLOBAL_SKILLS_ROOT.iterdir()):
            if (d.is_dir() or d.is_symlink()) and not d.name.startswith("."):
                if d.name in preferred_global or (d / "SKILL.md").exists():
                    entry = _index_skill_dir(d, "global_agents")
                    if entry:
                        global_skills.append(entry)

    custom_root = get_custom_knowledge_root()
    custom_skills: list[dict[str, Any]] = []
    custom_skills_dir = custom_root / "skills"
    if custom_skills_dir.exists():
        for d in sorted(custom_skills_dir.iterdir()):
            if d.is_dir() and not d.name.startswith("."):
                entry = _index_skill_dir(d, "custom_admin")
                if entry:
                    entry["editable"] = True
                    entry["deletable"] = True
                    custom_skills.append(entry)

    research_docs: list[dict[str, Any]] = []
    research_root = _resolve_research_root()
    if research_root:
        for md in sorted(research_root.rglob("*.md")):
            if md.name.startswith("."):
                continue
            try:
                txt = md.read_text(encoding="utf-8", errors="ignore")
                rel = str(md.relative_to(research_root))
                research_docs.append({
                    "name": md.name,
                    "relative_path": rel,
                    "title": _extract_heading(txt, md.stem),
                    "path": str(md),
                    "char_count": len(txt),
                    "source_group": "research_docs",
                    "deletable": False,
                })
            except Exception:
                continue

    custom_docs: list[dict[str, Any]] = []
    custom_docs_dir = custom_root / "film_knowledge"
    if custom_docs_dir.exists():
        for md in sorted(custom_docs_dir.rglob("*.md")):
            if md.name.startswith("."):
                continue
            try:
                txt = md.read_text(encoding="utf-8", errors="ignore")
                rel = str(md.relative_to(custom_docs_dir))
                doc_entry = {
                    "name": md.name,
                    "relative_path": f"自定义影视库/{rel}",
                    "title": _extract_heading(txt, md.stem),
                    "path": str(md),
                    "char_count": len(txt),
                    "source_group": "custom_admin",
                    "deletable": True,
                }
                custom_docs.append(doc_entry)
                research_docs.insert(0, doc_entry)
            except Exception:
                continue

    all_skill_lists = project_skills + global_skills + custom_skills
    r_rules = load_r_rules_table()
    total_refs = sum(len(s["references"]) for s in all_skill_lists)
    total_chars = (
        sum(s["char_count"] + sum(r["char_count"] for r in s["references"]) for s in all_skill_lists)
        + sum(d["char_count"] for d in research_docs)
    )

    return {
        "roots": {
            "project_skills": str(SKILLS_ROOT),
            "global_skills": str(GLOBAL_SKILLS_ROOT),
            "research_docs": str(research_root) if research_root else None,
            "custom_knowledge": str(custom_root),
        },
        "stats": {
            "project_skill_count": len(project_skills),
            "global_skill_count": len(global_skills),
            "custom_skill_count": len(custom_skills),
            "custom_doc_count": len(custom_docs),
            "reference_doc_count": total_refs,
            "research_doc_count": len(research_docs),
            "r_rule_count": len(r_rules),
            "total_indexed_chars": total_chars,
            "estimated_full_kb_tokens": int(total_chars * 0.75),
        },
        "project_skills": project_skills,
        "global_skills": global_skills,
        "custom_skills": custom_skills,
        "custom_docs": custom_docs,
        "research_docs": research_docs,
        "r_rules": list(r_rules.values()),
    }


def _allowed_knowledge_roots() -> list[Path]:
    roots: list[Path] = []
    custom_root = get_custom_knowledge_root()
    for candidate in (SKILLS_ROOT, GLOBAL_SKILLS_ROOT, _resolve_research_root(), custom_root):
        if candidate and candidate.exists():
            roots.append(candidate.resolve())
            # Also allow symlink targets inside GLOBAL_SKILLS_ROOT
            if candidate == GLOBAL_SKILLS_ROOT:
                for child in candidate.iterdir():
                    if child.is_symlink():
                        try:
                            roots.append(child.resolve())
                        except Exception:
                            pass
    return roots


def _safe_slug(name: str, fallback: str = "custom-item") -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", (name or "").strip()).strip("-_")
    return cleaned[:80] or fallback


def _assert_admin_user(acting_user: dict[str, Any] | None) -> None:
    """Service-layer RBAC guard: if a user context is passed, require role == 'admin'."""
    if acting_user is not None and acting_user.get("role") != "admin":
        raise PermissionError("仅管理员可调用、修改或新增思考 Skill 与影视知识库（当前账号角色：普通成员）")


def create_custom_skill(
    skill_id: str,
    name: str,
    description: str,
    content: str,
    acting_user: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Admin-only: create a new thinking/workflow skill with valid SKILL.md frontmatter."""
    _assert_admin_user(acting_user)
    slug = _safe_slug(skill_id or name, "custom-skill")
    title = (name or slug).strip()
    desc = (description or "").strip() or f"管理员新增自定义技能：{title}"
    body = (content or "").strip()
    if not body:
        raise ValueError("Skill 正文内容不能为空")

    custom_root = get_custom_knowledge_root()
    skill_dir = custom_root / "skills" / slug
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_md = skill_dir / "SKILL.md"
    if not body.startswith("---"):
        safe_desc = desc.replace('"', "'")
        front = f'---\nname: {slug}\ndescription: "{safe_desc}"\n---\n\n# {title}\n\n'
        full_text = front + body + "\n"
    else:
        full_text = body + "\n"
    skill_md.write_text(full_text, encoding="utf-8")
    return {
        "ok": True,
        "id": slug,
        "name": title,
        "path": str(skill_md),
        "char_count": len(full_text),
    }


def create_custom_knowledge_doc(
    title: str,
    content: str,
    filename: str = "",
    acting_user: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Admin-only: create a new film/director knowledge document (.md)."""
    _assert_admin_user(acting_user)
    clean_title = (title or "").strip()
    body = (content or "").strip()
    if not clean_title:
        raise ValueError("文档标题不能为空")
    if not body:
        raise ValueError("文档内容不能为空")

    stem = _safe_slug(Path(filename).stem if filename else clean_title, "film-knowledge")
    custom_root = get_custom_knowledge_root()
    docs_dir = custom_root / "film_knowledge"
    docs_dir.mkdir(parents=True, exist_ok=True)
    target = docs_dir / f"{stem}.md"
    full_text = body if body.startswith("#") else f"# {clean_title}\n\n{body}"
    target.write_text(full_text.strip() + "\n", encoding="utf-8")
    return {
        "ok": True,
        "title": clean_title,
        "filename": target.name,
        "path": str(target),
        "char_count": len(full_text),
    }


def update_knowledge_doc(
    doc_path: str,
    content: str,
    acting_user: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Admin-only: edit an indexed skill or film knowledge document (creates timestamped backup first)."""
    _assert_admin_user(acting_user)
    target = Path(doc_path).resolve()
    allowed = _allowed_knowledge_roots()
    if not any(root == target or root in target.parents for root in allowed):
        raise PermissionError("仅允许修改已索引的短剧技能库与影视知识库文档")
    if not target.exists() or not target.is_file():
        raise FileNotFoundError(f"知识文档不存在: {doc_path}")
    if target.suffix.lower() not in (".md", ".txt", ".json", ".yaml", ".yml"):
        raise ValueError("仅支持编辑 Markdown / 文本类知识文件")

    # Backup original content before overwriting
    bak_dir = get_custom_knowledge_root() / "_backups"
    bak_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    bak_path = bak_dir / f"{target.stem}_{ts}{target.suffix}"
    bak_path.write_text(target.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")

    new_text = (content or "").rstrip() + "\n"
    target.write_text(new_text, encoding="utf-8")
    return {
        "ok": True,
        "path": str(target),
        "backup_path": str(bak_path),
        "char_count": len(new_text),
        "title": _extract_heading(new_text, target.stem),
    }


def delete_custom_knowledge_doc(
    doc_path: str,
    acting_user: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Admin-only: delete a custom skill/knowledge document (strictly confined to CUSTOM_KNOWLEDGE_ROOT)."""
    _assert_admin_user(acting_user)
    custom_root = get_custom_knowledge_root().resolve()
    target = Path(doc_path).resolve()
    if custom_root not in target.parents:
        raise PermissionError("为防止误删核心系统技能，仅允许删除管理员自定义新增的 Skill 或影视知识文档")
    if not target.exists():
        raise FileNotFoundError(f"文档不存在: {doc_path}")
    if target.name == "SKILL.md" and target.parent.parent.resolve() == (custom_root / "skills").resolve():
        import shutil
        shutil.rmtree(target.parent)
        return {"ok": True, "deleted": str(target.parent)}
    target.unlink()
    return {"ok": True, "deleted": str(target)}


def read_knowledge_doc(
    doc_path: str,
    max_chars: int = 30000,
    acting_user: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Admin-gated preview of a skill or research markdown file (strictly confined to indexed roots)."""
    _assert_admin_user(acting_user)
    target = Path(doc_path).resolve()
    allowed = _allowed_knowledge_roots()
    if not any(root == target or root in target.parents for root in allowed):
        raise PermissionError("仅允许只读访问已索引的短剧技能库与前期研究文档")
    if not target.exists() or not target.is_file():
        raise FileNotFoundError(f"知识文档不存在: {doc_path}")
    if target.suffix.lower() not in (".md", ".txt", ".json", ".yaml", ".yml"):
        raise ValueError("仅支持读取 Markdown / 文本类知识文件")

    content = target.read_text(encoding="utf-8", errors="ignore")
    truncated = len(content) > max_chars
    return {
        "path": str(target),
        "name": target.name,
        "title": _extract_heading(content, target.stem),
        "char_count": len(content),
        "truncated": truncated,
        "content": content[:max_chars],
    }


def _read_compact_excerpt(path: Path, max_chars: int = 700) -> str:
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8", errors="ignore").strip()
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + "\n...(已按 0-Token 路由截断保留核心段)"


def analyze_segment_risks(
    script_text: str,
    dialogue_lines: list[str] | None = None,
    asset_flags: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """0-Token scene-risk analyzer that dynamically selects ONLY matching R01–R24 rules & skill excerpts."""
    combined = (script_text or "") + "\n" + "\n".join(dialogue_lines or [])
    r_rules = load_r_rules_table()

    matched_risks: list[dict[str, Any]] = []
    selected_r_codes: list[str] = list(CORE_P0_CODES)
    checklists: list[str] = []
    ref_files_needed: set[str] = set()

    for rule in RISK_RULES:
        hits: list[str] = []
        for pat in rule["patterns"]:
            found = re.findall(pat, combined, flags=re.IGNORECASE)
            if found:
                hits.extend(found[:4])
        if hits:
            unique_hits = list(dict.fromkeys(h.strip() for h in hits if h.strip()))[:6]
            matched_risks.append({
                "id": rule["id"],
                "label": rule["label"],
                "severity": rule["severity"],
                "matched_keywords": unique_hits,
                "r_codes": rule["r_codes"],
                "checklist": rule["checklist"],
            })
            for rc in rule["r_codes"]:
                if rc not in selected_r_codes:
                    selected_r_codes.append(rc)
            checklists.append(f"- 【{rule['label']}】{rule['checklist']}")
            ref_files_needed.update(rule["refs"])

    # If asset flags (P0 missing / yellow warnings) exist, inject 04/05 asset lock rules
    has_asset_risk = bool(asset_flags)
    if has_asset_risk:
        matched_risks.append({
            "id": "asset_flags",
            "label": "资产缺图/标黄警示",
            "severity": "P0",
            "matched_keywords": [str(f.get("name", "")) for f in (asset_flags or [])[:4]],
            "r_codes": ["R02", "R10–11"],
            "checklist": "核查缺图/标黄场景与人设：有手搓图只认手搓列；缺机位或改时段按 04/05 技能出补图后再进闸门 2。",
        })
        checklists.append("- 【资产缺图/标黄】严禁引用未核实资产；缺图/改图遵循 04-短剧场景资产制作 & 05-图像资产提示词 锁定空间与身份。")

    # Assemble only the selected R-rules
    selected_rules: list[dict[str, str]] = []
    for code in selected_r_codes:
        if code in r_rules:
            selected_rules.append(r_rules[code])

    # Pull targeted short excerpts from 02/03/04/05 skills
    excerpts: list[dict[str, str]] = []
    dir_refs = SKILLS_ROOT / "02-七栏短剧导演-项目版" / "references"
    qa_review = SKILLS_ROOT / "03-短剧独立导演质检" / "references" / "review.md"

    # Always include concise 7-column structural rules & A05 rubric anchor
    seven_fields_path = dir_refs / "seven-fields.md"
    if seven_fields_path.exists():
        excerpts.append({
            "source": "02-七栏短剧导演-项目版/references/seven-fields.md",
            "excerpt": _read_compact_excerpt(seven_fields_path, 550),
        })
    if "short-drama-patterns.md" in ref_files_needed and (dir_refs / "short-drama-patterns.md").exists():
        excerpts.append({
            "source": "02-七栏短剧导演-项目版/references/short-drama-patterns.md",
            "excerpt": _read_compact_excerpt(dir_refs / "short-drama-patterns.md", 550),
        })
    if qa_review.exists():
        excerpts.append({
            "source": "03-短剧独立导演质检/references/review.md",
            "excerpt": "A05 独立质检铁律：默认总分≥95分、每项≥80%、P0=0、最多2轮自动返修。10项评分：story(15)+direction(15)+camera(12)+light(10)+acting(12)+space(10)+editing(8)+sound(8)+assets(5)+execution(5)=100分；8项硬规则（dialogue/plot/cast/scene/space/duration/format/references）一票否决。",
        })
    if has_asset_risk:
        asset_04 = SKILLS_ROOT / "04-短剧场景资产制作" / "SKILL.md"
        if asset_04.exists():
            excerpts.append({
                "source": "04-短剧场景资产制作/SKILL.md",
                "excerpt": _read_compact_excerpt(asset_04, 420),
            })
        asset_05 = SKILLS_ROOT / "05-图像资产提示词" / "SKILL.md"
        if asset_05.exists():
            excerpts.append({
                "source": "05-图像资产提示词/SKILL.md",
                "excerpt": _read_compact_excerpt(asset_05, 420),
            })

    # Build compact, high-precision prompt injection block
    lines = [
        "### 赵小惜短剧经验库 · 本段定向注入防线（0-Token 风险路由）",
        f"- 命中风险类型：{', '.join(r['label'] for r in matched_risks) if matched_risks else '常规标准场次（启用核心 P0 底座）'}",
        "",
        "#### 必守 R 条款（历史返修前置防线）",
    ]
    for r in selected_rules:
        lines.append(f"- **{r['code']} ({r['severity']})**：{r['summary']}")
    if checklists:
        lines.append("")
        lines.append("#### 本场强制执行清单")
        lines.extend(checklists)
    if excerpts:
        lines.append("")
        lines.append("#### 关联技能要点")
        for ex in excerpts:
            lines.append(f"- [{ex['source']}] {ex['excerpt']}")

    injected_block = "\n".join(lines)
    est_packet_tokens = max(200, int(len(injected_block) * 0.75))
    # Full KB baseline (all 11+ skills + research docs typically ~45k-80k tokens)
    full_kb_tokens = 48000
    saved_tokens = max(0, full_kb_tokens - est_packet_tokens)

    return {
        "risk_count": len(matched_risks),
        "matched_risks": matched_risks,
        "selected_r_codes": selected_r_codes,
        "selected_rules": selected_rules,
        "checklists": checklists,
        "excerpts": excerpts,
        "injected_experience_prompt": injected_block,
        "estimated_packet_tokens": est_packet_tokens,
        "estimated_saved_tokens": saved_tokens,
    }


async def invoke_thinking_skill(
    skill_id: str,
    input_text: str,
    extra_instructions: str = "",
    provider_override: str | None = None,
    model_override: str | None = None,
    acting_user: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Admin-only: invoke an indexed Thinking Skill (`思考用到的 Skill`) on input script/notes."""
    if acting_user is None:
        raise PermissionError("请先使用管理员账号登录后再调用思考 Skill")
    _assert_admin_user(acting_user)

    target_key = (skill_id or "").strip()
    if not target_key:
        raise ValueError("请选择要调用的思考 Skill")
    clean_input = (input_text or "").strip()
    if not clean_input:
        raise ValueError("请输入需要思考 Skill 分析的剧本片段或创作指令")

    index = build_knowledge_index()
    all_skills = (
        index.get("custom_skills", [])
        + index.get("project_skills", [])
        + index.get("global_skills", [])
    )
    matched = next(
        (
            s for s in all_skills
            if s.get("id") == target_key
            or s.get("name") == target_key
            or s.get("skill_md_path") == target_key
        ),
        None,
    )
    if not matched:
        raise FileNotFoundError(f"未找到思考 Skill: {target_key}")

    skill_md_path = Path(matched["skill_md_path"])
    skill_content = skill_md_path.read_text(encoding="utf-8", errors="ignore")[:12000]
    risk_ctx = analyze_segment_risks(clean_input)

    system_prompt = (
        f"你是 ZXX Drama Studio 管理员专属【思考 Skill 执行引擎】，当前正在调用技能：{matched['name']} ({matched['id']})。\n"
        f"请严格遵循以下 SKILL.md 规范与短剧经验防线，输出结构清晰、可直接落地的导演推演与执行结论：\n\n"
        f"--- SKILL.md 摘要 ---\n{skill_content}\n"
    )
    user_prompt = (
        f"【待处理素材 / 需求】\n{clean_input}\n\n"
        f"{risk_ctx['injected_experience_prompt']}\n"
    )
    if extra_instructions.strip():
        user_prompt += f"\n【管理员补充指令】\n{extra_instructions.strip()}\n"

    from backend.services import llm_provider_service
    from backend.services.settings_service import load_settings

    cfg = load_settings()
    if provider_override:
        cfg.setdefault("llm", {})["provider"] = provider_override
    if model_override:
        cfg.setdefault("llm", {})["director_model"] = model_override

    try:
        llm_res = await llm_provider_service.call_llm(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            role="director",
            settings=cfg,
        )
        output_text = llm_res.get("text") or ""
        model_used = llm_res.get("model") or cfg.get("llm", {}).get("director_model", "")
        provider_used = llm_res.get("provider") or cfg.get("llm", {}).get("provider", "")
        tokens_used = int(llm_res.get("tokens") or 0)
    except Exception as exc:
        # Fallback to deterministic structured director reasoning so skill invocation remains reliable
        output_text = (
            f"### 【{matched['name']}】思考推演结果（本地模拟兜底）\n\n"
            f"- **技能来源**：`{matched['source_group']}` (`{matched['id']}`)\n"
            f"- **命中风险路由**：{', '.join(r['label'] for r in risk_ctx['matched_risks']) or '常规标准场次'}\n"
            f"- **核心必守条款**：{', '.join(risk_ctx['selected_r_codes'])}\n"
            f"- **素材核心提炼**：共 {len(clean_input)} 字，建议优先锁定空间锚点、人物朝向与对白逐字一致性。\n"
            f"- **说明**：在线模型暂不可达 ({exc})，已按本地 0-Token 规则库完成预推演。"
        )
        model_used = "simulated-skill-router"
        provider_used = "simulated_reasoning"
        tokens_used = 0

    return {
        "ok": True,
        "skill_id": matched["id"],
        "skill_name": matched["name"],
        "source_group": matched["source_group"],
        "output": output_text,
        "risk_routing": {
            "risk_count": risk_ctx["risk_count"],
            "selected_r_codes": risk_ctx["selected_r_codes"],
        },
        "model": model_used,
        "provider": provider_used,
        "tokens_used": tokens_used,
    }
