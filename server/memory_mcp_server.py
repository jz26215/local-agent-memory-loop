"""
Local Memory MCP Server (Zero-Vector-DB Markdown + Local Ollama Retrieval & Auto Dream).

Architecture:
- 4-category Markdown hierarchy under MEMORY_DIR/memories/:
    - user/      : User profile, background, preferences, communication style
    - feedback/  : Collaboration corrections & approved habits (key to growing rapport)
    - project/   : Ongoing goals, project context, decisions not derivable from code
    - reference/ : External pointers, local paths, docs, resources
- Compact MEMORY.md (capped at 150 lines) implementing progressive disclosure:
    - Top section: Pinned core collaboration rules (high-signal habits & preferences)
    - Bottom section: Categorized one-line index entries with [[wiki]] links
- Local Ollama small model (default: qwen3.5:4b) powers:
    - locate_memory    : Zero-API-cost file retrieval over the catalog
    - dream_consolidate: Offline "Auto Dream" audit to spot duplicates, conflicts, and
                         merge/prune/pin opportunities
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

MEMORY_DIR = Path(
    os.environ.get("MEMORY_DIR", str(Path.home() / "AgentMemory"))
).resolve()
MEMORIES_SUBDIR = MEMORY_DIR / "memories"
DREAM_LOGS_DIR = MEMORY_DIR / "dream_logs"
MEMORY_INDEX_FILE = MEMORY_DIR / "MEMORY.md"
LEGACY_INDEX_FILE = MEMORY_DIR / "INDEX.md"

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3.5:4b")
OLLAMA_TIMEOUT = int(os.environ.get("OLLAMA_TIMEOUT", "120"))
OLLAMA_KEEP_ALIVE = os.environ.get("OLLAMA_KEEP_ALIVE", "5m")

VALID_CATEGORIES = ("user", "feedback", "project", "reference")
CATEGORY_LABELS = {
    "user": "User 画像与偏好",
    "feedback": "Feedback 协作默契与纠偏",
    "project": "Project 进行中目标与决策",
    "reference": "Reference 资料与外部指针",
}
MAX_INDEX_LINES = 150

mcp = FastMCP("local-memory")


def _ensure_dirs() -> None:
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    MEMORIES_SUBDIR.mkdir(parents=True, exist_ok=True)
    DREAM_LOGS_DIR.mkdir(parents=True, exist_ok=True)
    for cat in VALID_CATEGORIES:
        (MEMORIES_SUBDIR / cat).mkdir(parents=True, exist_ok=True)


def _normalize_category(category: str | None) -> str:
    if not category:
        return "project"
    cat = category.strip().lower()
    return cat if cat in VALID_CATEGORIES else "project"


def _sanitize_filename(filename: str) -> str:
    """Normalize filename to a safe single-segment .md filename."""
    name = Path(filename.strip()).name
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    name = re.sub(r"\s+", "_", name).strip("._")
    if not name:
        name = f"memory_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    if not name.lower().endswith(".md"):
        name += ".md"
    return name


def _git_commit(message: str) -> str | None:
    """Silently commit changes in MEMORY_DIR if it is a git repository (stdio-safe on Windows)."""
    if not (MEMORY_DIR / ".git").exists():
        return None
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    run_kw: dict[str, Any] = {
        "cwd": str(MEMORY_DIR),
        "stdin": subprocess.DEVNULL,
        "capture_output": True,
        "text": True,
        "timeout": 5,
        "check": False,
        "creationflags": flags,
    }
    try:
        subprocess.run(["git", "add", "-A"], **run_kw)
        status = subprocess.run(["git", "status", "--porcelain"], **run_kw)
        if not status.stdout.strip():
            return "no_changes"
        commit = subprocess.run(["git", "commit", "-m", message], **run_kw)
        return "committed" if commit.returncode == 0 else f"git_error: {commit.stderr.strip()[:120]}"
    except Exception as exc:
        return f"git_exception: {exc}"


def _extract_wiki_links(text: str) -> list[str]:
    """Extract unique [[target]] wiki-style links from markdown content."""
    found = re.findall(r"\[\[([^\[\]\n]+?)\]\]", text)
    seen: set[str] = set()
    result: list[str] = []
    for item in found:
        cleaned = item.split("|", 1)[0].strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Parse simple YAML-like frontmatter from a markdown file."""
    meta: dict[str, Any] = {}
    if not text.startswith("---\n") and not text.startswith("---\r\n"):
        return meta, text

    parts = re.split(r"\r?\n---\r?\n", text[4:], maxsplit=1)
    if len(parts) != 2:
        return meta, text

    header, body = parts
    for line in header.splitlines():
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip()
        if key in ("tags", "related"):
            if val.startswith("[") and val.endswith("]"):
                inner = val[1:-1].strip()
                meta[key] = [
                    t.strip().strip('"').strip("'")
                    for t in inner.split(",")
                    if t.strip()
                ]
            else:
                meta[key] = [t.strip() for t in val.split(",") if t.strip()]
        elif key == "pinned":
            meta[key] = val.lower() in ("true", "yes", "1")
        else:
            meta[key] = val.strip('"').strip("'")
    return meta, body


