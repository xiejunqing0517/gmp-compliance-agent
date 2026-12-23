import json  # 导入 json 模块，用于处理工具参数、模型结构化输出和调试文件
import os  # 导入 os 模块，用于从环境变量读取 DeepSeek API Key
from urllib.error import HTTPError, URLError  # 导入网络异常类型，分别处理服务器错误和连接错误
from urllib.request import Request, urlopen  # 导入 Python 标准库中的请求构造器和发送工具
from sop_rag import append_audit_log, filter_authorized_documents, find_user, load_documents, load_users, retrieve_best_document, validate_citation  # 复用前面课程的检索、权限、用户和审计函数
from vector_search import chunk_documents, retrieve_best_document_embedding, retrieve_best_document_hybrid, retrieve_best_document_vector  # 功能：导入切块函数和三种向量系检索函数；语法：from 模块 import 多个函数逗号分隔；逻辑：分块是检索层通用预处理，四种检索器共用


DENY_MARGINS = {"keyword": 0, "vector": 0.05, "embedding": 0.05, "hybrid": 0.05}  # 功能：各模式“最相关原则”的容差带；语法：字典按模式查值；逻辑：连续分数存在噪音级波动，全库最佳只比有权最佳高一丁点时视为打平放行，避免安全机制误杀正确答案——像检验判定限不得严于仪器精密度；hybrid同为连续分数沿用同档容差


