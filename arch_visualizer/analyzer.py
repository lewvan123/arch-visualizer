"""核心分析引擎：调用 LLM 分析项目架构，生成可视化 JSON"""
import json
import asyncio
from dataclasses import dataclass, field
from typing import Callable, Awaitable

from .scanner import ProjectScan, summarize_scan
from .llm_provider import BaseLLMProvider


@dataclass
class AnalysisProgress:
    stage: str = "idle"
    message: str = ""
    percent: int = 0


@dataclass
class VisualizationData:
    """与 nanobot-visualizer 兼容的输出格式"""
    project_name: str = ""
    nodes: list = field(default_factory=list)
    edges: list = field(default_factory=list)
    steps: list = field(default_factory=list)
    module_files: dict = field(default_factory=dict)
    svg_height: int = 560

    def to_dict(self) -> dict:
        return {
            "project_name": self.project_name,
            "nodes": self.nodes,
            "edges": self.edges,
            "steps": self.steps,
            "module_files": self.module_files,
            "svgHeight": self.svg_height,
        }


SYSTEM_PROMPT = """你是一个软件架构分析专家。你的任务是分析项目的源代码结构，识别核心模块、它们之间的数据流关系，并生成一个可交互的架构可视化。

你必须输出严格的 JSON 格式。不要输出任何其他文本、markdown 或解释。"""

STEP1_IDENTIFY_MODULES = """分析以下项目，识别出 6-12 个核心模块/组件。

{project_summary}

---

请输出 JSON，格式如下：
```json
{{
  "modules": [
    {{
      "id": "模块唯一ID（英文，用作变量名）",
      "label": "简短中文名称（2-6字）",
      "icon": "一个 emoji 表示该模块",
      "description": "一句话描述该模块的职责",
      "color": "十六进制颜色（如 #3b82f6）",
      "files": ["关键源码文件的相对路径（1-4个）"]
    }}
  ]
}}
```

要求：
1. 模块应代表独立的架构组件（如：API层、业务逻辑、数据访问、消息队列等）
2. 每个模块有明确的单一职责
3. 按数据流从入口到出口排列
4. 包含用户/外部系统作为起止节点
5. 颜色要互相区分，使用鲜明色
"""

STEP2_IDENTIFY_FLOWS = """基于以下项目的模块划分，分析模块间的数据流和调用关系。

项目信息：
{project_summary}

已识别模块：
{modules_json}

---

请输出 JSON，格式如下：
```json
{{
  "edges": [
    ["源模块id", "目标模块id", "类型"]
  ],
  "scenarios": [
    {{
      "name": "场景名称（如：用户登录流程）",
      "description": "场景简述"
    }}
  ]
}}
```

edge 类型：
- "forward": 正向数据流（请求方向）
- "response": 响应/回流
- "tool": 工具/插件调用
- "event": 事件/异步通知

要求：
1. edges 覆盖所有主要数据路径
2. 场景应代表该项目最典型的 2-3 个使用流程（从用户操作开始到最终响应）
3. 选择能体现项目架构特色的场景
"""

STEP3_GENERATE_STEPS = """基于以下项目的模块和数据流信息，为场景 "{scenario_name}" 生成详细的执行步骤动画序列。

项目信息（简要）：
{project_brief}

模块列表：
{modules_json}

数据流连线：
{edges_json}

场景描述：{scenario_desc}

---

请输出 JSON，格式如下：
```json
{{
  "steps": [
    {{
      "active": ["当前活跃的模块id数组"],
      "completed": ["已完成的模块id数组"],
      "edges": [["源id","目标id","类型"]],
      "title": "步骤标题（如：📱 步骤1：用户发起请求）",
      "desc": "详细描述该步骤发生了什么（2-4行）",
      "data": "该步骤的关键数据/代码示意（伪代码，3-6行）",
      "status": {{"模块id": "该模块当前状态文本"}}
    }}
  ]
}}
```

要求：
1. 步骤数量 10-20 步，展示完整的数据流转过程
2. 每步只有 1-3 个模块处于 active 状态
3. completed 累积记录已经处理完的模块
4. edges 只包含当前步骤正在活跃的连线
5. desc 要技术准确但通俗易懂
6. data 用伪代码展示该步骤关键的函数调用或数据结构
7. status 为当前 active 模块的简短状态文本
"""