def _format_frontmatter(
    title: str,
    category: str,
    summary: str,
    tags: list[str],
    related: list[str],
    pinned: bool,
    updated_at: str,
) -> str:
    clean_title = title.replace("\n", " ").replace('"', "'").strip()
    clean_summary = summary.replace("\n", " ").replace('"', "'").strip()
    clean_tags = [
        t.replace("\n", " ").replace(",", " ").replace('"', "'").strip()
        for t in tags
        if t.strip()
    ]
    clean_related = [
        r.replace("\n", " ").replace(",", " ").replace('"', "'").strip()
        for r in related
        if r.strip()
    ]
    tags_str = ", ".join(f'"{t}"' for t in clean_tags)
    related_str = ", ".join(f'"{r}"' for r in clean_related)
    pinned_str = "true" if pinned else "false"
    return (
        "---\n"
        f'title: "{clean_title}"\n'
        f'category: "{category}"\n'
        f"pinned: {pinned_str}\n"
        f"tags: [{tags_str}]\n"
        f"related: [{related_str}]\n"
        f'summary: "{clean_summary}"\n'
        f'updated_at: "{updated_at}"\n'
        "---\n\n"
    )


def _scan_memories(category_filter: str | None = None) -> list[dict[str, Any]]:
    """Scan all markdown files across category folders (and legacy root memories/)."""
    _ensure_dirs()
    entries: list[dict[str, Any]] = []

    search_roots: list[tuple[str, Path]] = []
    if category_filter and category_filter.strip().lower() in VALID_CATEGORIES:
        c = category_filter.strip().lower()
        search_roots.append((c, MEMORIES_SUBDIR / c))
    else:
        for c in VALID_CATEGORIES:
            search_roots.append((c, MEMORIES_SUBDIR / c))
        # Backward compatibility for any legacy flat files directly in memories/
        search_roots.append(("project", MEMORIES_SUBDIR))

    seen_paths: set[Path] = set()
    for default_cat, folder in search_roots:
        if not folder.exists():
            continue
        for path in sorted(folder.glob("*.md")):
            resolved = path.resolve()
            if resolved in seen_paths:
                continue
            seen_paths.add(resolved)
            try:
                text = path.read_text(encoding="utf-8")
            except Exception:
                continue

            meta, body = _parse_frontmatter(text)
            cat = _normalize_category(str(meta.get("category") or default_cat))
            rel_id = (
                f"{path.parent.name}/{path.name}"
                if path.parent != MEMORIES_SUBDIR
                else path.name
            )
            title = str(meta.get("title") or path.stem)
            tags = meta.get("tags") if isinstance(meta.get("tags"), list) else []
            meta_related = meta.get("related") if isinstance(meta.get("related"), list) else []
            body_links = _extract_wiki_links(body)
            related: list[str] = []
            for link in [*meta_related, *body_links]:
                if link not in related:
                    related.append(link)
            pinned = bool(meta.get("pinned", False))
            summary = str(meta.get("summary") or "").strip()
            if not summary:
                first_line = next((ln.strip() for ln in body.splitlines() if ln.strip()), "")
                summary = first_line[:120]
            updated_at = str(
                meta.get("updated_at")
                or datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            )
            entries.append(
                {
                    "id": rel_id,
                    "filename": path.name,
                    "category": cat,
                    "pinned": pinned,
                    "path": str(path),
                    "title": title,
                    "tags": tags,
                    "related": related,
                    "summary": summary,
                    "updated_at": updated_at,
                    "char_count": len(body.strip()),
                }
            )

    entries.sort(key=lambda e: (e["pinned"], e["updated_at"]), reverse=True)
    return entries


