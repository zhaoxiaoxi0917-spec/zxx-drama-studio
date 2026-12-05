"""File upload/import (script .md/.txt/.docx, local images) & multi-format export (.txt, .md, .docx, .zip)."""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape as xml_escape

from PIL import Image

from backend.services.script_parser import DEFAULT_COST_CONTROL_MAX_WORDS, parse_script_markdown, save_segmentation_outputs
from backend.services.workspace_scanner import (
    _load_or_init_state,
    discover_segments,
    load_project_assets,
    save_project_state,
)


def _safe_filename(name: str, fallback: str = "export") -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n]+', "_", (name or "").strip()).strip(" ._")
    return cleaned[:100] or fallback


def extract_text_from_docx_bytes(raw_bytes: bytes) -> str:
    """Extract plain Markdown-friendly text from a .docx Word document without external libraries."""
    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError("无效的 .docx 文件（缺少 word/document.xml）")
        xml_bytes = zf.read("word/document.xml")

    root = ET.fromstring(xml_bytes)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paragraphs: list[str] = []

    for p in root.findall(".//w:body/w:p", ns):
        style_el = p.find("./w:pPr/w:pStyle", ns)
        style_val = ""
        if style_el is not None:
            style_val = style_el.attrib.get(f"{{{ns['w']}}}val", "")

        runs_text: list[str] = []
        for t in p.findall(".//w:t", ns):
            if t.text:
                runs_text.append(t.text)
        line = "".join(runs_text).strip()
        if not line:
            paragraphs.append("")
            continue
        if style_val.lower() in ("heading1", "1", "title"):
            paragraphs.append(f"# {line}")
        elif style_val.lower() in ("heading2", "2"):
            paragraphs.append(f"## {line}")
        elif style_val.lower() in ("heading3", "3"):
            paragraphs.append(f"### {line}")
        elif line.startswith("• "):
            paragraphs.append(f"- {line[2:].strip()}")
        else:
            paragraphs.append(line)

    # Collapse excessive blank lines
    out_lines: list[str] = []
    blank_streak = 0
    for ln in paragraphs:
        if not ln:
            blank_streak += 1
            if blank_streak <= 1:
                out_lines.append("")
        else:
            blank_streak = 0
            out_lines.append(ln)
    return "\n".join(out_lines).strip() + "\n"


