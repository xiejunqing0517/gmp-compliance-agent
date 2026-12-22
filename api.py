from fastapi import FastAPI  # 功能：导入FastAPI框架类；语法：from 包 import 类；逻辑：这是创建Web服务的入口
from pydantic import BaseModel  # 功能：导入数据模型基类；语法：BaseModel是所有请求模型的父类；逻辑：FastAPI靠它自动校验请求数据并生成文档

from agent_pipeline import run_pipeline  # 功能：导入共享业务层的完整流水线；语法：from 模块 import 函数；逻辑：/ask接口和网页界面跑同一条流水线，行为必然一致
from gmp_agent import execute_search_sop  # 功能：复用已验证的带权限检索工具；语法：from 模块 import 函数；逻辑：业务逻辑零改动，只换“入口”
from sop_rag import append_audit_log, find_user, load_users  # 功能：复用审计和用户查找函数；语法：同上；逻辑：服务化后审计链一条不断


class SearchRequest(BaseModel):  # 功能：定义检索接口的请求数据模型；语法：class定义类，继承BaseModel；逻辑：这就是“申请单模板”，FastAPI拿它自动检查每个字段
    user_id: str  # 功能：声明用户ID字段必须是字符串；语法：字段名: 类型，这是Python类型标注；逻辑：类型不对框架自动拒绝，不用再手写isinstance
    question: str  # 功能：声明问题字段必须是字符串；语法：同上
    mode: str = "keyword"  # 功能：声明检索模式，默认关键词；语法：带默认值的字段，调用方可以不传；逻辑：可选参数用默认值兜底，和函数默认参数一个道理


class AskRequest(BaseModel):  # 功能：定义问答接口的请求数据模型；语法：同样继承BaseModel；逻辑：/ask是完整Agent流水线，字段和/search一样，但语义是“提问”不是“检索”
    user_id: str  # 功能：声明用户ID字段；语法：类型标注
    question: str  # 功能：声明问题字段；语法：同上
    mode: str = "keyword"  # 功能：声明检索模式，默认关键词；语法：带默认值的字段


app = FastAPI(  # 功能：创建应用实例；语法：FastAPI(...)创建对象，括号里是元信息
    title="GMP 合规问答 Agent API",  # 功能：接口文档的标题；逻辑：面试官打开/docs第一眼看到的就是它
    description="面向药企受控文档场景的问答Agent服务：权限前置过滤、引用本地复核、追加式审计追踪。知识库为培训模拟文件。",  # 功能：接口文档的描述
    version="0.2.0",  # 功能：服务版本号；逻辑：新增/ask接口是一次功能升级，版本号从0.1.0升到0.2.0，工程上叫语义化版本
)


@app.get("/health")  # 功能：声明GET接口/health；语法：@装饰器，把下面的函数“注册”成接口，get表示HTTP的GET方法
def health_check():  # 功能：健康检查接口；语法：普通函数定义；逻辑：部署后监控系统会定时调它确认服务活着
    return {"status": "ok", "service": "gmp-agent", "version": "0.2.0"}  # 功能：返回状态字典；语法：函数返回字典，框架自动转成JSON响应；逻辑：健康检查返回的版本号和app元信息保持一致，排查部署问题时一眼能看出跑的是哪版


@app.post("/search")  # 功能：声明POST接口/search；语法：@app.post(路径)，POST表示客户端要提交数据
def search_sop_endpoint(request: SearchRequest):  # 功能：检索接口；语法：参数类型标注为SearchRequest，框架自动从请求体解析并按模型校验
    current_user = find_user(request.user_id, load_users())  # 功能：查用户；语法：request.user_id用点号读模型字段；逻辑：角色依旧只来自本地配置，不接受请求里自封的角色
    if current_user is None:  # 功能：拦截未知用户；语法：is None判断
        append_audit_log({"event_type": "api_authorization", "operator_id": request.user_id, "question": request.question, "result": "denied", "reason": "unknown_user"})  # 功能：记录拒绝事件；语法：字典参数；逻辑：接口被陌生人调用也要留痕，event_type加api前缀区分来源
        return {"found": False, "access": "denied", "message": "未知用户，已拒绝访问"}  # 功能：返回结构化拒绝；语法：字典；逻辑：外部调用者拿到的是明确结果，不是异常页面
    tool_result = execute_search_sop(request.question, current_user["role"], request.mode)  # 功能：执行带权限的检索；语法：role来自本地查询结果，mode来自请求；逻辑：权限边界和命令行版完全一致
    append_audit_log({"event_type": "api_tool_execution", "operator_id": request.user_id, "role": current_user["role"], "tool_name": "search_sop", "query": request.question, "found": tool_result["found"], "access": tool_result["access"], "retrieval_mode": request.mode})  # 功能：记录检索事件；语法：字典参数；逻辑：服务化后审计责任跟着接口走，不是跟着界面走
    return tool_result  # 功能：返回检索结果；语法：直接返回字典；逻辑：found/access/document的结构和原有工具完全一致，调用方好对接


@app.post("/ask")  # 功能：声明POST接口/ask；语法：@app.post(路径)；逻辑：这是完整Agent问答接口，/search只检索，/ask跑完“申请工具→本地执行→复核→生成回答”全链路
def ask_endpoint(request: AskRequest):  # 功能：问答接口；语法：参数按AskRequest模型自动解析校验
    return run_pipeline(request.user_id, request.question, request.mode)  # 功能：直接调用共享流水线并返回结果字典；语法：一行调用；逻辑：业务逻辑在agent_pipeline.py里只有一份，这里只做“收发”，内部异常已转成error字段，接口永不返回500堆栈