def _resolve_memory_path(filename: str, category: str | None = None) -> Path | None:
    """Find an existing memory file by 'category/name.md' or bare 'name.md'."""
    _ensure_dirs()
    raw = filename.strip().replace("\\", "/")

    # Support explicit "category/name.md"
    if "/" in raw:
        parts = [p for p in raw.split("/") if p]
        if len(parts) >= 2 and parts[0].lower() in VALID_CATEGORIES:
            candidate = MEMORIES_SUBDIR / parts[0].lower() / _sanitize_filename(parts[-1])
            if candidate.exists():
                return candidate

    safe_name = _sanitize_filename(raw)
    if category and category.strip().lower() in VALID_CATEGORIES:
        candidate = MEMORIES_SUBDIR / category.strip().lower() / safe_name
        if candidate.exists():
            return candidate

    # Search across all category subdirectories, then legacy root
    for cat in VALID_CATEGORIES:
        candidate = MEMORIES_SUBDIR / cat / safe_name
        if candidate.exists():
            return candidate

    legacy = MEMORIES_SUBDIR / safe_name
    if legacy.exists():
        return legacy

    return None


def _rebuild_index() -> list[dict[str, Any]]:
    """Rebuild compact MEMORY.md (capped at MAX_INDEX_LINES) and sync legacy INDEX.md."""
    entries = _scan_memories()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    lines = [
        "# Agent Memory Index (`MEMORY.md`)",
        "",
        f"> 自动维护 · 共 {len(entries)} 条记忆 · 更新于 {now_str} · 严格精简在 {MAX_INDEX_LINES} 行以内",
        "> 原则：先看核心默契与索引，需要细节再按需 `read_memory` 或用 `locate_memory` 让本地小模型定位。",
        "",
    ]

    pinned_entries = [e for e in entries if e["pinned"]]
    lines.append("## 核心协作默契（Pinned）")
    if pinned_entries:
        for e in pinned_entries[:20]:
            safe_summary = e["summary"].replace("|", "/")
            lines.append(f"- **[{e['category']}]** `{e['id']}` — {safe_summary}")
    else:
        lines.append("- （暂无置顶条目）")
    lines.append("")

    for cat in VALID_CATEGORIES:
        cat_entries = [e for e in entries if e["category"] == cat]
        lines.append(f"## {CATEGORY_LABELS[cat]} ({len(cat_entries)})")
        if not cat_entries:
            lines.append("- （空）")
        else:
            for e in cat_entries:
                tags_str = ", ".join(e["tags"])
                safe_title = e["title"].replace("|", "/")
                safe_summary = e["summary"].replace("|", "/")
                pin_mark = "★ " if e["pinned"] else ""
                rel_part = f" | links:[{', '.join(e['related'][:4])}]" if e.get("related") else ""
                lines.append(
                    f"- {pin_mark}`{e['id']}` | {safe_title} | [{tags_str}] | {safe_summary}{rel_part} | {e['updated_at']}"
                )
        lines.append("")

    if len(lines) > MAX_INDEX_LINES:
        overflow = len(lines) - (MAX_INDEX_LINES - 2)
        lines = lines[: MAX_INDEX_LINES - 2] + [
            "",
            f"> ...（另有 {overflow} 行已折叠，请使用 `locate_memory` 让本地小模型检索完整记忆库）",
        ]

    content = "\n".join(lines).rstrip() + "\n"
    MEMORY_INDEX_FILE.write_text(content, encoding="utf-8")
    LEGACY_INDEX_FILE.write_text(content, encoding="utf-8")
    return entries


