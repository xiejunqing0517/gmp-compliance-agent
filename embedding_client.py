"""SiliconFlow Embedding 接口客户端

功能：把文本列表变成向量列表（语义数字指纹），供向量检索使用。
为什么单独成文件：和 gmp_agent.py 调 DeepSeek 聊天接口一个道理——
聊天模型（DeepSeek）和向量模型（BGE）是两家供应商，客户端各自独立，互不耦合。
"""

import json  # 功能：序列化请求体、解析响应；语法：标准库模块
import math  # 功能：计算平方根，余弦相似度要用；语法：标准库模块
import os  # 功能：读取环境变量里的密钥；语法：标准库模块
from urllib.error import HTTPError, URLError  # 功能：区分HTTP错误和网络错误；语法：从urllib子模块导入异常类
from urllib.request import Request, urlopen  # 功能：发送HTTP请求；语法：标准库，不装第三方SDK

EMBEDDING_API_URL = "https://api.siliconflow.cn/v1/embeddings"  # 功能：SiliconFlow向量接口地址；逻辑：OpenAI兼容格式，路径和参数规范与OpenAI一致，换供应商只改这一行
EMBEDDING_MODEL = "BAAI/bge-large-zh-v1.5"  # 功能：指定中文向量模型；逻辑：bge-large-zh是国产开源中文向量模型，对GMP中文文档场景友好，且在SiliconFlow免费额度内


def call_embeddings(texts):  # 功能：把一批文本变成向量；语法：接收字符串列表，返回浮点数列表的列表（每个文本一个向量）
    if not texts:  # 功能：拦截空输入；语法：空列表在条件判断中是假值；逻辑：空请求白白消耗一次HTTP往返，本地先拦
        return []  # 功能：空进空出；语法：返回空列表
    api_key = os.getenv("SILICONFLOW_API_KEY")  # 功能：从环境变量读密钥；语法：os.getenv()，取不到返回None；逻辑：密钥不落代码、不进日志，和DeepSeek密钥同等管理
    if not api_key:  # 功能：检查密钥是否存在；语法：not None为真
        raise SystemExit("未检测到 SILICONFLOW_API_KEY，请先在终端配置 SiliconFlow 密钥。")  # 缺密钥直接停止，不发无效请求
    request_data = {  # 功能：组装请求字典；语法：字典字面量
        "model": EMBEDDING_MODEL,  # 功能：模型名；逻辑：OpenAI兼容规范要求必填
        "input": texts,  # 功能：文本列表；逻辑：一次请求批量处理多篇，比逐篇调用省HTTP开销，像批记录一次审核一页而不是一个字一个字审
        "encoding_format": "float",  # 功能：要求返回浮点数数组；逻辑：默认可能返回base64字符串，浮点数组最直观
    }
    request_body = json.dumps(request_data, ensure_ascii=False).encode("utf-8")  # 功能：字典转JSON字节；语法：dumps()序列化后encode()转字节，HTTP传输只认字节
    headers = {  # 功能：请求头；语法：字典
        "Authorization": f"Bearer {api_key}",  # 功能：身份凭证；语法：f字符串拼接；逻辑：密钥只在内存中使用，绝不打印
        "Content-Type": "application/json",  # 功能：声明请求体格式
    }
    request = Request(EMBEDDING_API_URL, data=request_body, headers=headers, method="POST")  # 功能：构造POST请求对象；语法：Request(地址, data=字节, headers=头, method=方法)
    try:  # 功能：捕获网络层异常；语法：try代码块
        with urlopen(request, timeout=60) as response:  # 功能：发请求等响应；语法：with...as自动释放连接，timeout防止永远卡死
            response_data = json.loads(response.read().decode("utf-8"))  # 功能：响应字节转JSON对象；语法：read()读字节、decode()转文本、loads()解析
    except HTTPError as error:  # 功能：捕获HTTP错误（401密钥错/429限流等）；语法：except指定异常类型
        error_body = error.read().decode("utf-8", errors="replace")  # 功能：读取服务器返回的错误详情；逻辑：排错要看服务器说了什么
        raise SystemExit(f"Embedding 接口返回 HTTP {error.code}：{error_body}")  # 转为明确报错停止
    except URLError as error:  # 功能：捕获网络不通错误；语法：同上
        raise SystemExit(f"无法连接 Embedding 接口：{error.reason}")  # 网络问题也明确报出
    vectors = []  # 功能：结果容器；语法：空列表
    for item in response_data["data"]:  # 功能：遍历响应data数组；语法：for遍历；逻辑：OpenAI规范里data[i].embedding就是第i篇文本的向量
        vectors.append(item["embedding"])  # 功能：取出向量；语法：append()
    if len(vectors) != len(texts):  # 功能：数量核对；语法：len()比较；逻辑：外部返回不可信，少一篇都会导致后面检索错位，必须当场发现
        raise SystemExit(f"Embedding 接口返回数量异常：请求 {len(texts)} 篇，返回 {len(vectors)} 条向量。")
    return vectors  # 功能：返回向量列表；语法：return


def cosine_similarity(vector_a, vector_b):  # 功能：算两个向量的余弦相似度（0到1，越大越像）；语法：接收两个等长浮点列表；逻辑：这和vector_search.py里手写的公式是同一个数学原理，只是向量来源从TF-IDF换成了语义模型
    dot_product = sum(a * b for a, b in zip(vector_a, vector_b))  # 功能：点积（对应位置相乘再求和）；语法：zip()把两个列表配对，生成器表达式逐项相乘，sum()求和
    norm_a = math.sqrt(sum(a * a for a in vector_a))  # 功能：向量A的长度；语法：平方和开根号
    norm_b = math.sqrt(sum(b * b for b in vector_b))  # 功能：向量B的长度；语法：同上
    if norm_a == 0 or norm_b == 0:  # 功能：防除零；逻辑：零向量没有方向，相似度无意义按0处理
        return 0.0
    return dot_product / (norm_a * norm_b)  # 功能：夹角余弦值；逻辑：方向越一致值越接近1，这就是"语义相似"的数学定义


if __name__ == "__main__":  # 功能：只有直接运行本文件时才执行下面演示；语法：Python固定写法；逻辑：被import时不触发真实API调用
    demo_texts = ["批号写错了能涂改吗", "记录更正的规范要求", "今天食堂吃什么"]  # 功能：三句演示文本，前两句语义相关，第三句无关；逻辑：用对照组验证向量确实捕捉了语义
    demo_vectors = call_embeddings(demo_texts)  # 功能：一次性批量取向量；语法：函数调用
    print(f"向量维度：{len(demo_vectors[0])}")  # 功能：打印维度；逻辑：bge-large-zh是1024维，维度不对说明接口行为变了
    print(f"「批号写错」vs「记录更正」相似度：{cosine_similarity(demo_vectors[0], demo_vectors[1]):.3f}（应较高）")  # 语法：:.3f保留三位小数
    print(f"「批号写错」vs「食堂吃什么」相似度：{cosine_similarity(demo_vectors[0], demo_vectors[2]):.3f}（应较低）")  # 逻辑：一高一低才证明向量有区分度
