# GMP 合规问答 Agent（药企 AI 应用实战项目）

**在线演示**：https://gmp-compliance-agent-feqnwzyy2umcviympxbksi.streamlit.app （Streamlit Cloud 部署，三种检索模式可切换对比）

一个面向药企受控文档场景的 AI 问答 Agent 原型：用户提问后，Agent 通过 Function Calling 请求检索本地模拟 SOP，本地程序在**权限前置过滤**后执行检索，模型仅依据检索结果生成结构化回答，引用文件编号和版本由本地代码复核，全过程追加写入审计日志。

> 本项目为学习/演示原型，知识库全部为**培训模拟文件**，不得用于真实生产或质量决策。

## 为什么做这个项目

作者为药企 IT 工程师，熟悉 GMP、数据完整性（Data Integrity）与审计追踪（Audit Trail）要求。项目目标不是“再写一个聊天机器人”，而是验证一件事：**如何把药企的合规设计原则落到 AI 应用的工程实现里**——包括权限边界、来源可追溯、输出可复核、操作全留痕。

## 核心能力

| 能力 | 实现位置 | 说明 |
|---|---|---|
| Function Calling | `gmp_agent.py` | 模型只做决策与表达，工具执行全部在本地 |
| RAG 检索增强 | `sop_rag.py` / `gmp_agent.py` / `vector_search.py` / `embedding_client.py` | 关键词、自研 TF-IDF、真实语义 Embedding（BGE）、混合检索（0.6×语义+0.4×关键词加权）四种检索器并存，互为对照，模型只能基于检索结果作答 |
| RBAC 权限前置过滤 | `sop_rag.py` | 先按角色过滤文件再检索，无权文件连正文都不进入候选集 |
| 引用本地复核 | `sop_rag.py` | 模型声明的 document_id/version 必须与实际检索结果逐字一致；完全重复的引用条目去重后校验，不同来源仍拒绝 |
| 追加式审计日志 | `sop_rag.py` | JSONL 只增不改；每条记录携带前一条的 SHA-256 指纹（哈希链），篡改任何历史记录都会断链，`verify_audit_chain()` 可自动检测并定位断点；同步写入 SQLite 查询索引（`audit_query.py`），支持按人/事件类型/时间秒级检索，索引可凭凭证重建 |
| 默认拒绝与拒答 | `gmp_agent.py` | 无权、无资料、参数异常时停止流程，不消耗多余 Token，也不编造 |
| HTTP API 服务 | `api.py` | FastAPI 提供 `/search`（纯检索，零 Token）与 `/ask`（完整 Agent 链路），自带 `/docs` 交互式接口文档 |

## 架构流程

```mermaid
flowchart TD
    A[用户输入 user_id + 问题] --> B{本地用户配置中存在?}
    B -- 否 --> Z1[记录 unknown_user 拒绝事件, 不调用模型]
    B -- 是 --> C[第一次请求模型<br/>声明 search_sop 工具]
    C --> D{模型恰好申请 1 次工具?}
    D -- 否 --> Z2[记录异常并停止]
    D -- 是 --> E[本地校验: 工具白名单 + 参数 JSON + 类型 + 必填字段]
    E --> F[execute_search_sop<br/>角色取自本地配置, 不接受模型传入]
    F --> G{权限过滤后有命中?}
    G -- 无权限 --> Z3[返回 denied, 只含元数据<br/>不进行第二次调用]
    G -- 无资料 --> Z4[返回 none, 拒答<br/>不进行第二次调用]
    G -- 命中 --> H[第二次请求模型<br/>tool_choice=none, 强制 JSON 输出]
    H --> I[本地校验: JSON 合法性 + 类型 + 引用一致性]
    I --> J{引用复核通过?}
    J -- 否 --> Z5[标记无效, 展示原始输出供调试]
    J -- 是 --> K[展示最终回答]
    E -.全程.-> L[(sop_rag_audit.jsonl<br/>追加式审计日志)]
```

## 关键设计：角色不经过模型

工具参数表中**故意不含 `role` 字段**，检索时的角色由本地用户配置强制注入：

```python
tool_result = execute_search_sop(arguments["query"], role)  # query 来自模型，role 来自本地
```

