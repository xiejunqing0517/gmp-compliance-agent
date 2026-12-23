import hashlib  # 导入 hashlib 模块，用于计算审计日志条目的 SHA-256 防篡改指纹
import json  # 导入 json 模块，用于读取 SOP 知识库、解析结构化回答并保存审计记录
import os  # 导入 os 模块，用于从环境变量读取新的 DeepSeek API Key
import sqlite3  # 导入 sqlite3 模块，Python自带的嵌入式数据库，用于建立审计日志的查询索引
from datetime import datetime  # 导入 datetime 类，用于给每条审计记录添加带时区偏移的时间
from urllib.error import HTTPError, URLError  # 导入网络异常类型，分别处理服务器错误和连接错误
from urllib.request import Request, urlopen  # 导入 Python 标准库中的请求构造器和发送工具


DATA_DB_FILE = "gmp_data.db"  # 功能：业务数据SQLite库文件；逻辑：JSON文件降级为首次启动的“种子数据”，数据库成为运行时存储——查询、扩展、权限管理都走数据库，像从纸质台账升级到电子台账


def seed_data_db(connection):  # 功能：建表并在空库时从JSON种子导入数据；语法：接收sqlite3连接；逻辑：IF NOT EXISTS+空表判断，重复调用绝对安全，克隆项目的人首次运行自动完成初始化
    connection.execute("""CREATE TABLE IF NOT EXISTS documents (
        document_id TEXT PRIMARY KEY,
        version TEXT,
        title TEXT,
        status TEXT,
        allowed_roles TEXT,
        keywords TEXT,
        content TEXT
    )""")  # 功能：文件表；语法：SQL建表，document_id为主键；逻辑：allowed_roles和keywords是列表，以JSON文本形式存储，读出时还原
    connection.execute("""CREATE TABLE IF NOT EXISTS users (
        user_id TEXT PRIMARY KEY,
        display_name TEXT,
        role TEXT
    )""")  # 功能：用户表；语法：同上；逻辑：角色配置的增删改将来直接操作这张表，不用再编辑JSON
    document_count = connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0]  # 功能：查文件表行数；语法：fetchone()取一行，[0]取第一列；逻辑：空表才导入，防止重复播种
    if document_count == 0:  # 功能：空库判断；语法：==比较
        with open("sop_knowledge.json", "r", encoding="utf-8") as knowledge_file:  # 功能：读取JSON种子；语法：with...as
            seed_documents = json.load(knowledge_file)["documents"]  # 功能：取文件列表；语法：json.load()后按键取值
        for document in seed_documents:  # 功能：逐篇入库；语法：for遍历
            connection.execute(  # 功能：插入一行；语法：问号占位符防注入
                "INSERT INTO documents (document_id, version, title, status, allowed_roles, keywords, content) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (document["document_id"], document["version"], document["title"], document["status"], json.dumps(document["allowed_roles"], ensure_ascii=False), json.dumps(document["keywords"], ensure_ascii=False), document["content"]),
            )  # 逻辑：列表字段序列化成JSON文本存库，读取时再反序列化，数据库不理解“列表”这种Python类型
    user_count = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]  # 功能：查用户表行数；语法：同上
    if user_count == 0:  # 功能：空库判断
        with open("access_control.json", "r", encoding="utf-8") as access_file:  # 功能：读取用户种子
            seed_users = json.load(access_file)["users"]  # 功能：取用户列表
        for user in seed_users:  # 功能：逐人入库
            connection.execute("INSERT INTO users (user_id, display_name, role) VALUES (?, ?, ?)", (user["user_id"], user["display_name"], user["role"]))  # 语法：占位符传参
    connection.commit()  # 功能：提交；语法：commit()；逻辑：不提交的写入连接关闭时回滚