def build_docx_bytes(title: str, markdown_text: str, subtitle: str = "") -> bytes:
    """Build a styled OpenXML .docx document directly in memory (0 external dependencies).

    Supports H1/H2/H3 headings, bullet items, code/fence blocks, bold spans (**...**), and clean CJK typography.
    """
    content_types_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>"""

    rels_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""

    doc_rels_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""

    styles_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:docDefaults>
    <w:rPrDefault>
      <w:rPr>
        <w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="PingFang SC" w:cs="Calibri"/>
        <w:sz w:val="21"/>
        <w:szCs w:val="21"/>
        <w:color w:val="1E293B"/>
      </w:rPr>
    </w:rPrDefault>
    <w:pPrDefault>
      <w:pPr>
        <w:spacing w:after="100" w:line="300" w:lineRule="auto"/>
      </w:pPr>
    </w:pPrDefault>
  </w:docDefaults>
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/>
    <w:pPr><w:spacing w:before="240" w:after="120"/><w:keepNext/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="34"/><w:color w:val="0F172A"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading2">
    <w:name w:val="heading 2"/>
    <w:pPr><w:spacing w:before="200" w:after="90"/><w:keepNext/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="26"/><w:color w:val="1D4ED8"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading3">
    <w:name w:val="heading 3"/>
    <w:pPr><w:spacing w:before="140" w:after="60"/><w:keepNext/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="23"/><w:color w:val="0F172A"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="CodeBlock">
    <w:name w:val="Code Block"/>
    <w:pPr>
      <w:shd w:val="clear" w:color="auto" w:fill="F1F5F9"/>
      <w:spacing w:before="40" w:after="40" w:line="260" w:lineRule="auto"/>
      <w:ind w:left="180" w:right="180"/>
    </w:pPr>
    <w:rPr>
      <w:rFonts w:ascii="Menlo" w:hAnsi="Menlo" w:eastAsia="PingFang SC"/>
      <w:sz w:val="19"/>
      <w:color w:val="0F172A"/>
    </w:rPr>
  </w:style>
</w:styles>"""

    def _clean_xml_chars(s: str) -> str:
        # Remove control chars invalid in XML 1.0
        return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s or "")

    def _runs_xml(line_text: str, force_bold: bool = False) -> str:
        parts = re.split(r"(\*\*[^*]+\*\*)", _clean_xml_chars(line_text))
        out: list[str] = []
        for part in parts:
            if not part:
                continue
            is_bold = force_bold or (part.startswith("**") and part.endswith("**") and len(part) > 4)
            raw_txt = part[2:-2] if (part.startswith("**") and part.endswith("**") and len(part) > 4) else part
            escaped = xml_escape(raw_txt)
            rpr = "<w:rPr><w:b/></w:rPr>" if is_bold else ""
            out.append(f'<w:r>{rpr}<w:t xml:space="preserve">{escaped}</w:t></w:r>')
        return "".join(out) or '<w:r><w:t xml:space="preserve"></w:t></w:r>'

    def _para_xml(line_text: str, style: str = "", bold: bool = False) -> str:
        ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
        return f"<w:p>{ppr}{_runs_xml(line_text, force_bold=bold)}</w:p>"

    body_paras: list[str] = []
    if title.strip():
        body_paras.append(_para_xml(title.strip(), style="Heading1"))
    if subtitle.strip():
        body_paras.append(_para_xml(subtitle.strip()))

    in_code = False
    for raw_line in (markdown_text or "").splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            body_paras.append(_para_xml(raw_line, style="CodeBlock"))
            continue
        if not stripped:
            body_paras.append("<w:p/>")
            continue
        if stripped in ("---", "***", "___"):
            body_paras.append(
                '<w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="CBD5E1"/></w:pBdr></w:pPr></w:p>'
            )
            continue
        if stripped.startswith("# "):
            body_paras.append(_para_xml(stripped[2:].strip(), style="Heading1"))
        elif stripped.startswith("## "):
            body_paras.append(_para_xml(stripped[3:].strip(), style="Heading2"))
        elif stripped.startswith("### ") or (stripped.startswith("【") and stripped.endswith("】") and len(stripped) <= 20):
            txt = stripped[4:].strip() if stripped.startswith("### ") else stripped
            body_paras.append(_para_xml(txt, style="Heading3"))
        elif re.match(r"^\d+(?:\.\d+)?\s*[—\-–~～]\s*\d+(?:\.\d+)?\s*秒\s*[｜|]\s*镜\s*\d+", stripped):
            body_paras.append(_para_xml(stripped, bold=True))
        elif stripped.startswith(("- ", "* ", "• ")):
            body_paras.append(_para_xml(f"• {stripped[2:].strip()}"))
        else:
            body_paras.append(_para_xml(raw_line))

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        + "".join(body_paras)
        + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1200" w:right="1200" w:bottom="1200" w:left="1200"/></w:sectPr>'
        "</w:body></w:document>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("word/_rels/document.xml.rels", doc_rels_xml)
        zf.writestr("word/styles.xml", styles_xml)
        zf.writestr("word/document.xml", document_xml)
    return buf.getvalue()


