import json  # 导入 json 模块，用于解析工具参数、构造 API 请求并保存执行结果
import os  # 导入 os 模块，用于从环境变量读取 DeepSeek API Key
from urllib.error import HTTPError, URLError  # 导入网络异常类型，分别处理服务器错误和连接错误
from urllib.request import Request, urlopen  # 导入 Python 标准库中的请求构造器和发送工具


def validate_batch_no(batch_no):  # 定义本地批号格式校验工具，接收模型提供的批号字符串
    batch_no = batch_no.strip()  # 去掉批号首尾空格，避免无意义空格影响格式判断
    if batch_no == "":  # 检查批号是否为空
        return {"valid": False, "batch_no": batch_no, "message": "批号不能为空"}  # 返回结构化失败结果，供模型读取
    if len(batch_no) != 10:  # 检查批号总长度是否不是 10 位
        return {"valid": False, "batch_no": batch_no, "message": "批号必须是10位"}  # 返回长度错误，不继续读取后续位置
    if not batch_no[0:8].isdigit():  # 检查前 8 位是否不全是数字
        return {"valid": False, "batch_no": batch_no, "message": "前8位必须是数字"}  # 返回日期部分的格式错误
    if batch_no[8] != "-":  # 检查第 9 位是否不是短横线
        return {"valid": False, "batch_no": batch_no, "message": "第9位必须是短横线"}  # 返回分隔符错误
    if not batch_no[9].isalpha():  # 检查第 10 位是否不是字母
        return {"valid": False, "batch_no": batch_no, "message": "第10位必须是字母"}  # 返回末位格式错误
    return {"valid": True, "batch_no": batch_no, "message": "批号格式校验通过"}  # 所有规则通过时返回结构化成功结果


def call_deepseek(messages, tools):  # 定义 DeepSeek 请求函数，接收对话历史和可用工具列表
    api_key = os.getenv("DEEPSEEK_API_KEY")  # 从当前终端环境变量读取新创建的 DeepSeek API Key
    if not api_key:  # 检查环境变量中是否存在密钥
        raise SystemExit("未检测到 DEEPSEEK_API_KEY，请先配置新的 DeepSeek API Key。")  # 没有密钥时停止，避免发送无效请求
    request_data = {  # 创建 OpenAI 兼容格式的 DeepSeek 请求体
        "model": "deepseek-flash",  # 使用支持工具调用的 deepseek-flash 模型
        "messages": messages,  # 传入完整对话历史，包括工具调用消息和工具执行结果
        "tools": tools,  # 向模型声明本轮允许它请求调用的工具
        "tool_choice": "auto",  # 允许模型根据用户任务自主决定是否请求调用工具
        "thinking": {"type": "disabled"},  # 本练习使用非思考模式，先专注理解工具调用闭环
        "max_tokens": 512,  # 限制每次请求最多生成的 Token 数量
        "stream": False,  # 使用非流式响应，方便一次性解析完整工具调用
    }  # 请求体定义结束
    request_body = json.dumps(request_data, ensure_ascii=False).encode("utf-8")  # 将请求字典转换为 UTF-8 编码的 JSON 字节
    headers = {  # 创建身份验证和数据格式请求头
        "Authorization": f"Bearer {api_key}",  # 使用 Bearer 方案携带密钥，但不打印或保存密钥
        "Content-Type": "application/json",  # 声明请求体采用 JSON 格式
    }  # 请求头定义结束
    request = Request("https://api.deepseek.com/chat/completions", data=request_body, headers=headers, method="POST")  # 构造发往 DeepSeek 的 POST 请求
    try:  # 捕获网络请求中的服务器错误和连接错误
        with urlopen(request, timeout=90) as response:  # 发送请求，最多等待 90 秒，并在读取后自动关闭连接
            status_code = response.status  # 读取本次请求的 HTTP 状态码
            response_text = response.read().decode("utf-8")  # 读取响应字节并解码为 JSON 文本
    except HTTPError as error:  # 捕获密钥、余额、参数等导致的 HTTP 错误
        error_body = error.read().decode("utf-8", errors="replace")  # 读取服务器返回的具体错误详情
        raise SystemExit(f"DeepSeek API 请求失败：HTTP {error.code}\n{error_body}")  # 显示状态码和错误详情后停止
    except URLError as error:  # 捕获无法连接或访问超时等网络错误
        raise SystemExit(f"网络连接失败：{error.reason}")  # 显示网络错误原因后停止
    response_data = json.loads(response_text)  # 把响应 JSON 文本解析成 Python 字典
    return status_code, response_data  # 同时返回 HTTP 状态码和响应字典，供主流程继续使用