def load_documents():  # 定义知识库读取函数，负责从数据库加载模拟 SOP 记录；签名和返回值结构不变，所有调用方零改动
    connection = sqlite3.connect(DATA_DB_FILE)  # 功能：连接数据库；语法：sqlite3.connect()
    try:  # 功能：确保关闭；语法：try...finally
        seed_data_db(connection)  # 功能：确保表和数据就绪；语法：函数调用；逻辑：幂等设计，每次读取前自检，空库自动播种
        rows = connection.execute("SELECT document_id, version, title, status, allowed_roles, keywords, content FROM documents").fetchall()  # 功能：查全部文件；语法：SELECT列名，fetchall()返回行列表，每行是元组
        return [  # 功能：还原成原来的字典列表结构；语法：列表推导式逐行转字典
            {"document_id": row[0], "version": row[1], "title": row[2], "status": row[3], "allowed_roles": json.loads(row[4]), "keywords": json.loads(row[5]), "content": row[6]}  # 逻辑：JSON文本列读出来要loads()还原成列表，调用方拿到的和原来一模一样
            for row in rows
        ]
    finally:  # 功能：收尾；语法：finally
        connection.close()  # 功能：关闭连接；语法：close()


def load_users():  # 定义培训用户读取函数，从数据库加载模拟用户和角色；签名和返回值结构不变
    connection = sqlite3.connect(DATA_DB_FILE)  # 功能：连接数据库；语法：同上
    try:  # 功能：确保关闭
        seed_data_db(connection)  # 功能：确保表和数据就绪；语法：函数调用
        rows = connection.execute("SELECT user_id, display_name, role FROM users").fetchall()  # 功能：查全部用户；语法：同上
        return [{"user_id": row[0], "display_name": row[1], "role": row[2]} for row in rows]  # 功能：还原字典列表；语法：列表推导式
    finally:  # 功能：收尾
        connection.close()  # 功能：关闭连接


def find_user(user_id, users):  # 定义用户查找函数，根据输入的培训用户 ID 找到对应用户记录
    for user in users:  # 逐个检查培训用户配置
        if user["user_id"] == user_id:  # 比较当前配置的用户 ID 与输入值
            return user  # 找到后返回包含显示名称和角色的完整用户字典
    return None  # 没有找到时返回 None，主流程将拒绝继续执行


def filter_authorized_documents(documents, role):  # 定义权限前置过滤函数，只保留当前角色可访问的文件
    authorized_documents = []  # 创建空列表，集中保存通过角色检查的文件
    for document in documents:  # 逐篇检查知识库文件的访问角色范围
        if role in document.get("allowed_roles", []):  # 当前角色在允许列表中才保留，缺少权限字段时默认拒绝
            authorized_documents.append(document)  # 把有权限的文件加入本地候选范围
    return authorized_documents  # 返回受限候选集，后续关键词检索只能在这个范围内进行


def retrieve_best_document(question, documents):  # 定义检索函数，根据用户问题寻找关键词匹配最多的一篇文件
    best_document = None  # 初始没有选中任何文件，用于处理完全没有匹配的情况
    highest_score = 0  # 初始最高分为 0，只有真正命中关键词的文件才会被选中
    for document in documents:  # 逐篇检查知识库中的模拟 SOP
        score = 0  # 每检查一篇新文件时，把该文件的相关度得分重置为 0
        for keyword in document["keywords"]:  # 逐个读取当前文件预设的检索关键词
            if keyword in question:  # 判断当前关键词是否出现在用户问题中
                score += 1  # 每命中一个关键词就把当前文件得分加 1
        if score > highest_score:  # 只有当前文件得分超过此前最高分时才更新选择
            best_document = document  # 保存当前最相关的完整文件记录
            highest_score = score  # 更新最高分，供后续文件继续比较
    return best_document, highest_score  # 返回最佳文件及其得分，没有匹配时文件为 None、得分为 0


AUDIT_LOG_FILE = "sop_rag_audit.jsonl"  # 功能：审计日志文件路径常量；语法：全大写约定为常量；逻辑：写入和校验要用同一个文件名，抽成常量防止两处写错对不上

