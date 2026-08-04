"""FastAPI 服务器：提供 Web 界面和 WebSocket 分析接口"""
import os
import json
import asyncio
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .scanner import scan_project, summarize_scan
from .analyzer import analyze_project, AnalysisProgress
from .llm_provider import create_provider

app = FastAPI(title="Arch Visualizer")

STATIC_DIR = Path(__file__).parent / "static"


@app.get("/")
async def index():
    """提供前端 HTML 页面"""
    html_path = STATIC_DIR / "index.html"
    if html_path.exists():
        return HTMLResponse(html_path.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>前端文件缺失</h1>", status_code=500)


@app.get("/api/status")
async def status():
    """健康检查和当前配置"""
    project_path = os.environ.get("ARCHVIZ_PROJECT_PATH", "")
    provider_name = os.environ.get("ARCHVIZ_PROVIDER", "auto")
    return JSONResponse({
        "status": "ready",
        "project_path": project_path,
        "provider": provider_name,
        "has_openai_key": bool(os.environ.get("OPENAI_API_KEY")),
        "has_anthropic_key": bool(os.environ.get("ANTHROPIC_API_KEY")),
    })


@app.websocket("/ws/analyze")
async def websocket_analyze(ws: WebSocket):
    """WebSocket 端点：接收项目路径，实时推送分析进度"""
    await ws.accept()

    try:
        # 接收分析请求
        data = await ws.receive_json()
        project_path = data.get("project_path", os.environ.get("ARCHVIZ_PROJECT_PATH", ""))
        provider_name = data.get("provider")
        model = data.get("model")
        base_url = data.get("base_url")
        api_key = data.get("api_key")

        if not project_path:
            await ws.send_json({"type": "error", "message": "请提供项目路径"})
            return

        project_path = os.path.expanduser(project_path)
        if not os.path.isdir(project_path):
            await ws.send_json({"type": "error", "message": f"路径不存在: {project_path}"})
            return

        # 进度回调
        async def on_progress(progress: AnalysisProgress):
            await ws.send_json({
                "type": "progress",
                "stage": progress.stage,
                "message": progress.message,
                "percent": progress.percent,
            })

        # Step 1: 扫描项目
        await ws.send_json({"type": "progress", "stage": "scan", "message": "正在扫描项目结构...", "percent": 5})
        scan = await asyncio.to_thread(scan_project, project_path)
        await ws.send_json({
            "type": "progress",
            "stage": "scan",
            "message": f"扫描完成: {scan.total_files} 个文件, 语言: {', '.join(scan.language_stats.keys())}",
            "percent": 10,
        })

        # Step 2: 创建 LLM provider
        try:
            provider = create_provider(provider_name=provider_name, model=model, base_url=base_url, api_key=api_key)
        except ValueError as e:
            await ws.send_json({"type": "error", "message": str(e)})
            return

        await ws.send_json({
            "type": "progress",
            "stage": "llm",
            "message": f"使用 {provider.name()} 进行分析...",
            "percent": 12,
        })

        # Step 3: LLM 分析
        result = await analyze_project(scan, provider, on_progress=on_progress)

        # Step 4: 发送最终结果
        await ws.send_json({
            "type": "result",
            "data": result.to_dict(),
        })

    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await ws.send_json({"type": "error", "message": f"分析失败: {str(e)}"})
        except Exception:
            pass