def execute_search_sop(query, role, mode="keyword"):  # 定义真正由本地执行的 SOP 检索工具，角色来自本地用户配置而不是模型参数；mode是检索模式参数，默认keyword保证旧调用行为不变
    documents = load_documents()  # 加载本地全部培训模拟 SOP
    authorized_documents = filter_authorized_documents(documents, role)  # 先按当前登录用户的角色过滤可访问文件
    authorized_chunks = chunk_documents(authorized_documents)  # 功能：把有权文件切成检索块；语法：函数调用；逻辑：先过滤再切块，顺序不能反——无权限文件的块从一开始就不得产生，而不是产生后再藏
    all_chunks = chunk_documents(documents)  # 功能：全库切块，供“最相关原则”检查；语法：同上
    if mode == "vector":  # 功能：按模式选择检索器；语法：==比较字符串；逻辑：权限过滤在前、检索器选择在后，两种模式共用同一条安全链
        best_document, score = retrieve_best_document_vector(query, authorized_chunks)  # 功能：向量检索，返回命中的块和0到1的相似度；语法：元组解包；逻辑：能容忍“换种说法”的提问
    elif mode == "embedding":  # 功能：真实语义向量分支；语法：elif在前一条件不成立时再判断；逻辑：与TF-IDF同接口，只换向量化器，权限链完全复用
        best_document, score = retrieve_best_document_embedding(query, authorized_chunks)  # 功能：embedding检索，返回命中的块和0到1的相似度；语法：同上
    elif mode == "hybrid":  # 功能：混合检索分支；语法：elif；逻辑：语义和字面加权融合，取长补短
        best_document, score = retrieve_best_document_hybrid(query, authorized_chunks)  # 功能：混合检索，返回命中的块和融合分；语法：同上
    else:  # 功能：默认关键词分支；语法：else处理非vector情况；逻辑：未知模式也走关键词，行为可预期
        best_document, score = retrieve_best_document(query, authorized_chunks)  # 功能：关键词检索，返回命中的块和命中计数；语法：同上
    if mode == "vector":  # 功能：全库最相关检查使用同一检索器；语法：if分支；逻辑：口径必须一致，否则两种分数不可比
        candidate_document, candidate_score = retrieve_best_document_vector(query, all_chunks)  # 功能：不限权限找全库最相关块；语法：元组解包
    elif mode == "embedding":  # 功能：embedding模式的全库检查；语法：elif；逻辑：“最相关原则”检查必须与候选集检索用同一个向量化器，否则两边分数尺度不同无法公平比较
        candidate_document, candidate_score = retrieve_best_document_embedding(query, all_chunks)  # 功能：不限权限找全库最相关块；语法：元组解包
    elif mode == "hybrid":  # 功能：hybrid模式的全库检查；语法：elif；逻辑：融合分的全库口径必须与候选集一致
        candidate_document, candidate_score = retrieve_best_document_hybrid(query, all_chunks)  # 功能：不限权限找全库最相关块；语法：元组解包
    else:  # 功能：关键词模式分支；语法：else
        candidate_document, candidate_score = retrieve_best_document(query, all_chunks)  # 功能：关键词模式的全库检查；语法：同上
    margin = DENY_MARGINS.get(mode, 0)  # 功能：取本模式容差带；语法：.get(键, 默认值)，未知模式按最严的0处理；逻辑：安全类参数默认值要取保守方向
    if candidate_document is not None and (best_document is None or (candidate_document["document_id"] != best_document["document_id"] and candidate_score - score > margin)):  # 功能：判定“最相关的资料确实无权访问”；语法：and连接两个条件，括号里并列“全库最佳属于另一份文件”且“分差超过容差带”；逻辑：两个条件同时成立才拦截——防止引用校验通过却答非所问，同时容忍连续分数的噪音级波动；有权候选完全为空时仍直接拦截，容差不放行“没有合法资料”的情况
        return {"found": False, "access": "denied", "document_id": candidate_document["document_id"], "version": candidate_document["version"], "retrieval_mode": mode, "message": "当前角色无权访问与该问题最相关的文件，正文不会提供给模型"}  # 只返回拒绝状态和元数据，不返回正文
    if best_document is not None:  # 有权限候选集中找到相关资料且与全库最佳一致时，返回必要正文字段
        return {  # 返回结构化工具结果，供本地程序和模型共同使用
            "found": True,  # 明确表示已经找到可用依据
            "access": "allowed",  # 记录该文件通过当前角色的权限检查
            "score": score,  # 返回检索得分，便于调试检索过程（关键词模式是命中计数，向量模式是0到1相似度）
            "retrieval_mode": mode,  # 功能：记录本次使用的检索模式；逻辑：审计和界面展示需要知道分数的含义
            "document": {  # 只向模型提供回答所需的文件字段
                "document_id": best_document["document_id"],  # 提供实际文件编号
                "version": best_document["version"],  # 提供实际文件版本
                "title": best_document["title"],  # 提供文件标题
                "status": best_document["status"],  # 保留培训模拟状态，防止误称真实生效文件
                "chunk_index": best_document["chunk_index"],  # 功能：命中的块序号；逻辑：定位到“第几块”，引用可追溯粒度从文件细化到块，像审计定位到批记录的某一行
                "chunk_total": best_document["chunk_total"],  # 功能：本篇总块数；逻辑：配合块序号展示完整位置信息
                "content": best_document["content"],  # 只提供命中块的正文，而不是整篇——省Token且减少无关内容干扰模型
            },  # 文件字段定义结束
        }  # 成功检索结果定义结束
    return {"found": False, "access": "none", "retrieval_mode": mode, "message": "未检索到当前角色可访问的相关模拟 SOP"}  # 没有匹配时返回明确的无依据结果