def import_uploaded_script(
    project_dir: Path,
    filename: str,
    raw_bytes: bytes,
    auto_parse: bool = True,
    max_words: int = DEFAULT_COST_CONTROL_MAX_WORDS,
) -> dict[str, Any]:
    """Save an uploaded screenplay (.md / .txt / .docx) into the project, bind script_path, and optionally segment."""
    if not raw_bytes:
        raise ValueError("上传的剧本文件为空")
    ext = Path(filename or "script.md").suffix.lower()
    if ext not in (".md", ".txt", ".docx", ".markdown"):
        raise ValueError(f"不支持的剧本文件格式 ({ext})，请上传 .md / .txt / .docx")

    if ext == ".docx":
        text = extract_text_from_docx_bytes(raw_bytes)
        stem = _safe_filename(Path(filename).stem, "原剧本")
        target_name = f"{stem}.md"
    else:
        text = raw_bytes.decode("utf-8-sig", errors="replace")
        stem = _safe_filename(Path(filename).stem, "原剧本")
        target_name = f"{stem}.md" if ext == ".txt" else f"{stem}{ext}"

    dest_dir = project_dir / "01_原剧本"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / target_name
    dest_path.write_text(text, encoding="utf-8")

    state = save_project_state(project_dir, {"script_path": str(dest_path)})
    parsed = None
    saved_meta = None
    if auto_parse:
        ep_range = None
        if state.get("episode_range") and len(state["episode_range"]) == 2:
            ep_range = (int(state["episode_range"][0]), int(state["episode_range"][1]))
        parsed = parse_script_markdown(dest_path, max_words_per_segment=max_words, episode_range=ep_range)
        saved_meta = save_segmentation_outputs(project_dir, parsed)

    return {
        "ok": True,
        "script_path": str(dest_path),
        "char_count": len(text),
        "converted_from_docx": ext == ".docx",
        "project": state,
        "segmentation": parsed,
        "saved": saved_meta,
    }