AUDIT_DB_FILE = "audit_query.db"  # 功能：审计查询索引的SQLite数据库文件；逻辑：JSONL是原始凭证，这个库是派生查询索引，像“原始批记录”和“检索台账”的关系，台账丢了可凭凭证重建


def init_audit_db(connection):  # 功能：确保审计索引表存在；语法：接收sqlite3连接对象；逻辑：建表语句用IF NOT EXISTS，重复执行安全，像设备点检表“有就跳过，没有就建”
    connection.execute("""CREATE TABLE IF NOT EXISTS audit_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT,
        event_type TEXT,
        operator_id TEXT,
        role TEXT,
        payload TEXT,
        previous_hash TEXT,
        entry_hash TEXT
    )""")  # 功能：定义索引表结构；语法：SQL建表语句，每列指定类型；逻辑：高频查询字段（时间/事件类型/操作人/角色）独立成列可快速筛选，完整事件原文放payload列备查，指纹两列用于和原始凭证交叉核对
    connection.commit()  # 功能：提交建表；语法：commit()；逻辑：SQLite的DDL也要提交才生效


def index_audit_record(log_record):  # 功能：把一条审计记录同步进查询索引库；语法：接收已含时间和指纹的完整记录字典；逻辑：这是“双写”的索引侧，凭证侧（JSONL）先写，索引侧后写
    connection = sqlite3.connect(AUDIT_DB_FILE)  # 功能：连接数据库文件；语法：sqlite3.connect(路径)，文件不存在会自动创建；逻辑：嵌入式库没有服务器进程，一个文件就是一个库
    try:  # 功能：确保关闭连接；语法：try...finally；逻辑：索引写入失败（比如文件被占用）不应让审计主流程崩溃
        init_audit_db(connection)  # 功能：确保表存在；语法：函数调用
        connection.execute(  # 功能：插入一条索引记录；语法：execute(SQL, 参数元组)，问号是占位符，值按位置填入；逻辑：占位符写法让数据库自己处理转义，防SQL注入——用户输入绝不拼进SQL字符串，这是数据库安全的铁律
            "INSERT INTO audit_events (timestamp, event_type, operator_id, role, payload, previous_hash, entry_hash) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (log_record.get("timestamp"), log_record.get("event_type"), log_record.get("operator_id"), log_record.get("role"), json.dumps(log_record, ensure_ascii=False), log_record.get("previous_hash"), log_record.get("entry_hash")),
        )  # 逻辑：.get()对缺字段给None，审计事件类型多样，字段不齐是常态，完整数据反正都在payload列里
        connection.commit()  # 功能：提交事务；语法：commit()；逻辑：不提交的写入在连接关闭时会被回滚，像没签字的批记录不算数
    finally:  # 功能：无论成败都执行；语法：finally块
        connection.close()  # 功能：关闭连接；语法：close()；逻辑：连接不关闭会占用文件锁，Windows上尤其明显


def compute_entry_hash(record):  # 功能：计算单条日志的内容指纹；语法：接收字典返回十六进制字符串；逻辑：指纹只覆盖内容字段，不含指纹本身，像骑缝章只盖内容不盖章本身
    canonical_text = json.dumps(record, ensure_ascii=False, sort_keys=True)  # 功能：把字典转成规范化文本；语法：sort_keys=True让键按字典序排列；逻辑：同样的内容必须算出同样的指纹，键顺序不能影响结果——规范化是哈希可比性的前提
    return hashlib.sha256(canonical_text.encode("utf-8")).hexdigest()  # 功能：算SHA-256并转十六进制字符串；语法：hashlib.sha256(字节).hexdigest()


