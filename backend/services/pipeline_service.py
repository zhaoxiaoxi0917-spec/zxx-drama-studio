"""Non-Blocking Concurrent Segment Pipeline Worker Pool (write -> validate -> deduplicated A05 review -> compile)."""
from __future__ import annotations

import asyncio
import inspect
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Coroutine

from backend.services.batch_compiler_service import compile_existing_dryrun_or_segment
from backend.services.llm_provider_service import generate_segment_prompt, review_segment_a05
from backend.services.settings_service import load_settings
from backend.services.workspace_scanner import _atomic_write_json, _load_or_init_state


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_seg_key(seg_id: str) -> tuple[int, int]:
    m = re.match(r"^EP(\d+)-S(\d+)$", seg_id.upper())
    if not m:
        return (0, 0)
    return (int(m.group(1)), int(m.group(2)))


class NonBlockingPipelineManager:
    """Segment-level async worker pool where blocked/slow segments NEVER stall ready segments."""

    def __init__(self) -> None:
        self._runs: dict[str, dict[str, Any]] = {}
        self._tasks: dict[str, list[asyncio.Task]] = {}

    def get_status(self, project_id: str, project_dir: Path | None = None) -> dict[str, Any]:
        run = self._runs.get(project_id)
        if run is not None:
            return self._snapshot(run)
        if project_dir is not None:
            saved = project_dir / "_workflow" / "pipeline_state.json"
            if saved.exists():
                try:
                    return json.loads(saved.read_text(encoding="utf-8"))
                except Exception:
                    pass
        return {
            "project_id": project_id,
            "running": False,
            "mode": "parallel_fast",
            "concurrency": 3,
            "started_at": None,
            "finished_at": None,
            "counts": {"total": 0, "completed": 0, "running": 0, "blocked": 0, "failed": 0, "queued": 0},
            "jobs": [],
            "logs": [],
        }

    def _snapshot(self, run: dict[str, Any]) -> dict[str, Any]:
        jobs = list(run["jobs"].values())
        counts = {
            "total": len(jobs),
            "completed": sum(1 for j in jobs if j["stage"] in ("completed", "draft_ready")),
            "running": sum(1 for j in jobs if j["stage"] in ("writing", "validating", "reviewing", "compiling")),
            "blocked": sum(1 for j in jobs if j["stage"] == "blocked_missing_asset"),
            "failed": sum(1 for j in jobs if j["stage"] in ("failed", "review_failed", "cancelled")),
            "queued": sum(1 for j in jobs if j["stage"] == "queued"),
        }
        return {
            "project_id": run["project_id"],
            "running": run["running"],
            "mode": run["mode"],
            "concurrency": run["concurrency"],
            "provider": run.get("provider"),
            "started_at": run["started_at"],
            "finished_at": run["finished_at"],
            "counts": counts,
            "jobs": jobs,
            "logs": run["logs"][-80:],
        }

    def _persist(self, project_dir: Path, snap: dict[str, Any]) -> None:
        try:
            wf = project_dir / "_workflow"
            wf.mkdir(parents=True, exist_ok=True)
            _atomic_write_json(wf / "pipeline_state.json", snap)
        except OSError:
            pass

    async def _emit(
        self,
        run: dict[str, Any],
        project_dir: Path,
        on_update: Callable[[dict[str, Any]], Coroutine[Any, Any, None]] | None,
        log_line: str = "",
    ) -> None:
        if log_line:
            run["logs"].append({"at": _now_iso(), "text": log_line})
            if len(run["logs"]) > 200:
                run["logs"] = run["logs"][-200:]
        snap = self._snapshot(run)
        self._persist(project_dir, snap)
        if on_update:
            try:
                await on_update({"type": "pipeline_update", "project_id": run["project_id"], "snapshot": snap})
            except Exception:
                pass

    async def start(
        self,
        project_id: str,
        project_dir: Path,
        segment_ids: list[str],
        *,
        mode: str = "parallel_fast",
        concurrency: int | None = None,
        auto_review: bool = True,
        auto_repair: bool = True,
        auto_compile: bool = True,
        skip_writing_if_exists: bool = False,
        blocked_segments: dict[str, str] | None = None,
        extra_instructions: str = "",
        provider_override: str | None = None,
        model_override: str | None = None,
        on_update: Callable[[dict[str, Any]], Coroutine[Any, Any, None]] | None = None,
    ) -> dict[str, Any]:
        """Launch non-blocking segment pipeline workers and return immediately with initial snapshot."""
        existing = self._runs.get(project_id)
        if existing and existing.get("running"):
            raise RuntimeError("当前剧目已有并发流水线在运行，请等待完成或先点击停止。")

        norm_ids = list(dict.fromkeys(s.strip().upper() for s in segment_ids if s.strip()))
        if not norm_ids:
            raise ValueError("请至少指定 1 个待执行集段（如 EP01-S01）")

        cfg = load_settings()
        llm_cfg = cfg.setdefault("llm", {})
        if provider_override and provider_override.strip():
            llm_cfg["provider"] = provider_override.strip()
        if model_override and model_override.strip():
            llm_cfg["director_model"] = model_override.strip()

        eff_conc = max(1, min(8, int(concurrency or llm_cfg.get("max_concurrency", 3) or 3)))
        eff_mode = mode if mode in ("parallel_fast", "rolling_chain") else "parallel_fast"
        blocked_map = {k.upper(): v for k, v in (blocked_segments or {}).items()}

        run: dict[str, Any] = {
            "project_id": project_id,
            "running": True,
            "mode": eff_mode,
            "concurrency": eff_conc,
            "provider": llm_cfg.get("provider"),
            "started_at": _now_iso(),
            "finished_at": None,
            "jobs": {},
            "logs": [],
        }
        for sid in norm_ids:
            is_blocked = sid in blocked_map
            run["jobs"][sid] = {
                "segment_id": sid,
                "stage": "blocked_missing_asset" if is_blocked else "queued",
                "message": blocked_map[sid] if is_blocked else "已入队，等待并发槽位",
                "score": None,
                "p0_count": None,
                "deduplicated": False,
                "compiled": False,
                "model": None,
                "auth_route": None,
                "elapsed_seconds": 0.0,
                "updated_at": _now_iso(),
            }

        self._runs[project_id] = run
        await self._emit(
            run,
            project_dir,
            on_update,
            f"启动非阻塞并发流水线（引擎={llm_cfg.get('provider')}，模式={eff_mode}，并发={eff_conc}，共 {len(norm_ids)} 段，隔离挂起 {len(blocked_map)} 段）",
        )

        write_done_events: dict[str, asyncio.Event] = {sid: asyncio.Event() for sid in norm_ids}
        for sid in blocked_map:
            if sid in write_done_events:
                write_done_events[sid].set()

        sem = asyncio.Semaphore(eff_conc)
        state = _load_or_init_state(project_dir)
        novel_id = state.get("novel_id", "")

        async def _run_one(sid: str) -> None:
            job = run["jobs"][sid]
            if sid in blocked_map:
                await self._emit(run, project_dir, on_update, f"⏸ {sid} 已隔离挂起（{blocked_map[sid]}），其余就绪段继续推进")
                return

            t0 = time.monotonic()
            ep_num, part_num = _parse_seg_key(sid)
            prev_sid = f"EP{ep_num:02d}-S{part_num - 1:02d}" if part_num > 1 else None

            try:
                if eff_mode == "rolling_chain" and prev_sid and prev_sid in write_done_events:
                    job["message"] = f"等待 {prev_sid} 写稿落盘以承接段末态（不等待其审查）..."
                    job["updated_at"] = _now_iso()
                    await self._emit(run, project_dir, on_update)
                    await write_done_events[prev_sid].wait()

                # Stage 1: Write prompt (+ 0-Token hard validation)
                async with sem:
                    from backend.services.llm_provider_service import _resolve_or_create_segment_path

                    existing_path, _ = _resolve_or_create_segment_path(project_dir, sid)
                    if skip_writing_if_exists and existing_path.exists():
                        job["stage"] = "validating"
                        job["message"] = "已有本地七栏 TXT，跳过重写，直接推进审查"
                        job["updated_at"] = _now_iso()
                        await self._emit(run, project_dir, on_update, f"⚡ {sid} 复用已有 TXT，直通审查")
                    else:
                        job["stage"] = "writing"
                        job["message"] = "正在流式编写 V4.6 七栏提示词..."
                        job["updated_at"] = _now_iso()
                        await self._emit(run, project_dir, on_update, f"{sid} 开始流式写稿")

                        last_emit_ts = [0.0]

                        async def _pipe_stream(ev: dict[str, Any]) -> None:
                            if ev.get("event") == "delta":
                                now_m = time.monotonic()
                                chars = ev.get("chars", 0)
                                if now_m - last_emit_ts[0] >= 1.0:
                                    last_emit_ts[0] = now_m
                                    job["message"] = f"实时写稿中（已输出 {chars} 字 · {ev.get('elapsed_seconds', 0)}s）..."
                                    job["elapsed_seconds"] = round(now_m - t0, 1)
                                    job["updated_at"] = _now_iso()
                                    await self._emit(run, project_dir, on_update)
                                if on_update:
                                    await on_update({"type": "llm_stream", "project_id": project_id, "segment_id": sid, **ev})

                        gen_kwargs: dict[str, Any] = {
                            "project_dir": project_dir,
                            "seg_id": sid,
                            "extra_instructions": extra_instructions,
                        }
                        sig_params = inspect.signature(generate_segment_prompt).parameters
                        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig_params.values())
                        if "settings" in sig_params or has_var_kw:
                            gen_kwargs["settings"] = cfg
                        if "on_event" in sig_params or has_var_kw:
                            gen_kwargs["on_event"] = _pipe_stream
                        if "protect_passing_gold" in sig_params or has_var_kw:
                            gen_kwargs["protect_passing_gold"] = True

                        gen_res = await generate_segment_prompt(**gen_kwargs)
                        job["model"] = gen_res.get("model")
                        job["auth_route"] = gen_res.get("auth_route")
                        val_ok = bool((gen_res.get("validation") or {}).get("passed"))
                        job["stage"] = "validating"
                        job["message"] = "写稿完成，0-Token 硬检通过" if val_ok else "写稿完成，硬检发现待修项，进入 A05 审查返修"
                        job["elapsed_seconds"] = round(time.monotonic() - t0, 1)
                        job["updated_at"] = _now_iso()
                        await self._emit(
                            run,
                            project_dir,
                            on_update,
                            f"{sid} 写稿落盘 ({gen_res.get('model')}, 硬检={'通过' if val_ok else '待修'})",
                        )
                write_done_events[sid].set()

                # Stage 2: Deduplicated Focused A05 Review (>=95, P0=0)
                review_passed = True
                if auto_review:
                    async with sem:
                        job["stage"] = "reviewing"
                        job["message"] = "正在执行去重 A05 审查（聚焦道具与站位，≥95分立即放行）..."
                        job["updated_at"] = _now_iso()
                        await self._emit(run, project_dir, on_update, f"🔍 {sid} 进入 A05 独立审查")
                        rev_kwargs: dict[str, Any] = {
                            "project_dir": project_dir,
                            "seg_id": sid,
                            "auto_repair": auto_repair,
                            "max_rounds": 2,
                        }
                        rev_sig = inspect.signature(review_segment_a05).parameters
                        if "settings" in rev_sig or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in rev_sig.values()):
                            rev_kwargs["settings"] = cfg
                        rev_res = await review_segment_a05(**rev_kwargs)
                        review_passed = bool(rev_res.get("passed"))
                        job["score"] = rev_res.get("total_score")
                        job["p0_count"] = rev_res.get("p0_count")
                        job["deduplicated"] = bool(rev_res.get("deduplicated"))
                        job["elapsed_seconds"] = round(time.monotonic() - t0, 1)
                        job["updated_at"] = _now_iso()
                        if not review_passed:
                            job["stage"] = "review_failed"
                            job["message"] = "；".join(rev_res.get("fail_reasons") or ["A05 审查未达 95 分"])
                            await self._emit(
                                run,
                                project_dir,
                                on_update,
                                f"⚠️ {sid} 审查未通过 ({job['score']}分, P0={job['p0_count']})，仅拦截本段，其余段不受影响",
                            )
                            return
                        dedup_tag = "（指纹命中·0 Token 跳过重复审查）" if job["deduplicated"] else ""
                        await self._emit(
                            run,
                            project_dir,
                            on_update,
                            f"🏆 {sid} A05 放行 ({job['score']}/100, P0=0){dedup_tag}",
                        )

                # Stage 3: 0-Token V4.6 Batch JSON Compile
                if auto_compile and review_passed:
                    job["stage"] = "compiling"
                    job["message"] = "正在 0-Token 编译 V4.6 小冰官方 JSON..."
                    job["updated_at"] = _now_iso()
                    await self._emit(run, project_dir, on_update)
                    from backend.services.llm_provider_service import _resolve_or_create_segment_path

                    prompt_path, _ = _resolve_or_create_segment_path(project_dir, sid)
                    compiled = await asyncio.to_thread(
                        compile_existing_dryrun_or_segment,
                        project_dir,
                        sid,
                        prompt_path,
                        novel_id,
                    )
                    issues = compiled.get("issues") or []
                    job["compiled"] = len(issues) == 0
                    job["stage"] = "draft_ready" if len(issues) == 0 else "completed"
                    job["message"] = (
                        "已通过 A05 ≥95 分并完成 V4.6 JSON 编译，就绪可填小冰草稿"
                        if len(issues) == 0
                        else f"已通过审查，编译检出 {len(issues)} 项槽位提示"
                    )
                else:
                    job["stage"] = "completed"
                    job["message"] = "本段流水线执行完成"

                job["elapsed_seconds"] = round(time.monotonic() - t0, 1)
                job["updated_at"] = _now_iso()
                await self._emit(run, project_dir, on_update, f"🚀 {sid} 就绪（耗时 {job['elapsed_seconds']}s）")
            except asyncio.CancelledError:
                write_done_events[sid].set()
                job["stage"] = "cancelled"
                job["message"] = "已手动停止"
                job["elapsed_seconds"] = round(time.monotonic() - t0, 1)
                job["updated_at"] = _now_iso()
                await self._emit(run, project_dir, on_update, f"🛑 {sid} 已取消")
                raise
            except Exception as exc:
                write_done_events[sid].set()
                job["stage"] = "failed"
                job["message"] = str(exc)
                job["elapsed_seconds"] = round(time.monotonic() - t0, 1)
                job["updated_at"] = _now_iso()
                await self._emit(run, project_dir, on_update, f"❌ {sid} 失败：{exc}")

        async def _coordinator() -> None:
            worker_tasks = [asyncio.create_task(_run_one(sid)) for sid in norm_ids]
            self._tasks[project_id] = [coord_task, *worker_tasks]
            try:
                await asyncio.gather(*worker_tasks, return_exceptions=True)
            except asyncio.CancelledError:
                for wt in worker_tasks:
                    if not wt.done():
                        wt.cancel()
                await asyncio.gather(*worker_tasks, return_exceptions=True)
                raise
            finally:
                was_running = run.get("running", False)
                run["running"] = False
                if not run.get("finished_at"):
                    run["finished_at"] = _now_iso()
                if was_running:
                    await self._emit(run, project_dir, on_update, "🏁 本批非阻塞流水线已全部结算")

        coord_task = asyncio.create_task(_coordinator())
        self._tasks[project_id] = [coord_task]
        return self._snapshot(run)

    async def cancel(self, project_id: str, project_dir: Path | None = None) -> dict[str, Any]:
        tasks = list(self._tasks.get(project_id) or [])
        run = self._runs.get(project_id)
        if run:
            run["running"] = False
            run["finished_at"] = _now_iso()
            for j in run["jobs"].values():
                if j["stage"] in ("queued", "writing", "validating", "reviewing", "compiling"):
                    j["stage"] = "cancelled"
                    j["message"] = "已手动停止"
        for t in tasks:
            if not t.done():
                t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if run:
            snap = self._snapshot(run)
            if project_dir:
                self._persist(project_dir, snap)
            return snap
        return self.get_status(project_id, project_dir)
