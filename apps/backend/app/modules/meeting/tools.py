from __future__ import annotations

from app.core.actor import Actor
from app.core.db import session_scope
from app.core.tools import ToolSpec
from app.modules.meeting import service
from app.modules.meeting.schemas import MeetingCreate


async def _list(actor: Actor, _args: dict) -> dict:
    async with session_scope() as db:
        return await service.list_meetings(db, actor)


async def _create(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.create_meeting(
            db,
            actor,
            MeetingCreate(
                title=str(args.get("title") or ""),
                description=str(args.get("description") or ""),
                scheduled_at=str(args.get("scheduled_at") or ""),
                duration_minutes=int(args.get("duration_minutes") or 60),
            ),
        )


async def _get_recording(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.get_recording(db, actor, str(args.get("recording_id") or ""))


async def _save_minutes(actor: Actor, args: dict) -> dict:
    async with session_scope() as db:
        return await service.save_minutes(
            db, actor, str(args.get("recording_id") or ""), str(args.get("summary") or "")
        )


TOOLS = (
    ToolSpec(
        name="meeting_list",
        title="列出会议",
        description="列出当前用户可见的会议（含状态、会议号、时间）。",
        permission="meeting.join",
        approval="auto",
        risk="low",
        handler=_list,
    ),
    ToolSpec(
        name="meeting_create",
        title="创建会议",
        description="创建一个视频会议并返回会议号（需 meet.manage 编辑权限）。",
        permission="meeting.join",
        approval="approve",
        risk="low",
        parameters={
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "description": {"type": "string"},
                "scheduled_at": {"type": "string"},
                "duration_minutes": {"type": "integer", "default": 60},
            },
            "required": ["title"],
        },
        handler=_create,
    ),
    ToolSpec(
        name="meeting_get_recording_context",
        title="读取会议录制内容",
        description="读取一条会议录制的转写文本与已有纪要，用于生成 AI 纪要。",
        permission="meeting.join",
        approval="auto",
        risk="low",
        parameters={
            "type": "object",
            "properties": {"recording_id": {"type": "string"}},
            "required": ["recording_id"],
        },
        handler=_get_recording,
    ),
    ToolSpec(
        name="meeting_save_minutes",
        title="保存会议纪要",
        description="将 AI 生成的会议纪要写回录制记录。",
        permission="meeting.manage",
        approval="auto",
        risk="low",
        parameters={
            "type": "object",
            "properties": {
                "recording_id": {"type": "string"},
                "summary": {"type": "string"},
            },
            "required": ["recording_id", "summary"],
        },
        handler=_save_minutes,
    ),
)
