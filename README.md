# 🏗️ Arch Visualizer

通用项目架构可视化生成器 - 输入任意项目路径，自动生成交互式架构动画。

## 快速开始

```bash
# 安装
cd ~/arch-visualizer
pip install -e .

# 使用（需要设置 LLM API Key）
export ANTHROPIC_API_KEY="your-key"   # 或 OPENAI_API_KEY
python -m arch_visualizer /path/to/your/project
```

浏览器会自动打开，展示分析进度和最终的交互式架构可视化。

## 支持的 LLM

- **Anthropic** (Claude): 设置 `ANTHROPIC_API_KEY`
- **OpenAI** (GPT-4o): 设置 `OPENAI_API_KEY`

通过 `--provider` 参数或环境变量 `ARCHVIZ_PROVIDER` 指定。

## CLI 参数

```
python -m arch_visualizer [项目路径] [选项]

选项:
  --port PORT        服务端口 (默认 8765)
  --host HOST        绑定地址 (默认 127.0.0.1)
  --no-browser       不自动打开浏览器
  --provider NAME    LLM provider (openai/anthropic)
  --model NAME       模型名称
```

## 开源协议

本项目采用 [MIT License](LICENSE)。
