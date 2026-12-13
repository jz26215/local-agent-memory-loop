# local-agent-memory-loop

**一套零向量数据库、纯本地 Markdown + 本地小模型（Ollama）驱动的 AI Agent 记忆与自进化工程思路。**

[English](README.md) · 中文

> 定位：这是一个**开源架构参考与可运行最小骨架**，不是重型框架。适合个人开发者给 Antigravity、Claude Code、Cursor 等 AI 编程/陪伴助手加上“越用越默契、越迭代越稳、且极省云端额度”的长期记忆与反思闭环。

---

## 为什么做这套东西（核心痛点）

在长期高强度使用云端 AI Agent 的过程中，通常会撞上四个现实问题：

1. **上下文膨胀与污染**：单个会话用久了，哪怕做压缩，上下文也会越来越脏、越跑越慢、Token 消耗越来越高；
2. **“西医切病灶”式的迭代退化**：Git 只记录了“改了什么代码（What）”，没记录“当初为什么绕这个弯（Why）”。AI 在局部修 Bug 时，很容易把前人踩坑填平的“丑但必要”的约束当冗余删掉，导致越迭代 Bug 越多；
3. **重型向量库杀鸡用牛刀**：个人场景往往只有几十到几百条高价值记忆，维护 Qdrant/Milvus + Embedding 管线既重又黑盒，人类没法直接打开改；
4. **自反思系统的“过拟合 / 过度保守”陷阱**：如果把每次踩坑无脑写死成永久禁令，Agent 会变成“一招鲜吃遍天”的保守老油条，放弃高收益的新思路。

---

## 整体架构（四层解耦闭环）

```text
┌─────────────────────────── 你的本机 ───────────────────────────┐
│                                                                │
│  1. 个人长期记忆层 (MCP: local-memory)                         │
│     ├── MEMORY.md (≤150行总索引 + 顶部置顶高频默契)             │
│     ├── memories/{user, feedback, project, reference}/*.md     │
│     ├── 本地 Ollama 小模型 (如 qwen3.5:4b, 零云端额度)         │
│     │     ├─ locate_memory     : 从目录精准定位 1~3 个文件     │
│     │     └─ dream_consolidate : 离线“做梦”审计去重与矛盾检测  │
│     └── 本地 Git 自动快照 (每次增删自动 commit，防误删回滚)    │
│                                                                │
│  2. 项目级决策与雷点层 (跟随项目仓库，不污染个人记忆)           │
│     └── <project>/docs/decisions/                              │
│           ├─ 00-pitfalls.md    (雷点档案 + 复现计数 + 生命周期) │
│           └─ 01-why-xxx.md     (按模块记“为什么这么写” ADR)     │
│                                                                │
│  3. 沙箱试错实验室 (AgentLab/)                                 │
│     └── 高风险/高创意方案先在独立沙箱跑通验证，再迁回正式项目   │
│                                                                │
│  4. 经验升格闸门 (Human-in-the-Loop → SKILL.md)                │
│     └── 复现达阈值 + 标注“生效前提” + 人工拍板后升格为全局技能  │
│                                                                │
└────────────────────────────────────────────────────────────────┘
```

---

## 核心设计亮点

1. **检索不靠推理模型，靠轻量小模型“翻目录”**
   - 曾用 7B 推理模型做检索，发现长思考链纯属浪费时间；换成 4B 非思考模式（`think: false` + `format: json`）只读精简目录，1~2 秒精准定位目标文件路径，云端大模型再按需读取原文，**零幻觉失真、极省云端额度**。
2. **个人记忆与项目决策严格分层**
   - 跨会话偏好、纠偏默契（`feedback`）放个人记忆库；具体代码为什么这么写（ADR）与踩坑雷点放项目自身的 `docs/decisions/`，互不污染。
3. **生命周期状态 + 复现计数（防有毒规则污染）**
   - 每条雷点/经验带 `Recurrence` 计数与 4 态流转：`OPEN`（初记）→ `BARRED`（已用代码/测试硬拦截）→ `ABSORBED`（经人工拍板升格为全局 Skill）→ `ARCHIVED`（前提失效归档）。
4. **防过拟合与“探索-利用”平衡**
   - 每条规则必须写明**生效前提**，不写死绝对禁令；鼓励高风险新思路先去独立沙箱 `AgentLab/` 试错，而不是为了求稳直接扼杀探索。
5. **合规的决策摘要沉淀**
   - 改代码前先查 `docs/decisions/` 和 `00-pitfalls.md`，改完验证通过后再追加精炼的决策摘要（问题 → 排除方案 → 现方案原因 → 生效前提），**绝不输出或保存模型原始隐藏思维链**。

---

## 文档与可运行骨架

| 文件 | 说明 |
|---|---|
| [docs/01-two-layer-memory.md](docs/01-two-layer-memory.md) | 个人记忆（四分类 + 150 行索引）与项目 ADR/雷点双层解耦设计 |
| [docs/02-local-ollama-retrieval-and-dream.md](docs/02-local-ollama-retrieval-and-dream.md) | 本地 Ollama 小模型零额度检索、`keep_alive` 显存平衡与 Auto Dream 审计 |
| [docs/03-skill-evolution-and-anti-overfitting.md](docs/03-skill-evolution-and-anti-overfitting.md) | 错题/妙笔升格 Skill 的生命周期、人工闸门与防过拟合原则 |
| [server/memory_mcp_server.py](server/memory_mcp_server.py) | 开箱即用的本地 MCP 服务端（仅依赖 `mcp` + Python 标准库） |
| [templates/](templates) | 可直接复用的 `AGENTS.md` 行为协议、ADR 与雷点档案模板 |

---

## 3 分钟快速试用

```bash
# 1. 安装依赖（Python 3.10+，仅需 mcp 库）
pip install mcp

# 2. 确保本地 Ollama 已拉取轻量模型（示例：qwen3.5:4b）
ollama pull qwen3.5:4b

# 3. 在你的 Agent 客户端 mcp_config.json 中注册：
```

```json
{
  "mcpServers": {
    "local-memory": {
      "command": "python",
      "args": ["/path/to/local-agent-memory-loop/server/memory_mcp_server.py"],
      "env": {
        "MEMORY_DIR": "/path/to/your/AgentMemory",
        "OLLAMA_URL": "http://127.0.0.1:11434",
        "OLLAMA_MODEL": "qwen3.5:4b"
      }
    }
  }
}
```

然后把 `templates/AGENTS.md.example` 里的规则片段粘进你的全局规则文件（如 `GEMINI.md` / `CLAUDE.md` / `.cursorrules`）即可使用。

---

## 许可

MIT License。欢迎 Fork、魔改或只拿走你觉得顺手的那一环思路。