def _tokenize(text: str) -> set[str]:
    """Simple tokenizer supporting both English words and CJK characters/bigrams."""
    text_lower = text.lower()
    words = set(re.findall(r"[a-z0-9_]+", text_lower))
    cjk_chars = re.findall(r"[\u4e00-\u9fff]", text_lower)
    words.update(cjk_chars)
    for i in range(len(cjk_chars) - 1):
        words.add(cjk_chars[i] + cjk_chars[i + 1])
    return words


def _keyword_rank(query: str, entries: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Fast lexical overlap pre-filter / fallback."""
    q_tokens = _tokenize(query)
    if not q_tokens:
        return entries[:limit]

    scored: list[tuple[int, dict[str, Any]]] = []
    for e in entries:
        haystack = f"{e['id']} {e['category']} {e['title']} {' '.join(e['tags'])} {e['summary']}"
        e_tokens = _tokenize(haystack)
        score = len(q_tokens & e_tokens)
        scored.append((score, e))

    scored.sort(key=lambda item: (item[0], item[1]["pinned"], item[1]["updated_at"]), reverse=True)
    return [item[1] for item in scored[:limit]]


def _call_ollama_json(
    system_prompt: str,
    user_prompt: str,
    num_predict: int = 768,
) -> tuple[dict[str, Any] | None, str | None]:
    """Call local Ollama chat API and parse strict JSON output."""
    payload = {
        "model": OLLAMA_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
        "think": False,
        "format": "json",
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {
            "temperature": 0.1,
            "num_predict": num_predict,
        },
    }

    req = urllib.request.Request(
        f"{OLLAMA_URL}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=OLLAMA_TIMEOUT) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        return None, f"无法连接本地 Ollama ({OLLAMA_URL}): {exc}"
    except Exception as exc:
        return None, f"调用本地 Ollama 失败: {exc}"

    content = raw.get("message", {}).get("content", "").strip()
    content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.DOTALL).strip()

    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        match_obj = re.search(r"\{.*\}", content, flags=re.DOTALL)
        if not match_obj:
            return None, f"Ollama 返回非 JSON 内容: {content[:200]}"
        try:
            parsed = json.loads(match_obj.group(0))
        except json.JSONDecodeError as exc:
            return None, f"解析 Ollama JSON 失败: {exc}"

    if not isinstance(parsed, dict):
        return None, "Ollama 返回的 JSON 根节点不是对象"
    return parsed, None


@mcp.tool()
def save_memory(
    filename: str,
    title: str,
    content: str,
    summary: str,
    category: str = "project",
    tags: list[str] | None = None,
    related: list[str] | None = None,
    pinned: bool = False,
    append: bool = False,
) -> str:
    """
    将需要长期保留的记忆按四分类存入本地记忆库，自动维护精简版 MEMORY.md 并提交本地 Git 快照。

    Args:
        filename: 文件名（如 "api_migration_plan.md"，自动规范化并补全 .md 后缀）。
        title: 记忆标题，简明扼要。
        content: 详细正文内容（Markdown 格式，支持使用 [[其他记忆ID]] 建立 Wiki 关联链接）。
        summary: 一句话高密度摘要（供 MEMORY.md 和本地小模型快速判断相关性）。
        category: 分类，必须是 "user" | "feedback" | "project" | "reference" 之一：
            - user: 用户画像、个人偏好、沟通风格
            - feedback: 用户纠正过的习惯、明确认可的协作风格（越用越默契的核心）
            - project: 进行中的项目目标、阶段决策（代码里看不出来的上下文）
            - reference: 外部资料、常用路径、参考指针
        tags: 可选标签列表，如 ["collaboration", "backend"]。
        related: 可选关联记忆列表（如 ["project/api_migration_plan.md"]），也会自动合并正文中的 [[...]] 链接。
        pinned: 是否置顶到 MEMORY.md 顶部的“核心协作默契”区（长期生效的重要纠偏/偏好建议设为 True）。
        append: 为 True 时在已有文件末尾追加内容并更新元数据；默认 False 覆盖写入。
    """
    _ensure_dirs()
    cat = _normalize_category(category)
    safe_name = _sanitize_filename(filename)
    target = MEMORIES_SUBDIR / cat / safe_name
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    tag_list = tags or []
    related_list: list[str] = []
    for r in (related or []):
        if r.strip() and r.strip() not in related_list:
            related_list.append(r.strip())

    final_body = content.strip()
    if append and target.exists():
        old_text = target.read_text(encoding="utf-8")
        old_meta, old_body = _parse_frontmatter(old_text)
        if not tag_list and isinstance(old_meta.get("tags"), list):
            tag_list = old_meta["tags"]
        if isinstance(old_meta.get("related"), list):
            for r in old_meta["related"]:
                if r not in related_list:
                    related_list.append(r)
        if not pinned and bool(old_meta.get("pinned", False)):
            pinned = True
        final_body = f"{old_body.strip()}\n\n---\n\n### 追加记录 ({now_str})\n\n{final_body}"

    for link in _extract_wiki_links(final_body):
        if link not in related_list:
            related_list.append(link)

    header = _format_frontmatter(
        title=title,
        category=cat,
        summary=summary,
        tags=tag_list,
        related=related_list,
        pinned=pinned,
        updated_at=now_str,
    )
    target.write_text(header + final_body + "\n", encoding="utf-8")
    _rebuild_index()
    git_status = _git_commit(f"memory(save): {cat}/{safe_name}")
    return json.dumps(
        {
            "status": "saved",
            "id": f"{cat}/{safe_name}",
            "category": cat,
            "pinned": pinned,
            "related": related_list,
            "git": git_status,
            "path": str(target),
            "index_path": str(MEMORY_INDEX_FILE),
            "updated_at": now_str,
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
def locate_memory(query: str, category: str | None = None, top_k: int = 3) -> str:
    """
    使用本地 Ollama 小模型 (默认 qwen3.5:4b) 检索记忆目录，找出最相关的记忆文件路径。
    主模型拿到路径后，再用 read_memory 精准读取细节，节省上下文和额度。

    Args:
        query: 要查找的记忆主题、问题或关键词描述。
        category: 可选，限定在 "user" | "feedback" | "project" | "reference" 某一类里检索。
        top_k: 最多返回的相关文件数量（默认 3，上限 10）。
    """
    top_k = max(1, min(top_k, 10))
    entries = _scan_memories(category_filter=category)
    if not entries:
        return json.dumps(
            {
                "engine": f"ollama:{OLLAMA_MODEL}",
                "matches": [],
                "note": "记忆库（或指定分类）目前为空。",
            },
            ensure_ascii=False,
            indent=2,
        )

    candidates = entries if len(entries) <= 50 else _keyword_rank(query, entries, limit=40)
    by_id = {e["id"]: e for e in candidates}
    by_name = {e["filename"]: e for e in candidates}

    catalog_lines = []
    for idx, e in enumerate(candidates, 1):
        tags_str = ", ".join(e["tags"])
        pin_flag = " [PINNED]" if e["pinned"] else ""
        catalog_lines.append(
            f"{idx}. id={e['id']}{pin_flag} | title={e['title']} | tags=[{tags_str}] | summary={e['summary']} | updated={e['updated_at']}"
        )

    system_prompt = (
        "你是一个精准的本地记忆文件检索助手。"
        "给定用户的查询和记忆文件目录，请从中选出最相关的文件（最多返回指定数量）。"
        "如果目录中没有相关文件，返回空列表。"
        "必须严格输出合法 JSON，格式为："
        '{"matches": [{"id": "分类/文件名.md", "reason": "不超过25字的简短理由"}]}'
        "。不要编造目录中不存在的 id。"
    )
    user_prompt = (
        f"查询需求：{query}\n"
        f"最多返回文件数：{top_k}\n\n"
        f"记忆文件目录：\n" + "\n".join(catalog_lines) + "\n\n请只输出 JSON："
    )

    parsed, err = _call_ollama_json(system_prompt, user_prompt, num_predict=512)
    used_fallback = False
    selected: list[dict[str, str]] = []

    if err is None and parsed is not None:
        raw_matches = parsed.get("matches", [])
        if isinstance(raw_matches, list):
            seen: set[str] = set()
            for item in raw_matches:
                if not isinstance(item, dict):
                    continue
                raw_id = str(item.get("id") or item.get("filename") or "").strip().strip("`")
                reason = str(item.get("reason", "")).strip()
                info = by_id.get(raw_id) or by_name.get(Path(raw_id).name)
                if info and info["id"] not in seen:
                    seen.add(info["id"])
                    selected.append({"id": info["id"], "reason": reason})
                if len(selected) >= top_k:
                    break
        else:
            err = "Ollama 返回的 matches 字段格式不正确"

    if err is not None:
        used_fallback = True
        fallback_entries = _keyword_rank(query, candidates, limit=top_k)
        selected = [
            {"id": e["id"], "reason": "Ollama 不可用，已降级为本地关键词匹配"}
            for e in fallback_entries
        ]

    detailed_matches = []
    for item in selected:
        info = by_id.get(item["id"])
        if not info:
            continue
        detailed_matches.append(
            {
                "id": info["id"],
                "filename": info["filename"],
                "category": info["category"],
                "pinned": info["pinned"],
                "path": info["path"],
                "title": info["title"],
                "tags": info["tags"],
                "summary": info["summary"],
                "updated_at": info["updated_at"],
                "reason": item["reason"],
            }
        )

    result: dict[str, Any] = {
        "engine": "keyword-fallback" if used_fallback else f"ollama:{OLLAMA_MODEL}",
        "total_memories": len(entries),
        "matches": detailed_matches,
    }
    if err:
        result["warning"] = err
    return json.dumps(result, ensure_ascii=False, indent=2)


@mcp.tool()
def read_memory(filename: str, category: str | None = None) -> str:
    """
    精准读取本地记忆库中指定单个文件的完整内容。
    支持传入带分类的 id（如 "user/communication_preferences.md"）或纯文件名。

    Args:
        filename: 记忆 id 或文件名。
        category: 可选分类提示（当不同分类下有同名文件时使用）。
    """
    target = _resolve_memory_path(filename, category=category)
    if target is None or not target.exists():
        return json.dumps(
            {"status": "not_found", "filename": filename, "category": category},
            ensure_ascii=False,
        )
    return target.read_text(encoding="utf-8")


@mcp.tool()
def list_memory_index(max_lines: int = MAX_INDEX_LINES) -> str:
    """
    查看精简版总目录索引 MEMORY.md（含顶部置顶的“核心协作默契”与四分类目录）。
    采用渐进式披露机制，默认严格控制在 150 行以内以节省上下文。

    Args:
        max_lines: 返回的最大行数（默认 150）。
    """
    _rebuild_index()
    lines = MEMORY_INDEX_FILE.read_text(encoding="utf-8").splitlines()
    cap = max(20, min(max_lines, 300))
    return "\n".join(lines[:cap])


@mcp.tool()
def delete_memory(filename: str, category: str | None = None) -> str:
    """
    删除本地记忆库中指定的记忆文件，并同步更新 MEMORY.md。

    Args:
        filename: 要删除的记忆 id（如 "project/old_note.md"）或纯文件名。
        category: 可选分类提示。
    """
    target = _resolve_memory_path(filename, category=category)
    if target is None or not target.exists():
        return json.dumps(
            {"status": "not_found", "filename": filename},
            ensure_ascii=False,
        )
    rel_id = (
        f"{target.parent.name}/{target.name}"
        if target.parent != MEMORIES_SUBDIR
        else target.name
    )
    target.unlink()
    _rebuild_index()
    git_status = _git_commit(f"memory(delete): {rel_id}")
    return json.dumps(
        {"status": "deleted", "id": rel_id, "git": git_status, "path": str(target)},
        ensure_ascii=False,
    )


@mcp.tool()
def dream_consolidate(stale_days: int = 30) -> str:
    """
    离线“做梦巩固（Auto Dream）”机制：
    使用本地 Ollama 小模型 (默认 qwen3.5:4b) 离线审计整个记忆库，自动识别：
    1. 可合并的重复/碎片记忆 (merge_suggestions)
    2. 过时或冗余可清理的记忆 (prune_suggestions)
    3. 存在矛盾或冲突的偏好/规则 (contradictions)
    4. 值得置顶到 MEMORY.md 的高频协作默契 (pin_suggestions)

    本工具只生成结构化审计报告并留档到 dream_logs/，不会擅自破坏原始记忆；
    主模型或用户审阅后再决定执行合并或删除。

    Args:
        stale_days: 判定“久未更新”的天数阈值，默认 30 天。
    """
    entries = _rebuild_index()
    now = datetime.now()
    if not entries:
        return json.dumps(
            {"status": "empty", "note": "记忆库为空，无需整理。"},
            ensure_ascii=False,
            indent=2,
        )

    stale_ids: list[str] = []
    digest_lines: list[str] = []
    for idx, e in enumerate(entries, 1):
        try:
            dt = datetime.strptime(e["updated_at"][:16], "%Y-%m-%d %H:%M")
            if (now - dt).days >= stale_days:
                stale_ids.append(e["id"])
        except Exception:
            pass
        tags_str = ", ".join(e["tags"])
        pin_str = "PINNED" if e["pinned"] else "normal"
        digest_lines.append(
            f"{idx}. id={e['id']} | cat={e['category']} | {pin_str} | len={e['char_count']}字 | "
            f"title={e['title']} | tags=[{tags_str}] | summary={e['summary']} | updated={e['updated_at']}"
        )

    system_prompt = (
        "你是本地记忆库的“做梦巩固（Auto Dream）”审计助手。"
        "请通读所有记忆条目目录，帮助保持记忆库精炼、无重复、无矛盾。"
        "必须严格输出合法 JSON，包含以下 5 个字段："
        '{"overall_health": "一句话评价当前记忆库健康度", '
        '"merge_suggestions": [{"ids": ["a.md", "b.md"], "reason": "合并理由"}], '
        '"prune_suggestions": [{"id": "x.md", "reason": "建议清理或归档的理由"}], '
        '"contradictions": [{"ids": ["a.md", "b.md"], "detail": "冲突点"}], '
        '"pin_suggestions": [{"id": "x.md", "reason": "建议置顶为长期核心默契的理由"}]}'
        "。如果某项没有需要处理的内容，请返回空数组 []，不要硬凑。"
    )
    user_prompt = (
        f"当前时间：{now.strftime('%Y-%m-%d %H:%M')}\n"
        f"记忆总数：{len(entries)}\n"
        f"超过 {stale_days} 天未更新的条目：{stale_ids}\n\n"
        "记忆清单：\n" + "\n".join(digest_lines) + "\n\n请只输出 JSON 审计报告："
    )

    parsed, err = _call_ollama_json(system_prompt, user_prompt, num_predict=1024)
    report: dict[str, Any] = {
        "timestamp": now.strftime("%Y-%m-%d %H:%M"),
        "engine": f"ollama:{OLLAMA_MODEL}" if err is None else "rule-fallback",
        "total_memories": len(entries),
        "stale_ids": stale_ids,
    }

    if err is None and parsed is not None:
        report["dream_audit"] = {
            "overall_health": parsed.get("overall_health", ""),
            "merge_suggestions": parsed.get("merge_suggestions", []),
            "prune_suggestions": parsed.get("prune_suggestions", []),
            "contradictions": parsed.get("contradictions", []),
            "pin_suggestions": parsed.get("pin_suggestions", []),
        }
    else:
        report["warning"] = err
        report["dream_audit"] = {
            "overall_health": "Ollama 不可用，仅完成基础陈旧度检查。",
            "merge_suggestions": [],
            "prune_suggestions": [],
            "contradictions": [],
            "pin_suggestions": [],
        }

    log_file = DREAM_LOGS_DIR / f"dream_{now.strftime('%Y%m%d_%H%M%S')}.json"
    log_file.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    report["log_path"] = str(log_file)
    return json.dumps(report, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    _ensure_dirs()
    _rebuild_index()
    mcp.run(transport="stdio")
