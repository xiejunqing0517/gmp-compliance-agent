import json  # 功能：处理工具参数、模型结构化输出；语法：标准库模块

from gmp_agent import call_deepseek, execute_search_sop  # 功能：复用模型请求函数和带权限检索工具；语法：from 模块 import 函数；逻辑：业务逻辑只维护一份
from sop_rag import append_audit_log, find_user, load_users, validate_citation  # 功能：复用审计、用户查找、引用校验函数；语法：同上

DEFAULT_QUESTION = "批记录里的批号写错了，可以直接涂掉重写吗？"  # 功能：默认演示问题常量；语法：全大写约定为常量

SYSTEM_PROMPT = "你是药企GMP问答Agent。涉及SOP知识时必须调用search_sop，不得凭记忆回答。工具返回found=true后，只能依据document内容作答，并只输出JSON对象：{\"answer\":\"回答\",\"citations\":[{\"document_id\":\"实际文件编号\",\"version\":\"实际版本\"}]}，不要Markdown。不得把培训模拟文件称为真实生效SOP。"  # 功能：模型行为契约；逻辑：所有前端共用同一份规则


def build_tools():  # 功能：构造模型可见的工具声明列表；语法：def定义无参函数，return返回嵌套字典列表
    return [  # 功能：返回工具列表；语法：列表中每个元素是一个工具字典
        {  # 功能：单个工具声明；语法：字典字面量
            "type": "function",  # 功能：声明本地函数工具；语法：API固定字段
            "function": {  # 功能：函数描述；语法：嵌套字典
                "name": "search_sop",  # 功能：工具名称；逻辑：模型只知道这个名字，真正的执行函数在本地
                "description": "在当前用户有权限的培训模拟SOP中检索资料。用户询问受控文件、记录更正、文件版本或AI复核时必须调用。",  # 功能：告诉模型何时调用；逻辑：description是模型决策的唯一依据
                "parameters": {  # 功能：参数说明书；语法：JSON Schema字典
                    "type": "object",  # 功能：参数为对象；语法：Schema字段
                    "properties": {"query": {"type": "string", "description": "用于检索SOP的用户问题或关键词，不要包含用户角色或权限要求"}},  # 功能：唯一允许字段是query；逻辑：角色不在参数表里，模型无法提权
                    "required": ["query"],  # 功能：query必填；语法：字符串列表
                    "additionalProperties": False,  # 功能：禁止额外字段；逻辑：物理阻挡模型塞入role等字段
                },  # 语法：parameters结束
            },  # 语法：function结束
        },  # 语法：工具字典结束
    ]  # 语法：列表结束