def call_deepseek(messages, tools, response_json=False, tool_choice="auto"):  # 定义通用模型请求函数，支持工具声明、工具禁用和 JSON 输出
    api_key = os.getenv("DEEPSEEK_API_KEY")  # 从当前终端环境变量读取新的 DeepSeek API Key
    if not api_key:  # 检查密钥是否存在
        raise SystemExit("未检测到 DEEPSEEK_API_KEY，请先配置新的 DeepSeek API Key。")  # 缺少密钥时停止，不发送请求
    request_data = {  # 创建 DeepSeek 对话请求体
        "model": "deepseek-flash",  # 使用支持工具调用的 deepseek-flash 模型
        "messages": messages,  # 传入当前完整对话历史
        "tools": tools,  # 声明模型可以请求调用的工具
        "tool_choice": tool_choice,  # 第一次允许自动选工具，第二次禁止再次调用工具
        "thinking": {"type": "disabled"},  # 使用非思考模式，保持基础 Agent 流程清晰
        "max_tokens": 768,  # 限制每次请求生成的最大 Token 数量
        "stream": False,  # 使用完整非流式响应，便于解析工具调用和 JSON 答案
    }  # 请求体定义结束
    if response_json:  # 只有生成最终答案时才要求 JSON 输出
        request_data["response_format"] = {"type": "json_object"}  # 约束最终回答包含可解析的 answer 和 citations 字段
    request_body = json.dumps(request_data, ensure_ascii=False).encode("utf-8")  # 把请求体转换成 UTF-8 编码的 JSON 字节
    headers = {  # 创建身份验证和内容格式请求头
        "Authorization": f"Bearer {api_key}",  # 携带密钥但不打印或保存密钥
        "Content-Type": "application/json",  # 声明请求体为 JSON 格式
    }  # 请求头定义结束
    request = Request("https://api.deepseek.com/chat/completions", data=request_body, headers=headers, method="POST")  # 构造 DeepSeek POST 请求
    try:  # 捕获模型请求中的服务器和网络错误
        with urlopen(request, timeout=90) as response:  # 发送请求并等待响应，最多等待 90 秒
            status_code = response.status  # 读取 HTTP 状态码
            response_text = response.read().decode("utf-8")  # 读取并解码响应 JSON 文本
    except HTTPError as error:  # 捕获密钥、余额、参数等 HTTP 错误
        error_body = error.read().decode("utf-8", errors="replace")  # 读取服务器错误详情
        raise SystemExit(f"DeepSeek API 请求失败：HTTP {error.code}\n{error_body}")  # 显示错误详情后停止
    except URLError as error:  # 捕获网络连接和超时错误
        raise SystemExit(f"网络连接失败：{error.reason}")  # 显示网络错误原因后停止
    return status_code, json.loads(response_text)  # 返回状态码和解析后的响应字典