def _extract_json(text: str) -> dict:
    """从 LLM 回复中提取 JSON（容错处理各种格式问题）"""
    import re

    text = text.strip()

    # 去掉 markdown 代码块
    if "```" in text:
        # 提取代码块内容
        match = re.search(r'```(?:json)?\s*\n(.*?)```', text, re.DOTALL)
        if match:
            text = match.group(1).strip()

    # 尝试找 JSON 对象边界
    start = text.find("{")
    if start == -1:
        raise ValueError(f"无法解析 JSON: {text[:200]}")

    # 找匹配的最外层 }（忽略字符串内的括号）
    depth = 0
    end = start
    in_string = False
    escape_next = False
    for i in range(start, len(text)):
        ch = text[i]
        if escape_next:
            escape_next = False
            continue
        if ch == '\\':
            escape_next = True
            continue
        if ch == '"' and not escape_next:
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                end = i
                break

    raw_json = text[start:end + 1]

    # 尝试直接解析
    try:
        return json.loads(raw_json)
    except json.JSONDecodeError:
        pass

    # 容错处理：去除注释（// 和 /* */）
    cleaned = re.sub(r'//[^\n]*', '', raw_json)
    cleaned = re.sub(r'/\*.*?\*/', '', cleaned, flags=re.DOTALL)

    # 容错处理：去除尾逗号（如 ,] 或 ,}）
    cleaned = re.sub(r',\s*([}\]])', r'\1', cleaned)

    # 容错处理：修复多行字符串中未转义的换行
    # 找到所有字符串值，确保内部换行被转义
    def fix_multiline_strings(match):
        content = match.group(0)
        # 替换字符串内部的真实换行为 \n
        inner = content[1:-1]  # 去掉首尾引号
        inner = inner.replace('\n', '\\n').replace('\r', '\\r').replace('\t', '\\t')
        return '"' + inner + '"'

    # 匹配 JSON 字符串（处理转义引号）
    cleaned = re.sub(r'"(?:[^"\\]|\\.)*"', fix_multiline_strings, cleaned, flags=re.DOTALL)

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as e:
        # 最后尝试：逐行修复
        lines = cleaned.split('\n')
        fixed_lines = []
        for line in lines:
            stripped = line.rstrip()
            # 去掉行尾注释
            if '//' in stripped:
                in_str = False
                for idx, c in enumerate(stripped):
                    if c == '"' and (idx == 0 or stripped[idx-1] != '\\'):
                        in_str = not in_str
                    elif not in_str and stripped[idx:idx+2] == '//':
                        stripped = stripped[:idx].rstrip()
                        break
            fixed_lines.append(stripped)
        final = '\n'.join(fixed_lines)
        final = re.sub(r',\s*([}\]])', r'\1', final)

        try:
            return json.loads(final)
        except json.JSONDecodeError:
            raise ValueError(f"JSON 解析失败: {str(e)}\n原始内容前500字符:\n{raw_json[:500]}")


def _layout_nodes(modules: list) -> list:
    """自动布局：将模块排列成合理的网格"""
    count = len(modules)
    cols = 3 if count <= 12 else 4
    col_width = 180
    row_height = 95
    margin_x = 50
    margin_y = 30
    node_w = 140
    node_h = 48

    nodes = []
    for i, mod in enumerate(modules):
        row = i // cols
        col = i % cols
        nodes.append({
            "id": mod["id"],
            "x": margin_x + col * col_width,
            "y": margin_y + row * row_height,
            "w": node_w,
            "h": node_h,
            "icon": mod.get("icon", "📦"),
            "label": mod["label"],
            "color": mod.get("color", "#3b82f6"),
        })
    return nodes


async def analyze_project(
    scan: ProjectScan,
    provider: BaseLLMProvider,
    on_progress: Callable[[AnalysisProgress], Awaitable[None]] = None,
) -> VisualizationData:
    """主分析流程：分3步调用 LLM"""

    async def report(stage: str, message: str, percent: int):
        if on_progress:
            await on_progress(AnalysisProgress(stage=stage, message=message, percent=percent))

    project_summary = summarize_scan(scan)
    result = VisualizationData(project_name=scan.name)

    # === Step 1: 识别模块 ===
    await report("modules", "正在识别项目核心模块...", 10)
    prompt = STEP1_IDENTIFY_MODULES.format(project_summary=project_summary[:12000])
    resp = await provider.chat([
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ])
    modules_data = _extract_json(resp.content)
    modules = modules_data.get("modules", [])
    await report("modules", f"已识别 {len(modules)} 个模块", 30)

    # 生成节点布局
    result.nodes = _layout_nodes(modules)

    # 生成 module_files 映射
    for mod in modules:
        result.module_files[mod["id"]] = {
            "title": f"{mod.get('icon', '📦')} {mod['label']}",
            "desc": mod.get("description", ""),
            "files": mod.get("files", []),
        }

    # === Step 2: 识别数据流和场景 ===
    await report("flows", "正在分析数据流和典型场景...", 40)
    prompt2 = STEP2_IDENTIFY_FLOWS.format(
        project_summary=project_summary[:8000],
        modules_json=json.dumps(modules, ensure_ascii=False, indent=2),
    )
    resp2 = await provider.chat([
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": prompt2},
    ])
    flows_data = _extract_json(resp2.content)
    result.edges = flows_data.get("edges", [])
    scenarios = flows_data.get("scenarios", [])
    await report("flows", f"已识别 {len(result.edges)} 条连线，{len(scenarios)} 个场景", 55)

    # === Step 3: 为每个场景生成步骤 ===
    all_scenarios_steps = []
    project_brief = f"项目: {scan.name}\n语言: {', '.join(scan.language_stats.keys())}"

    for idx, scenario in enumerate(scenarios[:3]):  # 最多3个场景
        pct = 55 + int((idx + 1) / min(len(scenarios), 3) * 40)
        await report("steps", f"正在生成场景 {idx+1}: {scenario['name']}...", pct)

        prompt3 = STEP3_GENERATE_STEPS.format(
            project_brief=project_brief,
            modules_json=json.dumps([{"id": m["id"], "label": m["label"]} for m in modules], ensure_ascii=False),
            edges_json=json.dumps(result.edges, ensure_ascii=False),
            scenario_name=scenario["name"],
            scenario_desc=scenario.get("description", ""),
        )
        resp3 = await provider.chat([
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt3},
        ])
        steps_data = _extract_json(resp3.content)
        all_scenarios_steps.append({
            "name": scenario["name"],
            "description": scenario.get("description", ""),
            "steps": steps_data.get("steps", []),
        })

    result.steps = all_scenarios_steps

    # 计算 SVG 高度
    rows = (len(modules) + 2) // 3
    result.svg_height = max(400, rows * 95 + 80)

    await report("done", "分析完成！", 100)
    return result
