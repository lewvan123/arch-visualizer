"""CLI 入口：python -m arch_visualizer /path/to/project"""
import argparse
import os
import sys
import webbrowser
import uvicorn


def main():
    parser = argparse.ArgumentParser(
        prog="arch-visualizer",
        description="通用项目架构可视化生成器 - 输入项目路径，自动生成交互式架构动画",
    )
    parser.add_argument("project_path", nargs="?", help="项目路径（本地目录）")
    parser.add_argument("--port", type=int, default=8765, help="服务端口 (默认 8765)")
    parser.add_argument("--host", default="127.0.0.1", help="绑定地址")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    parser.add_argument(
        "--provider",
        choices=["openai", "anthropic"],
        default=None,
        help="LLM provider (默认从环境变量推断)",
    )
    parser.add_argument("--model", default=None, help="模型名称")
    parser.add_argument("--base-url", default=None, help="三方 API 端点地址（如 https://your-proxy.com/v1）")

    args = parser.parse_args()

    # 设置环境变量供 server 使用
    if args.project_path:
        os.environ["ARCHVIZ_PROJECT_PATH"] = os.path.abspath(args.project_path)
    if args.provider:
        os.environ["ARCHVIZ_PROVIDER"] = args.provider
    if args.model:
        os.environ["ARCHVIZ_MODEL"] = args.model
    if args.base_url:
        os.environ["ARCHVIZ_BASE_URL"] = args.base_url

    if not args.no_browser:
        import threading

        def open_browser():
            import time
            time.sleep(1.2)
            webbrowser.open(f"http://{args.host}:{args.port}")

        threading.Thread(target=open_browser, daemon=True).start()

    print(f"\n🏗️  Arch Visualizer 启动中...")
    print(f"   地址: http://{args.host}:{args.port}")
    if args.project_path:
        print(f"   项目: {os.path.abspath(args.project_path)}")
    print(f"   按 Ctrl+C 停止\n")

    uvicorn.run(
        "arch_visualizer.server:app",
        host=args.host,
        port=args.port,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