def run_agent():  # 定义 Agent 主流程，串起模型、工具执行和最终回答
    tools = [  # 创建工具声明列表，向模型描述工具用途和参数格式
        {  # 开始定义一个函数工具
            "type": "function",  # 声明这是由本地程序执行的函数工具
            "function": {  # 开始描述函数名称、用途和参数结构
                "name": "validate_batch_no",  # 工具名称必须与本地允许调用的函数名称对应
                "description": "校验药品批号格式。当用户要求检查批号时必须调用，不得凭猜测给出校验结果。",  # 告诉模型何时应该使用这个工具
                "parameters": {  # 使用 JSON Schema 描述工具能够接收的参数
                    "type": "object",  # 声明参数整体是一个 JSON 对象
                    "properties": {  # 定义对象中允许出现的字段
                        "batch_no": {"type": "string", "description": "待校验的完整药品批号，例如 20261203-B"},  # 定义批号字段的类型和示例
                    },  # 参数字段定义结束
                    "required": ["batch_no"],  # 声明 batch_no 是必填参数
                    "additionalProperties": False,  # 禁止模型额外添加未声明的参数
                },  # 参数结构定义结束
            },  # 函数描述定义结束
        },  # 单个工具定义结束
    ]  # 工具声明列表定义结束
    messages = [  # 创建初始对话历史，包含系统规则和本次用户任务
        {"role": "system", "content": "你是药企 AI 助手。涉及批号校验时必须使用工具，并根据工具返回的真实结果回答，不得编造。回答使用简体中文。"},  # 规定工具使用要求和回答语言
        {"role": "user", "content": "请校验药品批号 20261203-B，并告诉我校验结果。"},  # 提交一个明确需要调用批号工具的任务
    ]  # 初始对话历史定义结束

    first_status, first_response = call_deepseek(messages, tools)  # 第一次请求模型，让它决定是否生成工具调用
    assistant_message = first_response["choices"][0]["message"]  # 取出模型返回的 assistant 消息，其中可能包含 tool_calls
    tool_calls = assistant_message.get("tool_calls", [])  # 读取工具调用列表，没有调用时得到空列表
    if not tool_calls:  # 检查模型是否没有按任务要求请求工具
        raise SystemExit(f"模型本次没有调用工具，原始回答：{assistant_message.get('content', '')}")  # 显示原始回答并停止，避免假装工具已经执行

    messages.append(assistant_message)  # 把包含 tool_calls 的完整 assistant 消息加入历史，供第二次请求使用
    executed_tools = []  # 创建列表，保存本次实际执行的工具、参数和结果
    for tool_call in tool_calls:  # 逐项处理模型提出的工具调用请求
        tool_name = tool_call["function"]["name"]  # 读取模型希望调用的工具名称
        if tool_name != "validate_batch_no":  # 使用允许名单拦截任何未授权的工具名称
            raise SystemExit(f"拒绝执行未授权工具：{tool_name}")  # 未知名称直接拒绝，不动态执行模型提供的代码
        try:  # 捕获模型生成无效 JSON 参数的情况
            arguments = json.loads(tool_call["function"]["arguments"])  # 把工具参数字符串解析成 Python 字典
        except json.JSONDecodeError:  # 捕获 JSON 格式错误
            raise SystemExit("模型返回的工具参数不是合法 JSON，已拒绝执行。")  # 参数无效时停止，不把异常数据交给本地函数
        if not isinstance(arguments, dict):  # 检查解析结果是否为字典对象
            raise SystemExit("工具参数必须是 JSON 对象，已拒绝执行。")  # 非对象参数直接拒绝
        if len(arguments) != 1 or "batch_no" not in arguments or not isinstance(arguments.get("batch_no"), str):  # 检查只能包含一个必填批号参数且值必须是字符串
            raise SystemExit("工具参数缺少合法 batch_no 或包含额外字段，已拒绝执行。")  # 参数结构不符合约定时停止
        tool_result = validate_batch_no(arguments["batch_no"])  # 参数验证通过后，由本地 Python 真正执行批号校验函数
        messages.append({"role": "tool", "tool_call_id": tool_call["id"], "content": json.dumps(tool_result, ensure_ascii=False)})  # 将工具结果按对应调用 ID 加入对话历史
        executed_tools.append({"name": tool_name, "arguments": arguments, "result": tool_result})  # 保存实际工具执行记录，便于调试和查看
        print(f"模型请求工具：{tool_name}")  # 显示模型选择的工具名称
        print(f"工具参数：{arguments}")  # 显示经过本地校验的工具参数
        print(f"本地执行结果：{tool_result}")  # 显示本地函数返回的真实结果

    second_status, second_response = call_deepseek(messages, tools)  # 第二次请求模型，把工具结果交给它生成自然语言回答
    with open("deepseek_agent_response.json", "w", encoding="utf-8") as response_file:  # 打开文件，准备保存完整 Agent 调试记录
        json.dump({"first_response": first_response, "executed_tools": executed_tools, "second_response": second_response}, response_file, ensure_ascii=False, indent=2)  # 保存两次模型响应和本地工具执行结果
    final_answer = second_response["choices"][0]["message"].get("content")  # 读取第二次响应中的最终回答正文
    if not final_answer:  # 检查模型是否因再次调用工具等原因没有给出正文
        raise SystemExit("第二次请求没有返回最终正文，请查看 deepseek_agent_response.json。")  # 原始响应已保存，没有正文时提示排查
    total_tokens = first_response.get("usage", {}).get("total_tokens", 0) + second_response.get("usage", {}).get("total_tokens", 0)  # 累加两次模型请求的 Token 总用量
    print(f"第一次 HTTP 状态码：{first_status}")  # 显示工具调用请求的状态码
    print(f"第二次 HTTP 状态码：{second_status}")  # 显示最终回答请求的状态码
    print(f"模型最终回答：\n{final_answer}")  # 显示模型根据真实工具结果生成的最终答案
    print(f"两次请求总 Token：{total_tokens}")  # 显示完整 Agent 流程的 Token 总消耗
    print("完整过程已保存到 deepseek_agent_response.json")  # 提示用户调试文件已生成


if __name__ == "__main__":  # 只有直接运行本文件时才启动 Agent，导入本文件时仍可单独复用校验函数
    run_agent()  # 启动完整的 Function Calling 流程