def read_last_audit_hash():  # 功能：读取日志文件里最后一条带指纹记录的entry_hash；语法：无参函数，返回字符串或None；逻辑：新日志要链在上一条带指纹的记录后面
    if not os.path.exists(AUDIT_LOG_FILE):  # 功能：文件不存在即没有历史；语法：os.path.exists()
        return None  # 功能：返回空标记；语法：None
    with open(AUDIT_LOG_FILE, "r", encoding="utf-8") as audit_file:  # 功能：只读打开；语法：with...as
        lines = audit_file.readlines()  # 功能：读全部行；语法：readlines()；逻辑：教学规模文件小，生产环境应用“从文件末尾倒读”的写法避免加载全文件
    for line in reversed(lines):  # 功能：从最后一行往前找；语法：reversed()反转序列；逻辑：历史遗留记录没有指纹，跳过它们找最近的“链上”记录
        try:  # 功能：防御性解析；语法：try
            record = json.loads(line)  # 功能：解析一行；语法：json.loads()
        except json.JSONDecodeError:  # 功能：跳过坏行；语法：except指定类型
            continue  # 语法：continue
        if "entry_hash" in record:  # 功能：找到链上最后一条；语法：in检查键
            return record["entry_hash"]  # 功能：返回其指纹；语法：return
    return None  # 功能：全是遗留记录时返回空；逻辑：链从“法规生效日”起算


def append_audit_log(record):  # 定义审计日志函数，接收一个结构化事件字典
    log_record = record.copy()  # 复制事件字典，避免函数添加时间时修改调用者的原始数据
    log_record["timestamp"] = datetime.now().astimezone().isoformat(timespec="seconds")  # 添加带本地时区偏移的 ISO 格式时间，精确到秒
    previous_hash = read_last_audit_hash()  # 功能：取上一条链上记录的指纹；语法：函数调用；逻辑：新记录必须声明“我接在哪条后面”
    log_record["previous_hash"] = previous_hash if previous_hash else "GENESIS"  # 功能：写入前链指纹；语法：条件表达式；逻辑：没有前链时标记GENESIS（创世块），表示链从这里开始
    log_record["entry_hash"] = compute_entry_hash(log_record)  # 功能：计算本条指纹并自封；语法：字典赋值；逻辑：指纹包含previous_hash，所以改掉历史任何一条都会让后面整链对不上——篡改必被发现
    with open(AUDIT_LOG_FILE, "a", encoding="utf-8") as audit_file:  # 以追加模式打开 JSONL 审计文件，保留全部历史事件
        audit_file.write(json.dumps(log_record, ensure_ascii=False) + "\n")  # 每个事件写成一行独立 JSON，便于逐行读取和长期追加
    index_audit_record(log_record)  # 功能：同步写入查询索引库；语法：函数调用；逻辑：凭证（JSONL）永远先写，索引（SQLite）后写——索引失败可以从凭证重建，反过来不行