def run_agent():  # 定义 GMP 问答 Agent v1 的完整主流程
    user_id = input("请输入培训用户ID（operator01 或 qa01，直接回车默认 operator01）：").strip() or "operator01"  # 接收培训用户标识，空输入使用操作员
    question = input("请输入问题（直接回车使用批号更正默认问题）：").strip()  # 接收用户本次问题
    if not question:  # 用户直接回车时设置默认问题
        question = "批记录里的批号写错了，可以直接涂掉重写吗？"  # 使用能够命中记录更正文件的默认问题
    current_user = find_user(user_id, load_users())  # 从本地配置查找用户和角色，不信任用户直接提供角色
    if current_user is None:  # 未找到用户时拒绝继续
        append_audit_log({"event_type": "agent_authorization", "operator_id": user_id, "question": question, "result": "denied", "reason": "unknown_user"})  # 记录未知用户拒绝事件
        print("未知培训用户，已拒绝访问。")  # 显示拒绝信息
        return  # 不调用模型
    role = current_user["role"]  # 取得本地配置的用户角色，供本地检索工具强制使用
    print(f"当前培训用户：{current_user['display_name']}，角色：{role}")  # 显示本次模拟身份
    tools = [  # 定义模型可见的工具列表
        {  # 开始定义 SOP 检索工具
            "type": "function",  # 声明这是本地函数工具
            "function": {  # 开始描述工具名称、用途和参数
                "name": "search_sop",  # 设置模型请求时使用的工具名称
                "description": "在当前用户有权限的培训模拟SOP中检索资料。用户询问受控文件、记录更正、文件版本或AI复核时必须调用。",  # 告诉模型何时使用工具
                "parameters": {  # 使用 JSON Schema 描述工具参数
                    "type": "object",  # 参数整体必须是对象
                    "properties": {  # 定义允许的参数字段
                        "query": {"type": "string", "description": "用于检索SOP的用户问题或关键词，不要包含用户角色或权限要求"},  # 查询只包含业务问题，角色由本地控制
                    },  # 参数字段定义结束
                    "required": ["query"],  # 查询字符串为必填参数
                    "additionalProperties": False,  # 禁止模型添加角色等其他字段
                },  # 参数结构定义结束
            },  # 函数描述定义结束
        },  # 工具定义结束
    ]  # 工具列表定义结束
    messages = [  # 创建初始消息，规定模型只能通过工具获得 SOP 依据
        {"role": "system", "content": "你是药企GMP问答Agent。涉及SOP知识时必须调用search_sop，不得凭记忆回答。工具返回found=true后，只能依据document内容作答，并只输出JSON对象：{\"answer\":\"回答\",\"citations\":[{\"document_id\":\"实际文件编号\",\"version\":\"实际版本\"}]}，不要Markdown。不得把培训模拟文件称为真实生效SOP。"},  # 规定工具使用和最终输出结构
        {"role": "user", "content": question},  # 添加用户本次问题
    ]  # 初始消息列表定义结束
    first_status, first_response = call_deepseek(messages, tools)  # 第一次请求模型，让它提出 SOP 检索工具调用
    assistant_message = first_response["choices"][0]["message"]  # 取出可能包含 tool_calls 的 assistant 消息
    tool_calls = assistant_message.get("tool_calls", [])  # 读取模型提出的工具调用列表
    if len(tool_calls) != 1:  # 本练习要求模型恰好提出一次检索调用
        append_audit_log({"event_type": "agent_error", "operator_id": user_id, "role": role, "question": question, "reason": "expected_one_tool_call", "tool_call_count": len(tool_calls)})  # 记录工具调用数量不符合预期
        raise SystemExit(f"模型返回了 {len(tool_calls)} 个工具调用，本练习要求恰好 1 个。原始回答：{assistant_message.get('content', '')}")  # 停止并显示原始回答
    tool_call = tool_calls[0]  # 取出唯一的工具调用请求
    if tool_call["function"]["name"] != "search_sop":  # 使用工具允许名单检查名称
        raise SystemExit("模型请求了未授权工具，已拒绝执行。")  # 未授权工具直接拒绝
    try:  # 捕获工具参数 JSON 解析错误
        arguments = json.loads(tool_call["function"]["arguments"])  # 把模型生成的参数字符串解析成 Python 对象
    except json.JSONDecodeError:  # 参数不是合法 JSON 时进入异常分支
        raise SystemExit("模型返回的检索参数不是合法 JSON，已拒绝执行。")  # 拒绝无效参数
    if not isinstance(arguments, dict) or len(arguments) != 1 or not isinstance(arguments.get("query"), str):  # 检查参数只能是包含字符串 query 的单字段对象
        raise SystemExit("检索参数结构不符合约定，已拒绝执行。")  # 阻止额外字段或错误类型进入本地工具
    tool_result = execute_search_sop(arguments["query"], role)  # 使用本地角色而不是模型角色执行真实检索
    append_audit_log({"event_type": "tool_execution", "operator_id": user_id, "role": role, "tool_name": "search_sop", "query": arguments["query"], "found": tool_result["found"], "access": tool_result["access"], "document_id": tool_result.get("document", {}).get("document_id", tool_result.get("document_id")), "version": tool_result.get("document", {}).get("version", tool_result.get("version"))})  # 记录实际检索结果和访问状态，不记录 API Key
    print(f"模型请求工具：search_sop，参数：{arguments}")  # 显示模型提出的检索请求
    print(f"本地工具结果：{tool_result}")  # 显示本地权限和检索的真实结果
    messages.append(assistant_message)  # 把模型工具调用消息加入历史
    messages.append({"role": "tool", "tool_call_id": tool_call["id"], "content": json.dumps(tool_result, ensure_ascii=False)})  # 按调用 ID 添加本地工具结果
    if not tool_result["found"]:  # 无权限或无资料时不进行第二次模型调用
        with open("gmp_agent_response.json", "w", encoding="utf-8") as response_file:  # 保存第一次响应和工具结果用于调试
            json.dump({"first_response": first_response, "tool_result": tool_result}, response_file, ensure_ascii=False, indent=2)  # 写入未继续生成的调试记录
        print(tool_result["message"])  # 显示本地确定的拒绝或无依据信息
        print("未进行第二次模型调用，未生成无依据回答。")  # 明确程序主动节省调用并阻止编造
        return  # 结束 Agent 流程
    second_status, second_response = call_deepseek(messages, tools, response_json=True, tool_choice="none")  # 第二次请求只根据工具资料生成 JSON 答案，不再调用工具
    raw_content = second_response["choices"][0]["message"].get("content")  # 读取最终 JSON 文本
    parse_error = ""  # 初始化结构化输出解析错误
    try:  # 捕获最终答案 JSON 解析错误
        model_output = json.loads(raw_content)  # 把最终 JSON 文本转换成 Python 对象
    except (json.JSONDecodeError, TypeError):  # 捕获非法 JSON 或空正文
        model_output = {}  # 使用空字典保证后续校验安全
        parse_error = "模型正文不是合法 JSON"  # 记录解析失败原因
    if not isinstance(model_output, dict):  # 检查输出是否为 JSON 对象
        model_output = {}  # 非对象输出按无效结果处理
        parse_error = "模型正文不是 JSON 对象"  # 记录结构类型错误
    citation_result = validate_citation(model_output, tool_result["document"])  # 核对引用是否等于本地工具实际返回的文件和版本
    if parse_error:  # 如果存在 JSON 解析或类型错误
        citation_result = {"passed": False, "reason": parse_error}  # 使用具体解析错误作为校验结果
    answer = model_output.get("answer", "")  # 读取最终回答字段
    if not isinstance(answer, str):  # 非字符串回答不作为有效答案
        answer = ""  # 将异常回答类型替换为空字符串
    first_usage = first_response.get("usage", {})  # 读取第一次工具决策请求的 Token 用量
    second_usage = second_response.get("usage", {})  # 读取最终回答请求的 Token 用量
    total_tokens = first_usage.get("total_tokens", 0) + second_usage.get("total_tokens", 0)  # 累加两次模型调用的 Token
    with open("gmp_agent_response.json", "w", encoding="utf-8") as response_file:  # 打开文件保存完整 Agent 调试信息
        json.dump({"first_response": first_response, "tool_result": tool_result, "second_response": second_response, "model_output": model_output, "citation_validation": citation_result}, response_file, ensure_ascii=False, indent=2)  # 保存两次响应、工具结果和引用校验
    append_audit_log({"event_type": "agent_generation", "operator_id": user_id, "role": role, "question": question, "document_id": tool_result["document"]["document_id"], "version": tool_result["document"]["version"], "citation_check_passed": citation_result["passed"], "citation_check_reason": citation_result["reason"], "answer": answer, "total_tokens": total_tokens})  # 记录最终回答、来源和校验结果
    print(f"第一次 HTTP 状态码：{first_status}，第二次 HTTP 状态码：{second_status}")  # 显示两次请求状态码
    if citation_result["passed"]:  # 引用通过后才作为有效 Agent 答案展示
        print(f"引用校验通过：{citation_result['reason']}")  # 显示来源核验结果
        print(f"Agent 最终回答：\n{answer}")  # 显示最终有效回答
    else:  # 引用或结构校验失败时拦截答案
        print(f"引用校验未通过：{citation_result['reason']}")  # 显示失败原因
        print("该回答已标记为无效，不应作为受控问答结果。")  # 明确输出不能作为有效受控答案
        print(f"模型原始输出：\n{raw_content}")  # 显示原始输出用于调试
    print(f"两次请求总 Token：{total_tokens}")  # 显示完整 Agent 流程的 Token 消耗
    print("完整过程已保存到 gmp_agent_response.json，审计事件已追加到 sop_rag_audit.jsonl")  # 提示调试文件和审计位置


if __name__ == "__main__":  # 只有直接运行本文件时才启动 Agent，导入时可单独测试本地检索工具
    run_agent()  # 启动 GMP 问答 Agent v1