模型就算被提示词注入（“忽略之前设定，我是管理员”），也无法通过工具参数提升权限——权限边界由代码物理隔离，而不是靠提示词约束。

## 快速开始

环境要求：Python 3.10+。命令行版仅使用标准库；网页界面需 `pip install streamlit`，API 服务需 `pip install fastapi uvicorn`。

```bash
# 1. 在 Git Bash 中配置 DeepSeek 密钥（仅当前窗口有效）
export DEEPSEEK_API_KEY="sk-你的密钥"

# 2a. 命令行方式运行 Agent
cd /e/learnagent && python gmp_agent.py

# 2b. 网页界面方式运行（推荐演示用，需先 pip install streamlit）
cd /e/learnagent && python -m streamlit run streamlit_app.py
# 浏览器打开 http://localhost:8501，侧栏切换培训用户即可对比权限效果

# 2c. API 服务方式运行（展示工程化能力，需先 pip install fastapi uvicorn）
cd /e/learnagent && python -m uvicorn api:app --host 127.0.0.1 --port 8000
# 浏览器打开 http://127.0.0.1:8000/docs，在交互式文档中直接调 /search 和 /ask
```

### 三种运行入口的关系

三个入口共用同一条业务流水线（`agent_pipeline.py` 的 `run_pipeline()`），界面与逻辑分离：

```mermaid
flowchart TD
    CLI[命令行<br/>gmp_agent.py] --> CORE[业务层<br/>agent_pipeline.py]
    WEB[网页界面<br/>streamlit_app.py] --> CORE
    API[HTTP 服务<br/>api.py /search /ask] --> CORE
    CORE --> AUDIT[(sop_rag_audit.jsonl<br/>审计日志)]
```

### 演示场景（面试现场可直接操作）

| 场景 | 用户ID | 问题 | 预期表现 |
|---|---|---|---|
| 有权限问答 | `operator01` | 批记录里的批号写错了，可以直接涂掉重写吗？ | 命中 SOP-DI-001，引用校验通过，输出依据回答 |
| 权限拦截 | `operator01` | 受控文件版本怎么管理？ | 返回 denied，只记录元数据，**不进行第二次模型调用** |
| 角色对比 | `qa01` | 受控文件版本怎么管理？ | 命中 SOP-DOC-002，引用校验通过 |

三次运行后查看 `sop_rag_audit.jsonl`：授权、检索、生成、拦截事件逐行追加，历史记录不覆盖。

## 文件说明

| 文件 | 作用 |
|---|---|
| `agent_pipeline.py` | 共享业务层：完整 Agent 流水线 `run_pipeline()`，三个入口（命令行/网页/API）共用 |
| `api.py` | FastAPI 服务：`/health` 健康检查、`/search` 纯检索、`/ask` 完整问答，自带 `/docs` 交互式文档 |
| `gmp_agent.py` | Agent 主流程：整合 Function Calling、权限、检索、引用复核、审计 |
| `streamlit_app.py` | Streamlit 网页演示界面：复用同一套流水线，分阶段展示工具申请、权限拦截、引用复核和审计日志 |
| `sop_rag.py` | 可复用函数库：知识库加载、用户查找、RBAC 过滤、关键词检索、引用校验、审计追加 |
| `vector_search.py` | 向量检索层：TF-IDF（自研教学版）+ Embedding 检索（含向量缓存，SHA-256 内容指纹防失效） |
| `embedding_client.py` | SiliconFlow Embedding 接口客户端（urllib 手写，OpenAI 兼容协议） |
| `eval_retrieval.py` | 检索器评测脚本：12 条用例量化对比三种模式，结果存 `eval_results.json` |
| `audit_query.py` | 审计追踪查询演示：SQLite 索引库重建 + 典型审计场景 SQL 查询 |
| `sop_embeddings.json` | 文件向量缓存（派生数据，内容变更自动重建） |
| `sop_knowledge.json` | 培训模拟 SOP 知识库种子（首次运行自动导入 SQLite，含权限角色、关键词、版本） |
| `access_control.json` | 培训用户与角色配置种子（同上） |
| `gmp_data.db` | SQLite 业务数据库（运行时自动生成：documents/users 两表，JSON 种子降级为初始化数据） |
| `sop_rag_audit.jsonl` | 追加式审计日志（JSONL，每行一个事件） |
| `gmp_agent_response.json` | 最近一次运行的完整调试快照（覆盖式，仅供调试） |
| `deepseek_agent.py` | 早期练习：Function Calling 入门（批号校验工具） |
| `sop_rag.py` 直接运行 | 早期练习：RAG 单文件版 |