def verify_audit_chain():  # 功能：校验整条审计链的完整性；语法：无参函数，返回校验结果字典；逻辑：这就是“审计追踪审核”的自动化——定期运行它证明日志没被改过
    result = {"valid": True, "total": 0, "legacy": 0, "broken_at": None}  # 功能：结果容器；语法：字典字面量；逻辑：valid总结论，total链上记录数，legacy历史遗留数，broken_at第一个断链位置
    if not os.path.exists(AUDIT_LOG_FILE):  # 功能：没有日志文件；语法：os.path.exists()
        return result  # 功能：空日志视为有效；逻辑：没有记录谈不上被篡改
    with open(AUDIT_LOG_FILE, "r", encoding="utf-8") as audit_file:  # 功能：只读打开；语法：with...as；逻辑：校验绝不修改审计文件
        lines = audit_file.readlines()  # 功能：读全部行；语法：readlines()
    previous_hash = "GENESIS"  # 功能：期望的前链指纹初始值；语法：字符串；逻辑：第一条链上记录必须接在GENESIS后面
    for line_number, line in enumerate(lines, start=1):  # 功能：逐行校验；语法：enumerate(..., start=1)让行号从1开始，方便人读
        try:  # 功能：防御性解析；语法：try
            record = json.loads(line)  # 功能：解析一行；语法：json.loads()
        except json.JSONDecodeError:  # 功能：坏行处理；语法：except
            result["valid"] = False  # 功能：标记无效；逻辑：日志里出现无法解析的行本身就是异常信号
            result["broken_at"] = line_number  # 功能：记录断点
            return result  # 功能：立即返回；逻辑：断链后无需继续，最早的断点最接近篡改现场
        if "entry_hash" not in record:  # 功能：识别历史遗留记录；语法：not in；逻辑：哈希链功能上线前的旧记录没有指纹，按“法规不溯及既往”跳过但计数
            result["legacy"] += 1  # 功能：遗留计数加一；语法：+=
            continue  # 语法：continue
        claimed_previous = record.get("previous_hash")  # 功能：取记录声明的前链指纹；语法：.get()
        claimed_entry = record.pop("entry_hash")  # 功能：取出本条指纹并从字典移除；语法：.pop(键)返回值并删除；逻辑：校验指纹时必须先把指纹本身从内容里拿掉，才能和写入时的算法对齐
        if claimed_previous != previous_hash:  # 功能：核对前链；语法：!=比较；逻辑：前链对不上说明中间被删了行或被调了顺序
            result["valid"] = False  # 功能：标记无效
            result["broken_at"] = line_number  # 功能：记录断点
            return result  # 功能：停止
        if compute_entry_hash(record) != claimed_entry:  # 功能：重算内容指纹并比对；语法：函数调用后比较；逻辑：内容被改动一个字，重算指纹就和声明的对不上——篡改检测的核心一步
            result["valid"] = False  # 功能：标记无效
            result["broken_at"] = line_number  # 功能：记录断点
            return result  # 功能：停止
        previous_hash = claimed_entry  # 功能：期望链向后推进；语法：赋值；逻辑：本条验证通过，下一条必须接在本条后面
        result["total"] += 1  # 功能：链上记录计数；语法：+=
    return result  # 功能：返回校验结论；语法：return


def validate_citation(model_output, source_document):  # 定义引用校验函数，核对模型声明的来源是否等于实际检索文件
    answer = model_output.get("answer")  # 从结构化模型输出中读取回答字段
    citations = model_output.get("citations")  # 从结构化模型输出中读取引用列表
    if not isinstance(answer, str) or not answer.strip():  # 检查回答是否存在、类型是否为字符串且不是空白内容
        return {"passed": False, "reason": "回答字段为空或不是字符串"}  # 回答无效时返回未通过及具体原因
    if not isinstance(citations, list) or not citations:  # 检查引用字段是否为非空列表；语法：isinstance查类型、not列表为空时成立；逻辑：空引用等于"回答没有依据"，必须拦截
        return {"passed": False, "reason": "引用列表为空或不是列表"}  # 缺少引用时判定未通过
    unique_citations = []  # 功能：去重后的引用容器；语法：空列表
    for citation_item in citations:  # 功能：逐条检查引用；语法：for遍历列表
        if citation_item not in unique_citations:  # 功能：判断是否已存在完全相同的条目；语法：in对列表做成员判断，字典比较的是内容不是地址；逻辑：模型偶尔把同一条引用输出两遍，属于无害的格式瑕疵，合并后按一条处理
            unique_citations.append(citation_item)  # 功能：保留首次出现的条目；语法：append()
    if len(unique_citations) != 1:  # 本次只提供一篇资料，去重后必须恰好剩一个来源；出现多个不同来源说明模型引用了没给它的文件
        return {"passed": False, "reason": "引用列表去重后必须且只能包含一个来源"}  # 多个不同来源判定未通过
    citation = unique_citations[0]  # 取出去重后唯一的引用对象，准备核对文件编号和版本
    if not isinstance(citation, dict):  # 检查引用元素是否符合对象结构
        return {"passed": False, "reason": "引用元素不是 JSON 对象"}  # 引用结构错误时返回未通过
    if citation.get("document_id") != source_document["document_id"]:  # 检查模型引用的文件编号是否与实际检索文件完全一致
        return {"passed": False, "reason": "引用文件编号与实际检索文件不一致"}  # 防止模型编造或错引其他文件
    if citation.get("version") != source_document["version"]:  # 检查模型引用的版本是否与实际检索版本完全一致
        return {"passed": False, "reason": "引用版本与实际检索文件不一致"}  # 防止模型把旧版或其他版本作为依据
    return {"passed": True, "reason": "回答非空，且文件编号和版本均与本次检索结果一致"}  # 所有结构检查通过后返回通过结果