def import_uploaded_asset_image(
    project_dir: Path,
    filename: str,
    raw_bytes: bytes,
    category: str = "scenes",
    asset_name: str = "",
    as_candidate_for_key: str = "",
) -> dict[str, Any]:
    """Validate and save an uploaded reference/candidate image (.png/.jpg/.jpeg/.webp) into the project gallery."""
    if not raw_bytes:
        raise ValueError("上传的图片为空")

    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img.verify()
        img = Image.open(io.BytesIO(raw_bytes))
        width, height = img.size
        fmt = (img.format or "PNG").upper()
    except Exception as exc:
        raise ValueError(f"上传文件不是有效图片: {exc}") from exc

    ext_map = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
    ext = ext_map.get(fmt, Path(filename or "image.png").suffix.lower() or ".png")
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        ext = ".png"

    cat_norm = (category or "scenes").strip().lower()
    folder_map = {
        "scene": "02_场景资产",
        "scenes": "02_场景资产",
        "prop": "03_道具资产",
        "props": "03_道具资产",
        "cast": "04_人设索引",
    }
    sub_name = folder_map.get(cat_norm, "02_场景资产")
    dest_dir = project_dir / sub_name
    dest_dir.mkdir(parents=True, exist_ok=True)

    base_stem = _safe_filename(asset_name or Path(filename or "asset").stem, "asset")
    sha12 = hashlib.sha256(raw_bytes).hexdigest()[:12]
    dest_path = dest_dir / f"{base_stem}_{sha12[:6]}{ext}"
    dest_path.write_bytes(raw_bytes)

    candidate_record = None
    if as_candidate_for_key:
        from backend.services.image_gen_service import _append_manifest_candidate

        candidate_record = {
            "asset_key": as_candidate_for_key,
            "name": asset_name or base_stem,
            "channel": "local_upload",
            "model": "user_upload",
            "aspect_ratio": f"{width}:{height}",
            "prompt": "用户网页直传图片",
            "base_image_path": None,
            "candidate_path": str(dest_path),
            "width": width,
            "height": height,
            "status": "candidate",
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        _append_manifest_candidate(project_dir, candidate_record)

    return {
        "ok": True,
        "filename": dest_path.name,
        "path": str(dest_path),
        "category": sub_name,
        "width": width,
        "height": height,
        "size_bytes": len(raw_bytes),
        "candidate_record": candidate_record,
    }


def list_project_analyses(project_dir: Path) -> list[dict[str, Any]]:
    """Discover all generated or existing director analysis Markdown files in the project."""
    found: list[dict[str, Any]] = []
    seen_paths: set[Path] = set()
    search_dirs = [
        project_dir / "_workflow" / "analyses",
        project_dir / "01_原剧本",
        project_dir,
    ]
    for d in search_dirs:
        if not d.is_dir():
            continue
        for md in sorted(d.glob("*.md")):
            rp = md.resolve()
            if rp in seen_paths:
                continue
            if "原剧本" in md.name and "分析" not in md.name:
                continue
            seen_paths.add(rp)
            st = md.stat()
            scope = "ALL"
            m_ep = re.search(r"EP(\d+)|第\s*(\d+)\s*集", md.name, re.IGNORECASE)
            if m_ep:
                ep_n = int(m_ep.group(1) or m_ep.group(2))
                scope = f"EP{ep_n:02d}"
            found.append({
                "id": md.stem,
                "scope": scope,
                "filename": md.name,
                "path": str(md),
                "size_bytes": st.st_size,
                "mtime": st.st_mtime,
            })
    found.sort(key=lambda x: x["mtime"], reverse=True)
    return found


def build_episode_markdown_bundle(project_dir: Path, episode: str = "EP01") -> tuple[str, str]:
    """Assemble a complete episode document (Analysis + Gate 0 Plan + All 7-Column Prompts + A05 Reviews)."""
    state = _load_or_init_state(project_dir)
    proj_name = state.get("name") or project_dir.name
    ep_code = (episode or "EP01").strip().upper()
    if re.fullmatch(r"\d+", ep_code):
        ep_code = f"EP{int(ep_code):02d}"

    lines: list[str] = [
        f"# 《{proj_name}》{ep_code} · 导演分析与七栏分镜提示词全集",
        "",
        f"- 导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 剧目 IP：{state.get('novel_id') or '未登记'}",
        f"- 项目目录：{project_dir}",
        "",
    ]

    # 1) Include matching episode/series analysis if available
    for ana in list_project_analyses(project_dir):
        if ana["scope"] in (ep_code, "ALL"):
            try:
                ana_txt = Path(ana["path"]).read_text(encoding="utf-8").strip()
                if ana_txt:
                    lines.extend([
                        "---",
                        f"## 一、导演与剧作分析（{ana['filename']}）",
                        "",
                        ana_txt,
                        "",
                    ])
                    break
            except OSError:
                pass

    # 2) Gate 0 segment planning table
    for seg_cand in (project_dir / "_workflow" / "segmentation.json", project_dir / "05_分段规划" / "segmentation.json"):
        if seg_cand.exists():
            try:
                seg_json = json.loads(seg_cand.read_text(encoding="utf-8"))
                ep_plan = next(
                    (e for e in (seg_json.get("episodes") or []) if str(e.get("episode", "")).upper() == ep_code),
                    None,
                )
                if ep_plan:
                    lines.extend([
                        "---",
                        f"## 二、{ep_code} 分段规划一览（共 {len(ep_plan.get('segments') or [])} 段 · {ep_plan.get('total_english_words', 0)} 英文词）",
                        "",
                    ])
                    for s in ep_plan.get("segments") or []:
                        lines.append(
                            f"- **{s['segment_id']}**｜场次：{', '.join(s.get('scene_ids') or []) or '无'}｜"
                            f"词数：{s.get('english_words', 0)} 词（约 {s.get('estimated_speech_seconds', 0)}s 人声）｜"
                            f"节拍：{s.get('dramatic_beat', '')}"
                        )
                    lines.append("")
                break
            except Exception:
                pass

    # 3) All 7-column prompt segments for this episode
    all_segs = discover_segments(project_dir)
    ep_segs = [s for s in all_segs if s["segment_id"].upper().startswith(f"{ep_code}-")]
    if not ep_segs and ep_code == "ALL":
        ep_segs = all_segs

    lines.extend([
        "---",
        f"## 三、七栏视频提示词正文（共 {len(ep_segs)} 段）",
        "",
    ])

    if not ep_segs:
        lines.append("（当前集数暂无已落盘的七栏提示词 TXT，请先在工作台生成分段提示词。）")
    else:
        for s in ep_segs:
            sid = s["segment_id"]
            score_tag = f"（A05 质检：{s['qa_score']} 分）" if s.get("qa_score") else ""
            txt_body = Path(s["path"]).read_text(encoding="utf-8").strip()
            lines.extend([
                f"### {sid}{score_tag}",
                "",
                txt_body,
                "",
            ])
            # Attach A05 review summary if exists
            rev_md = project_dir / "_workflow" / "reviews" / f"{sid}_A05独立审查.md"
            if rev_md.exists():
                lines.extend([
                    f"#### {sid} 独立导演质检摘要",
                    "",
                    rev_md.read_text(encoding="utf-8").strip(),
                    "",
                ])

    title = f"{proj_name}_{ep_code}_完整导演分析与七栏分镜"
    return title, "\n".join(lines).strip() + "\n"


def export_project_artifact(
    project_dir: Path,
    kind: str,
    segment_id: str = "",
    episode: str = "EP01",
    analysis_id: str = "",
) -> dict[str, Any]:
    """Produce downloadable bytes, filename, and MIME type for any studio artifact."""
    state = _load_or_init_state(project_dir)
    proj_slug = _safe_filename(state.get("name") or project_dir.name, "Project")

    if kind == "segment_txt":
        norm_id = segment_id.strip().upper()
        seg = next((s for s in discover_segments(project_dir) if s["segment_id"].upper() == norm_id), None)
        if not seg:
            raise FileNotFoundError(f"未找到集段 TXT: {norm_id}")
        raw = Path(seg["path"]).read_bytes()
        return {
            "filename": f"{proj_slug}_{norm_id}_七栏提示词.txt",
            "media_type": "text/plain; charset=utf-8",
            "bytes": raw,
        }

    if kind in ("segment_docx",):
        norm_id = segment_id.strip().upper()
        seg = next((s for s in discover_segments(project_dir) if s["segment_id"].upper() == norm_id), None)
        if not seg:
            raise FileNotFoundError(f"未找到集段 TXT: {norm_id}")
        txt = Path(seg["path"]).read_text(encoding="utf-8")
        docx_bytes = build_docx_bytes(
            title=f"《{state.get('name') or project_dir.name}》{norm_id} 七栏视频提示词",
            markdown_text=txt,
            subtitle=f"V4.6 标准七栏定稿 · 导出时间 {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        )
        return {
            "filename": f"{proj_slug}_{norm_id}_七栏提示词.docx",
            "media_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "bytes": docx_bytes,
        }

    if kind in ("episode_md", "episode_docx"):
        ep_code = (episode or "EP01").strip().upper()
        title, md_text = build_episode_markdown_bundle(project_dir, ep_code)
        if kind == "episode_md":
            return {
                "filename": f"{_safe_filename(title)}.md",
                "media_type": "text/markdown; charset=utf-8",
                "bytes": md_text.encode("utf-8"),
            }
        docx_bytes = build_docx_bytes(
            title=f"《{state.get('name') or project_dir.name}》{ep_code} 导演分析与七栏分镜",
            markdown_text=md_text,
        )
        return {
            "filename": f"{_safe_filename(title)}.docx",
            "media_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "bytes": docx_bytes,
        }

    if kind in ("analysis_md", "analysis_docx"):
        analyses = list_project_analyses(project_dir)
        chosen = None
        if analysis_id:
            chosen = next((a for a in analyses if a["id"] == analysis_id or a["filename"] == analysis_id), None)
        if not chosen and episode:
            chosen = next((a for a in analyses if a["scope"].upper() == episode.strip().upper()), None)
        if not chosen and analyses:
            chosen = analyses[0]
        if not chosen:
            raise FileNotFoundError("尚未生成导演分析文档，请先点击「生成全剧/单集导演分析」")
        md_text = Path(chosen["path"]).read_text(encoding="utf-8")
        stem = _safe_filename(Path(chosen["filename"]).stem, f"{proj_slug}_导演分析")
        if kind == "analysis_md":
            return {
                "filename": f"{stem}.md",
                "media_type": "text/markdown; charset=utf-8",
                "bytes": md_text.encode("utf-8"),
            }
        docx_bytes = build_docx_bytes(title=stem.replace("_", " "), markdown_text=md_text)
        return {
            "filename": f"{stem}.docx",
            "media_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "bytes": docx_bytes,
        }

    if kind in ("review_md", "review_docx"):
        norm_id = segment_id.strip().upper()
        rev_md = project_dir / "_workflow" / "reviews" / f"{norm_id}_A05独立审查.md"
        if not rev_md.exists():
            seg = next((s for s in discover_segments(project_dir) if s["segment_id"].upper() == norm_id), None)
            if seg and seg.get("qa_report") and Path(seg["qa_report"]).exists():
                rev_md = Path(seg["qa_report"])
            else:
                raise FileNotFoundError(f"未找到 {norm_id} 的 A05 审查报告")
        md_text = rev_md.read_text(encoding="utf-8")
        if kind == "review_md":
            return {
                "filename": f"{proj_slug}_{norm_id}_A05独立审查.md",
                "media_type": "text/markdown; charset=utf-8",
                "bytes": md_text.encode("utf-8"),
            }
        docx_bytes = build_docx_bytes(title=f"{proj_slug} {norm_id} A05 独立导演审查报告", markdown_text=md_text)
        return {
            "filename": f"{proj_slug}_{norm_id}_A05独立审查.docx",
            "media_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "bytes": docx_bytes,
        }

    if kind == "project_bundle_zip":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            # 1) Analyses
            for ana in list_project_analyses(project_dir):
                p = Path(ana["path"])
                if p.exists():
                    zf.writestr(f"01_导演分析/{p.name}", p.read_bytes())
            # 2) Segmentation JSON
            for seg_cand in (project_dir / "_workflow" / "segmentation.json", project_dir / "05_分段规划" / "segmentation.json"):
                if seg_cand.exists():
                    zf.writestr("02_分段规划/segmentation.json", seg_cand.read_bytes())
                    break
            # 3) All 7-column TXT files + combined Word Docx per episode
            segs = discover_segments(project_dir)
            ep_codes = sorted({s["segment_id"].split("-")[0].upper() for s in segs if "-" in s["segment_id"]})
            for s in segs:
                p = Path(s["path"])
                if p.exists():
                    zf.writestr(f"03_七栏提示词TXT/{s['segment_id']}.txt", p.read_bytes())
            for ep_c in ep_codes:
                title, md_t = build_episode_markdown_bundle(project_dir, ep_c)
                zf.writestr(f"04_分集汇总文档/{_safe_filename(title)}.md", md_t.encode("utf-8"))
                zf.writestr(
                    f"04_分集汇总文档/{_safe_filename(title)}.docx",
                    build_docx_bytes(title=title, markdown_text=md_t),
                )
            # 4) Reviews
            rev_dir = project_dir / "_workflow" / "reviews"
            if rev_dir.is_dir():
                for rf in sorted(rev_dir.glob("*")):
                    if rf.is_file():
                        zf.writestr(f"05_A05独立审查/{rf.name}", rf.read_bytes())
            # 5) Compiled Xiaoice JSONs
            comp_dir = project_dir / "_workflow" / "compiled"
            if comp_dir.is_dir():
                for cf in sorted(comp_dir.glob("*.json")):
                    zf.writestr(f"06_小冰编译JSON/{cf.name}", cf.read_bytes())
            # 6) Asset manifest
            assets = load_project_assets(project_dir)
            zf.writestr(
                "07_资产索引/assets_snapshot.json",
                json.dumps(
                    {
                        "scenes": assets.get("scenes"),
                        "cast": assets.get("cast"),
                        "props": assets.get("props"),
                        "manifest": assets.get("manifest"),
                    },
                    ensure_ascii=False,
                    indent=2,
                ).encode("utf-8"),
            )

        return {
            "filename": f"{proj_slug}_全套交付包_{datetime.now().strftime('%Y%m%d_%H%M')}.zip",
            "media_type": "application/zip",
            "bytes": buf.getvalue(),
        }

    raise ValueError(f"不支持的导出类型: {kind}")
