import json  # 导入 json 模块，用于构造请求数据、解析模型响应并保存原始结果
import os  # 导入 os 模块，用于从环境变量中安全读取 DeepSeek API Key
from urllib.error import HTTPError, URLError  # 导入网络异常类型，分别处理 HTTP 错误和网络连接错误
from urllib.request import Request, urlopen  # 导入请求构造器和发送工具，使用 Python 标准库即可调用 API

api_key = os.getenv("DEEPSEEK_API_KEY")  # 从当前终端的环境变量读取 DeepSeek 密钥，避免把密钥写死在代码中
if not api_key:  # 检查当前终端是否已经配置 DeepSeek 开放平台密钥
    raise SystemExit("未检测到 DEEPSEEK_API_KEY，请先在当前 Git Bash 中配置 DeepSeek API Key。")  # 缺少密钥时给出明确提示并停止，避免发送无效请求

api_url = "https://api.deepseek.com/chat/completions"  # 设置 DeepSeek 官方对话补全接口地址
request_data = {  # 创建请求字典，按照 DeepSeek 的 OpenAI 兼容格式描述模型和对话内容
    "model": "deepseek-flash",  # 指定 DeepSeek 官方当前提供的 Flash 模型，适合这个低成本入门练习
    "messages": [  # 创建消息列表，把系统要求和用户问题按顺序传给模型
        {"role": "system", "content": "你是药企 AI 应用学习助手，请用简体中文准确简洁地回答。GMP 问题只讲通用工程原则，不要把回答表述为正式合规结论。"},  # 通过 system 消息限定助手角色、语言和回答边界
        {"role": "user", "content": "用三点解释为什么药企 AI 系统需要审计追踪，每点不超过 40 字。"},  # 通过 user 消息提交本次具体问题
    ],  # 消息列表定义结束
    "thinking": {"type": "disabled"},  # 对这个简单任务关闭思考模式，减少等待时间和不必要的输出 Token
    "max_tokens": 512,  # 使用 DeepSeek 支持的 max_tokens 参数限制本次最多生成的 Token 数量
    "stream": False,  # 使用非流式响应，等待完整回答后一次性解析，便于先掌握基础流程
}  # 请求字典定义结束
request_body = json.dumps(request_data, ensure_ascii=False).encode("utf-8")  # 把请求字典转换成 JSON 文本，再编码成网络请求所需的字节
headers = {  # 创建请求头，告诉 DeepSeek 调用者身份以及请求体格式
    "Authorization": f"Bearer {api_key}",  # 按 Bearer 方式携带 API Key，程序不会把密钥打印到屏幕或写入响应文件
    "Content-Type": "application/json",  # 告诉服务器请求体是 JSON 格式
}  # 请求头字典定义结束
request = Request(api_url, data=request_body, headers=headers, method="POST")  # 构造 POST 请求，把接口地址、请求体和请求头组合起来

try:  # 开始捕获网络请求中可能出现的错误，避免直接显示难以理解的堆栈
    with urlopen(request, timeout=90) as response:  # 发送 POST 请求并读取响应，最多等待 90 秒，用完后自动关闭连接
        status_code = response.status  # 读取 HTTP 状态码，正常成功时通常为 200
        response_text = response.read().decode("utf-8")  # 读取响应字节并解码成 JSON 文本
except HTTPError as error:  # 捕获服务器返回的 HTTP 错误，例如密钥无效、余额不足或请求格式错误
    error_body = error.read().decode("utf-8", errors="replace")  # 读取服务器返回的错误详情，无法解码的字符用替代符处理
    raise SystemExit(f"DeepSeek API 请求失败：HTTP {error.code}\n{error_body}")  # 显示状态码和服务器错误详情，方便定位问题
except URLError as error:  # 捕获无法连接服务器、网络超时等底层网络错误
    raise SystemExit(f"网络连接失败：{error.reason}")  # 显示网络失败原因并停止程序

response_data = json.loads(response_text)  # 把 DeepSeek 返回的 JSON 文本解析成 Python 字典
with open("deepseek_response.json", "w", encoding="utf-8") as response_file:  # 以覆盖写入方式打开文件，保存本次完整响应快照
    json.dump(response_data, response_file, ensure_ascii=False, indent=2)  # 保存完整响应，便于调试答案字段和 Token 用量

answer = response_data["choices"][0]["message"]["content"]  # 依次读取候选答案列表、第一条答案、消息对象和最终正文
usage = response_data.get("usage", {})  # 读取 Token 用量字典，如果响应没有该字段就使用空字典避免报错
print(f"HTTP 状态码：{status_code}")  # 显示本次 API 请求状态码
print(f"模型回答：\n{answer}")  # 单独显示模型最终正文，换行让内容更容易阅读
print(f"输入 Token：{usage.get('prompt_tokens', '未返回')}")  # 显示输入消息消耗的 Token 数量
print(f"输出 Token：{usage.get('completion_tokens', '未返回')}")  # 显示模型生成内容消耗的 Token 数量
print(f"总 Token：{usage.get('total_tokens', '未返回')}")  # 显示本次请求输入与输出的总 Token 数量
print("完整响应已保存到 deepseek_response.json")  # 提示用户完整响应文件已经生成