def call_deepseek(messages):  # 定义模型请求函数，接收包含检索资料的消息列表
    api_key = os.getenv("DEEPSEEK_API_KEY")  # 从当前终端环境变量读取新的 DeepSeek API Key
    if not api_key:  # 检查密钥环境变量是否存在
        raise SystemExit("未检测到 DEEPSEEK_API_KEY，请先配置新的 DeepSeek API Key。")  # 缺少密钥时停止，不发送无效请求
    request_data = {  # 创建 DeepSeek 对话请求字典
        "model": "deepseek-flash",  # 使用 deepseek-flash 根据检索片段生成回答
        "messages": messages,  # 传入系统规则、用户问题和检索到的单篇 SOP 内容
        "thinking": {"type": "disabled"},  # 这个基础检索问答练习使用非思考模式
        "max_tokens": 512,  # 限制本次回答最多生成的 Token 数量
        "stream": False,  # 等待完整响应后一次性解析，便于观察 RAG 流程
        "response_format": {"type": "json_object"},  # 要求模型返回合法 JSON 对象，便于程序核对回答和引用字段
    }  # 请求字典定义结束
    request_body = json.dumps(request_data, ensure_ascii=False).encode("utf-8")  # 把请求字典转换成 UTF-8 编码的 JSON 字节
    headers = {  # 创建身份验证和内容格式请求头
        "Authorization": f"Bearer {api_key}",  # 携带 API Key，但不打印或保存密钥
        "Content-Type": "application/json",  # 声明请求体为 JSON 格式
    }  # 请求头定义结束
    request = Request("https://api.deepseek.com/chat/completions", data=request_body, headers=headers, method="POST")  # 构造 DeepSeek POST 请求
    try:  # 捕获模型请求中的服务器错误和网络错误
        with urlopen(request, timeout=90) as response:  # 发送请求并等待完整响应，最多等待 90 秒
            status_code = response.status  # 读取 HTTP 状态码
            response_text = response.read().decode("utf-8")  # 把响应字节解码成 JSON 文本
    except HTTPError as error:  # 捕获密钥、余额或请求参数导致的 HTTP 错误
        error_body = error.read().decode("utf-8", errors="replace")  # 读取服务器提供的错误详情
        raise SystemExit(f"DeepSeek API 请求失败：HTTP {error.code}\n{error_body}")  # 显示状态码和错误详情后停止
    except URLError as error:  # 捕获无法连接和访问超时等网络错误
        raise SystemExit(f"网络连接失败：{error.reason}")  # 显示网络错误原因后停止
    return status_code, json.loads(response_text)  # 返回状态码和解析后的响应字典