def run_pipeline(user_id, question, mode="keyword"):  # 功能：执行完整Agent流程并把每阶段结果装进字典返回；语法：def定义函数，mode是检索模式默认参数；逻辑：返回数据而不是打印数据，任何前端（网页/API/命令行）都能复用
    result = {"user_id": user_id, "question": question, "retrieval_mode": mode}  # 功能：初始化结果容器并记录检索模式；语法：字典字面量；逻辑：前端需要知道分数含义
    current_user = find_user(user_id, load_users())  # 功能：查用户；语法：load_users()的返回值直接作为find_user的参数，叫嵌套调用；逻辑：角色只来自本地配置
    if current_user is None:  # 功能：拦截未知用户；语法：is None判断空值
        append_audit_log({"event_type": "agent_authorization", "operator_id": user_id, "question": question, "result": "denied", "reason": "unknown_user"})  # 功能：记录拒绝事件；语法：字典参数；逻辑：拦截也要留痕
        result["error"] = "未知培训用户，已拒绝访问。"  # 功能：写入错误信息；语法：字典[新键]=值；逻辑：前端看到error键就显示拦截样式
        return result  # 功能：提前返回；语法：return结束函数；逻辑：不调用模型，零Token消耗
    role = current_user["role"]  # 功能：取角色；语法：字典按键取值；逻辑：角色只来自本地配置，不接受外部传入
    result["user"] = current_user  # 功能：保存用户信息；语法：整个字典作为值
    tools = build_tools()  # 功能：构造工具声明；语法：函数调用
    messages = [  # 功能：初始对话历史；语法：列表含两个字典元素
        {"role": "system", "content": SYSTEM_PROMPT},  # 功能：系统规则；语法：字典引用常量
        {"role": "user", "content": question},  # 功能：用户问题；语法：同上
    ]  # 语法：消息列表结束
    try:  # 功能：捕获SystemExit；语法：try代码块；逻辑：call_deepseek用raise SystemExit报错，前端接住转为展示结果而不是崩溃
        first_status, first_response = call_deepseek(messages, tools)  # 功能：第一次请求模型；语法：元组解包接收状态和响应
    except SystemExit as exc:  # 功能：接住SystemExit；语法：except 异常类型 as 变量；逻辑：SystemExit不是普通Exception，要单独捕获
        result["error"] = f"模型请求失败：{exc}"  # 功能：记录失败原因；语法：f字符串嵌入异常对象
        return result  # 功能：提前返回
    result["first_status"] = first_status  # 功能：保存状态码；语法：字典加键
    assistant_message = first_response["choices"][0]["message"]  # 功能：取模型消息；语法：[]逐层取值
    tool_calls = assistant_message.get("tool_calls", [])  # 功能：取工具申请列表；语法：.get()缺字段给空列表；逻辑：模型输出不可信，永远兜底
    if len(tool_calls) != 1:  # 功能：要求恰好一次调用；语法：len()数长度，!=1拦截0个或多个
        append_audit_log({"event_type": "agent_error", "operator_id": user_id, "role": role, "question": question, "reason": "expected_one_tool_call", "tool_call_count": len(tool_calls)})  # 功能：记录异常；逻辑：异常事件进审计
        result["error"] = f"模型返回了 {len(tool_calls)} 个工具调用，本练习要求恰好 1 个。"  # 功能：错误信息；语法：f字符串
        return result  # 功能：停止
    tool_call = tool_calls[0]  # 功能：取唯一申请；语法：列表按位置取值
    if tool_call["function"]["name"] != "search_sop":  # 功能：白名单检查；语法：!=比较嵌套取值
        result["error"] = "模型请求了未授权工具，已拒绝执行。"  # 功能：错误信息；逻辑：执行权在本地
        return result  # 功能：停止
    try:  # 功能：捕获参数解析错误；语法：try
        arguments = json.loads(tool_call["function"]["arguments"])  # 功能：参数字符串转字典；语法：json.loads()；逻辑：arguments是字符串不是字典
    except json.JSONDecodeError:  # 功能：捕获非法JSON；语法：except指定异常类型
        result["error"] = "模型返回的检索参数不是合法 JSON，已拒绝执行。"  # 功能：错误信息
        return result  # 功能：停止
    if not isinstance(arguments, dict) or len(arguments) != 1 or not isinstance(arguments.get("query"), str):  # 功能：参数结构三连检；语法：isinstance查类型、len数字段数、or任一成立即拦截；逻辑：外部数据六问检查法
        result["error"] = "检索参数结构不符合约定，已拒绝执行。"  # 功能：错误信息
        return result  # 功能：停止
    result["tool_request"] = {"name": "search_sop", "arguments": arguments}  # 功能：保存模型申请；语法：嵌套字典；逻辑：前端展示“模型请求了什么”
    tool_result = execute_search_sop(arguments["query"], role, mode)  # 功能：本地真实执行检索；语法：query来自模型、role来自本地、mode来自调用方；逻辑：权限边界由代码隔离
    result["tool_result"] = tool_result  # 功能：保存工具结果；语法：整个字典作为值
    append_audit_log({"event_type": "tool_execution", "operator_id": user_id, "role": role, "tool_name": "search_sop", "query": arguments["query"], "found": tool_result["found"], "access": tool_result["access"], "retrieval_mode": tool_result.get("retrieval_mode")})  # 功能：记录执行事件含模式；语法：字典参数；逻辑：工具执行是审计核心事件
    messages.append(assistant_message)  # 功能：把模型工具申请加入历史；语法：append()；逻辑：第二次请求需要完整上下文
    messages.append({"role": "tool", "tool_call_id": tool_call["id"], "content": json.dumps(tool_result, ensure_ascii=False)})  # 功能：按调用ID回传结果；语法：dumps()转字符串；逻辑：结果按号归档
    if not tool_result["found"]:  # 功能：判断无权限或无资料；语法：字典键取布尔值，not取反；逻辑：模型手里没有合法资料，第二次调用只会逼它编造
        result["stopped_reason"] = tool_result["message"]  # 功能：保存停止原因；语法：字典键取值
        return result  # 功能：提前返回；逻辑：拒答即省钱也防编造
    try:  # 功能：捕获第二次请求错误；语法：try
        second_status, second_response = call_deepseek(messages, tools, response_json=True, tool_choice="none")  # 功能：第二次请求；语法：关键字参数覆盖默认值；逻辑：禁工具防循环，强制JSON输出
    except SystemExit as exc:  # 功能：接住错误；语法：except...as
        result["error"] = f"第二次模型请求失败：{exc}"  # 功能：错误信息
        return result  # 功能：停止
    result["second_status"] = second_status  # 功能：保存状态码
    raw_content = second_response["choices"][0]["message"].get("content")  # 功能：取最终JSON文本；语法：[]+.get()组合；逻辑：模型可能不给content
    result["raw_content"] = raw_content  # 功能：保存原始输出；逻辑：校验失败时前端展示调试
    parse_error = ""  # 功能：初始化解析错误；语法：空字符串在条件判断中是假值
    try:  # 功能：解析模型输出；语法：try
        model_output = json.loads(raw_content)  # 功能：JSON文本转对象；语法：loads()
    except (json.JSONDecodeError, TypeError):  # 功能：捕获格式错误和空值；语法：异常类型元组
        model_output = {}  # 功能：兜底空字典；逻辑：异常转化为结果
        parse_error = "模型正文不是合法 JSON"  # 功能：记录具体原因
    if not isinstance(model_output, dict):  # 功能：检查是否为对象；语法：isinstance
        model_output = {}  # 功能：兜底
        parse_error = "模型正文不是 JSON 对象"  # 功能：记录原因
    citation_result = validate_citation(model_output, tool_result["document"])  # 功能：本地复核引用；语法：复用sop_rag的函数；逻辑：字段齐不齐、类型对不对、值和实际来源一致吗
    if parse_error:  # 功能：解析错误优先；语法：非空字符串为真；逻辑：最早的失败点最能反映根因
        citation_result = {"passed": False, "reason": parse_error}  # 功能：用具体原因覆盖；语法：字典赋值
    result["citation_result"] = citation_result  # 功能：保存校验结果
    answer = model_output.get("answer", "")  # 功能：取回答；语法：.get()缺字段给空字符串
    if not isinstance(answer, str):  # 功能：类型检查；语法：isinstance
        answer = ""  # 功能：异常类型按无效处理
    result["answer"] = answer  # 功能：保存最终回答
    first_usage = first_response.get("usage", {})  # 功能：取第一次用量；语法：.get()兜底空字典
    second_usage = second_response.get("usage", {})  # 功能：取第二次用量
    result["total_tokens"] = first_usage.get("total_tokens", 0) + second_usage.get("total_tokens", 0)  # 功能：累加总Token；语法：.get()给数字0保证能相加
    append_audit_log({"event_type": "agent_generation", "operator_id": user_id, "role": role, "question": question, "document_id": tool_result["document"]["document_id"], "version": tool_result["document"]["version"], "citation_check_passed": citation_result["passed"], "answer": answer, "total_tokens": result["total_tokens"]})  # 功能：记录生成事件；语法：字典参数；逻辑：回答、来源、校验结果、成本全部留痕
    return result  # 功能：返回完整结果；语法：return；逻辑：前端拿到这一个字典就能渲染全部阶段