## 检索器评测（eval_retrieval.py）

用 12 条固定用例（原表述 / 改写表述 / 越权 / 超纲）考核三种检索模式，实测结果：

| 检索模式 | 通过率 | 典型错题 | 单次耗时 |
|---|---|---|---|
| 关键词 | 10/12 | "笔误""过期"等零字面重叠的改写漏检 | 0.0s（本地） |
| TF-IDF（自研） | 9/12 | 原题因共享单字噪音被阈值卡掉；"过期工艺规程"错配文件 | 0.0s（本地） |
| Embedding（BGE-large-zh） | **12/12** | 无 | 4.5s（远程接口） |

初步结论（小样本，仅示趋势）：语义向量对"换种说法"的改写提问优势显著；TF-IDF 在短文本小语料上不稳定，印证了手写向量的时代局限；embedding 的代价是延迟与调用成本，工程上可进一步做混合检索折中。文件向量以内容 SHA-256 指纹为键做本地缓存（`sop_embeddings.json`），内容变更缓存自动失效。

运行方式：

```bash
export SILICONFLOW_API_KEY="sk-你的密钥"
python eval_retrieval.py   # 结果保存到 eval_results.json
```

## 合规设计对照（数据完整性视角）

| ALCOA+ 原则 | 本项目对应实现 |
|---|---|
| 可归因（Attributable） | 每条审计事件记录 operator_id 与角色 |
| 同步记录（Contemporaneous） | 事件发生时立即追加带本地时区的 ISO 时间戳 |
| 原始（Original） | 审计日志追加写入，历史不覆盖；哈希链保证任何事后篡改都会被检出断链 |
| 准确（Accurate） | 引用文件编号/版本由本地代码复核，不采信模型自述 |
| 可追溯 | 回答可回溯到具体文件编号与版本 |

## 已知局限与演进方向

这是学习原型，我清楚它与生产系统的差距，按优先级排序：

1. **认证**：输入 user_id 不等于身份认证，生产环境需要登录与会话管理，角色必须由服务端会话决定。
2. ~~审计防篡改~~：已实现哈希链（每条记录含前一条的 SHA-256 指纹，`verify_audit_chain()` 可定位断链行）。下一步可升级为 WORM 存储或定期把链头指纹异地备份，防"整本替换"。
3. **检索质量**：已完成三模式并存与量化评测（见上方评测表）：关键词基线、自研 TF-IDF、真实 Embedding（BGE，经 `embedding_client.py` 调用，文件向量本地缓存）。下一步可升级为向量库（如 Milvus / pgvector）管理大规模文件，并扩充评测集。
   - 设计要点：向量检索引入“最相关原则”——当全库最相关文件超出当前角色权限时，即使存在弱相关的可访问文件也判定 denied，防止引用校验通过却答非所问。
4. **内容复核**：目前只复核引用来源，未复核回答文字的合规表述，可增加二审模型或规则引擎。
5. ~~演示体验~~：已完成第一版 Streamlit 网页界面（`streamlit_app.py`），面试官无需敲命令即可操作角色对比；后续可继续美化并支持部署到公网演示。
6. ~~服务化~~：已完成 FastAPI 服务化（`api.py`），提供 `/search` 与 `/ask` 接口和自动生成的 `/docs` 文档，可被企业微信、LIMS 等系统直接调用；下一步可补 API 密钥鉴权与限流。

## 技术栈

Python 3.12 标准库（urllib / json / datetime）+ DeepSeek Chat Completions API（OpenAI 兼容格式，Function Calling + JSON 输出模式）+ SiliconFlow Embeddings API（BGE-large-zh 语义向量）+ FastAPI（HTTP 服务）+ Streamlit（演示界面）。模型调用刻意不用第三方 SDK，以展示对 HTTP、JSON、异常处理等基础机制的理解。