def run_rag():  # 定义带权限前置过滤、引用校验和审计记录的 RAG 主流程
    user_id = input("请输入培训用户ID（operator01 或 qa01，直接回车默认 operator01）：").strip() or "operator01"  # 接收培训用户标识，空输入使用操作员账号
    question = input("请输入问题（直接回车使用批号更正默认问题）：").strip()  # 接收本次问题，便于测试不同文档和权限场景
    if not question:  # 检查用户是否直接回车而没有输入问题
        question = "批记录里的批号写错了，可以直接涂掉重写吗？"  # 空问题时使用能够命中记录更正文件的默认问题
    documents = load_documents()  # 从本地 JSON 文件加载全部模拟 SOP 记录
    users = load_users()  # 加载培训用户及角色配置
    current_user = find_user(user_id, users)  # 根据输入的 ID 查找培训用户
    if current_user is None:  # 未找到用户时不能获得任何角色权限
        append_audit_log({"event_type": "authorization", "operator_id": user_id, "question": question, "result": "denied", "reason": "unknown_user"})  # 记录未知用户的拒绝事件
        print("未知培训用户，已拒绝访问。")  # 提示用户标识无效，不进入检索和模型调用
        return  # 立即结束主流程
    role = current_user["role"]  # 从本地培训配置中取得角色，而不是让用户直接声明角色
    print(f"当前培训用户：{current_user['display_name']}，角色：{role}")  # 显示本次权限判断使用的模拟身份
    authorized_documents = filter_authorized_documents(documents, role)  # 先按角色过滤文件，建立当前用户可检索的安全候选集
    best_document, score = retrieve_best_document(question, authorized_documents)  # 只在有权限的文件中计算关键词相关度
    if best_document is None:  # 有权限的候选集中没有命中时，进一步区分无权限和无相关资料
        candidate_document, _ = retrieve_best_document(question, documents)  # 仅在本地检查全库是否可能命中，用于记录拒绝原因，不向模型发送内容
        if candidate_document is not None:  # 全库存在匹配但受限候选集没有匹配，说明当前角色不能访问相关文件
            append_audit_log({"event_type": "authorization", "operator_id": user_id, "role": role, "question": question, "result": "denied", "reason": "document_access_denied", "document_id": candidate_document["document_id"], "version": candidate_document["version"]})  # 记录文档权限拒绝，不记录或展示正文
            print("当前角色无权访问与该问题相关的文件，已停止；文件正文未发送给模型。")  # 明确提示权限拦截而不是谎称资料不存在
        else:  # 全库也没有任何关键词匹配，属于真正的无检索依据
            append_audit_log({"event_type": "retrieval", "operator_id": user_id, "role": role, "question": question, "result": "no_match"})  # 记录无匹配事件
            print("未检索到相关模拟 SOP，已停止，不会要求模型凭空回答。")  # 没有依据时直接拒答并节省 API 调用
        return  # 权限拒绝或无匹配都不调用模型
    append_audit_log({"event_type": "authorization", "operator_id": user_id, "role": role, "question": question, "result": "allowed", "document_id": best_document["document_id"], "version": best_document["version"]})  # 记录当前角色获准使用该文件
    append_audit_log({"event_type": "retrieval", "operator_id": user_id, "role": role, "question": question, "result": "matched", "document_id": best_document["document_id"], "version": best_document["version"], "score": score})  # 追加本次命中文件、版本和得分
    print(f"本地检索命中：{best_document['document_id']}，版本 {best_document['version']}，得分 {score}")  # 显示检索依据和得分
    print(f"文件标题：{best_document['title']}")  # 只有权限检查通过后才显示命中文件标题
    source_context = {  # 只挑选回答所需的字段，避免把本地检索关键词等无关内容发给模型
        "document_id": best_document["document_id"],  # 提供文件编号，要求模型用于标明来源
        "version": best_document["version"],  # 提供版本号，便于追溯本次回答依据
        "title": best_document["title"],  # 提供文件标题，帮助模型理解资料主题
        "status": best_document["status"],  # 明确文件是培训模拟，防止误称为真实生效文件
        "content": best_document["content"],  # 提供实际回答所依据的正文片段
    }  # 发送给模型的资料字段定义结束
    messages = [  # 创建 RAG 对话消息，把回答规则、输出结构和检索资料一起提供给模型
        {"role": "system", "content": "你是药企受控文档问答助手。只能依据用户提供的培训模拟SOP片段回答，不得补充片段中不存在的条款，不得把模拟文件称为真实生效SOP。只输出一个JSON对象，不要Markdown。格式为：{\"answer\":\"基于资料的回答\",\"citations\":[{\"document_id\":\"实际文件编号\",\"version\":\"实际版本\"}]}。如果资料无法支持答案，answer中必须明确说明未找到依据，citations仍须填写实际提供的文件。"},  # 要求模型使用可解析的回答和引用结构
        {"role": "user", "content": f"用户问题：{question}\n\n检索到的模拟文件：\n{json.dumps(source_context, ensure_ascii=False)}"},  # 将问题和单篇检索资料组合成用户消息
    ]  # RAG 消息列表定义结束
    status_code, response_data = call_deepseek(messages)  # 调用 DeepSeek，让模型基于检索资料生成结构化回答
    raw_content = response_data["choices"][0]["message"].get("content")  # 读取模型返回的 JSON 文本，而不是直接把它当作普通自然语言答案
    parse_error = ""  # 初始化解析错误信息，合法 JSON 对象保持为空字符串
    try:  # 捕获模型正文不是合法 JSON 的情况
        model_output = json.loads(raw_content)  # 把模型返回的 JSON 文本解析成 Python 对象
    except (json.JSONDecodeError, TypeError):  # 捕获 JSON 格式错误或正文为 None 的情况
        model_output = {}  # 使用空字典保证后续校验能够安全执行
        parse_error = "模型正文不是合法 JSON"  # 保存明确的解析失败原因
    if not isinstance(model_output, dict):  # 检查合法 JSON 是否恰好是对象而不是列表、字符串等其他类型
        model_output = {}  # 非对象输出不能满足约定结构，因此替换为空字典
        parse_error = "模型正文不是 JSON 对象"  # 保存结构类型错误原因
    citation_result = validate_citation(model_output, source_context)  # 核对回答、引用文件编号和版本是否与实际检索资料一致
    if parse_error:  # 如果此前已经发生 JSON 解析或类型错误
        citation_result = {"passed": False, "reason": parse_error}  # 使用更具体的解析错误覆盖通用字段错误
    answer = model_output.get("answer", "")  # 取出通过结构解析的回答字段，缺少时使用空字符串
    if not isinstance(answer, str):  # 检查回答字段是否为字符串，避免审计记录和显示逻辑收到异常类型
        answer = ""  # 非字符串回答不作为有效答案保存和展示
    usage = response_data.get("usage", {})  # 读取本次模型调用的 Token 用量
    with open("sop_rag_response.json", "w", encoding="utf-8") as response_file:  # 打开文件，准备保存本次检索、结构化输出和模型响应
        json.dump({"question": question, "retrieved_document": source_context, "model_output": model_output, "citation_validation": citation_result, "response": response_data}, response_file, ensure_ascii=False, indent=2)  # 保存完整的引用核验调试信息
    append_audit_log({"event_type": "generation", "operator_id": user_id, "role": role, "question": question, "document_id": source_context["document_id"], "version": source_context["version"], "response_id": response_data.get("id"), "citation_check_passed": citation_result["passed"], "citation_check_reason": citation_result["reason"], "answer": answer, "citations": model_output.get("citations", []), "total_tokens": usage.get("total_tokens")})  # 追加生成事件、用户角色及引用校验结果，不记录 API Key
    print(f"HTTP 状态码：{status_code}")  # 显示本次 API 请求状态码
    if citation_result["passed"]:  # 只有回答和引用都通过本地核验时才作为有效 RAG 结果展示
        print(f"引用校验通过：{citation_result['reason']}")  # 显示引用校验通过的原因
        print(f"RAG 回答：\n{answer}")  # 显示已通过来源核对的有效回答
    else:  # 模型回答或引用未通过核验时进入拦截分支
        print(f"引用校验未通过：{citation_result['reason']}")  # 显示具体失败原因
        print("该回答已标记为无效，不应作为受控问答结果。")  # 明确区分模型输出与通过校验的结果
        print(f"模型原始结构化输出：\n{raw_content}")  # 保留原始输出用于调试，但不把它标成有效答案
    print(f"总 Token：{usage.get('total_tokens', '未返回')}")  # 显示本次请求的 Token 总消耗
    print("检索依据和引用校验结果已保存到 sop_rag_response.json")  # 提示用户响应追溯文件已生成
    print("检索与回答事件已追加到 sop_rag_audit.jsonl")  # 提示用户结构化审计日志已更新


if __name__ == "__main__":  # 只有直接运行本文件时才启动 RAG，导入时可单独测试检索函数
    run_rag()  # 启动本地检索增强生成流程
