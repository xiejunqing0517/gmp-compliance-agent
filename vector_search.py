import hashlib  # 功能：计算文本指纹；语法：标准库模块；逻辑：判断缓存的向量对应的是不是当前这份文件内容
import json  # 功能：读写向量缓存文件；语法：标准库模块
import math  # 功能：提供对数函数，用于计算 IDF 权重；语法：标准库模块，无需安装
import os  # 功能：检查缓存文件是否存在；语法：标准库模块

from embedding_client import call_embeddings, cosine_similarity as embedding_cosine_similarity  # 功能：导入真实向量接口客户端和它配套的余弦函数；语法：from...import，as起别名避免和本文件TF-IDF版的同名函数撞车；逻辑：两个相似度函数输入结构不同（列表vs字典），必须用别名区分

MIN_SIMILARITY = 0.03  # 功能：最低相似度阈值常量；语法：全大写变量名约定为常量；逻辑：向量检索几乎总能算出非零小分（共享单字符的噪音），低于阈值视为“无可靠匹配”，保住“无依据就拒答”的底线

EMBEDDING_MIN_SIMILARITY = 0.40  # 功能：embedding模式的相似度阈值；逻辑：语义向量的分数尺度和TF-IDF完全不同（实测相关对约0.5、无关对约0.24），阈值要按新尺度单独定，后续用评测集校准

HYBRID_MIN_SCORE = 0.30  # 功能：混合检索的融合分阈值；逻辑：融合分=0.6×语义+0.4×关键词归一分，纯语义命中（关键词0分）时语义约0.5可折算0.3，阈值卡在“有实质相关”的边界上

HYBRID_EMBEDDING_WEIGHT = 0.6  # 功能：融合公式里语义分的权重；逻辑：语义为主字面为辅——改写题没有关键词可命中，字面分不能一票否决

EMBEDDING_CACHE_FILE = "sop_embeddings.json"  # 功能：文件向量缓存路径；逻辑：文件内容不变向量就不变，算一次留档复用，避免每次启动都调接口烧钱，像标准品检测一次结果留档


def tokenize(text):  # 功能：把中文文本切成字符二元组列表；语法：def定义函数，接收字符串参数；逻辑：中文没有空格，按相邻两个字符切片比整词匹配更能容忍“换种说法”
    text = text.replace(" ", "")  # 功能：去掉空格；语法：字符串.replace(旧, 新)返回新字符串；逻辑：空格没有语义，避免“涂 掉”和“涂掉”被当成不同内容
    tokens = []  # 功能：结果容器；语法：空列表
    for index in range(len(text)):  # 功能：遍历每个字符位置；语法：range(len(text))生成0到长度-1的整数序列
        tokens.append(text[index])  # 功能：加入单字符；语法：列表.append()；逻辑：单字符保证短词（如“AI”）也能参与匹配
        if index + 1 < len(text):  # 功能：判断右侧还有字符；语法：index+1与长度比较，防止越界
            tokens.append(text[index:index + 2])  # 功能：加入相邻字符对；语法：切片[起点:终点]含头不含尾，正好取两个字符；逻辑：“涂掉”“掉重”这类二元组携带局部语义，是抗改写的主要信号
    return tokens  # 功能：返回词元列表；语法：return


def build_tf_idf_vectors(texts):  # 功能：把多篇文本批量转成 TF-IDF 向量；语法：接收字符串列表，返回“向量字典”的列表；逻辑：向量在纯Python里用{词元: 权重}字典表示，只存非零项，稀疏但直观
    document_frequencies = {}  # 功能：统计每个词元出现在几篇文本中；语法：{词元: 篇数}字典；逻辑：这是 IDF 的数据基础
    tokenized_texts = []  # 功能：保存每篇文本的词元列表；语法：空列表，后续append
    for text in texts:  # 功能：逐篇处理；语法：for遍历列表
        tokens = tokenize(text)  # 功能：分词；语法：调用上方函数
        tokenized_texts.append(tokens)  # 功能：保存词元；语法：append()
        for token in set(tokens):  # 功能：对去重后的词元统计篇数；语法：set()去重，因为“篇数”只关心出没出现，不关心出现几次
            document_frequencies[token] = document_frequencies.get(token, 0) + 1  # 功能：篇数加一；语法：.get(键, 0)缺键给0再+1，是计数器惯用写法
    total_texts = len(texts)  # 功能：文本总篇数；语法：len()；逻辑：IDF公式的分母
    vectors = []  # 功能：最终向量列表；语法：空列表
    for tokens in tokenized_texts:  # 功能：逐篇计算向量；语法：for遍历
        term_counts = {}  # 功能：统计本篇内每个词元出现次数；语法：空字典；逻辑：这是 TF（词频）的数据基础
        for token in tokens:  # 功能：遍历本篇词元；语法：for
            term_counts[token] = term_counts.get(token, 0) + 1  # 功能：词频加一；语法：同上计数器写法
        vector = {}  # 功能：本篇的向量；语法：{词元: 权重}字典
        for token, count in term_counts.items():  # 功能：逐个词元算权重；语法：字典.items()同时取出键和值
            term_frequency = count / len(tokens)  # 功能：词频归一化；语法：次数除以本篇词元总数；逻辑：防止长文档天然得分高
            inverse_document_frequency = math.log((1 + total_texts) / (1 + document_frequencies[token])) + 1  # 功能：逆文档频率；语法：math.log()是自然对数；逻辑：越稀有的词区分度越高，“的”“是”这类到处都有的词权重被压低，+1防止权重为0
            vector[token] = term_frequency * inverse_document_frequency  # 功能：TF乘IDF得权重；语法：字典[键]=值；逻辑：一个词越“本篇常用且全库稀有”，越能代表本篇
        vectors.append(vector)  # 功能：保存本篇向量；语法：append()
    return vectors  # 功能：返回向量列表；语法：return；逻辑：第i个向量对应第i篇文本，顺序保持一致


def cosine_similarity(vector_a, vector_b):  # 功能：计算两个向量的余弦相似度；语法：接收两个“词元:权重”字典，返回0到1之间的小数；逻辑：只比较方向不比较长度，所以长文档和短问题也能公平比较
    dot_product = 0.0  # 功能：点积累加器；语法：浮点数初值；逻辑：点积是两个向量在相同词元上权重相乘的总和
    for token, weight_a in vector_a.items():  # 功能：遍历向量A的词元；语法：.items()
        dot_product += weight_a * vector_b.get(token, 0.0)  # 功能：找到共同词元才贡献点积；语法：.get(键, 0.0)缺键给0，+=复合赋值；逻辑：B中没有的词元权重视为0，乘法自然消掉
    norm_a = math.sqrt(sum(weight * weight for weight in vector_a.values()))  # 功能：向量A的长度；语法：平方和的平方根，sum(表达式 for 变量 in 序列)是生成器求和
    norm_b = math.sqrt(sum(weight * weight for weight in vector_b.values()))  # 功能：向量B的长度；语法：同上
    if norm_a == 0 or norm_b == 0:  # 功能：防空向量除零；语法：==比较，or任一成立；逻辑：空文本没有方向，相似度定义为0
        return 0.0  # 功能：返回0；语法：return浮点数
    return dot_product / (norm_a * norm_b)  # 功能：点积除以长度乘积；语法：/除法；逻辑：这就是余弦公式，结果越接近1方向越一致（语义越近）


def chunk_documents(documents, chunk_size=120, overlap=20):  # 功能：把文件正文切成带重叠的小块，块继承母文件全部元数据；语法：接收文件字典列表和两个整数参数，返回"块字典"的列表；逻辑：检索单位从"整篇"变"块"，长文件里弱相关的部分不再稀释主题，像查药典按章节定位而不是整本扫描
    chunks = []  # 功能：结果容器；语法：空列表
    for document in documents:  # 功能：逐篇处理；语法：for遍历
        content = document["content"]  # 功能：取正文；语法：字典键取值
        if len(content) <= chunk_size or chunk_size <= overlap:  # 功能：短文不切+参数防呆；语法：or任一成立；逻辑：比块还短的文件切了只会产生重复垃圾块，参数异常时退化为不切更安全
            single_chunk = dict(document)  # 功能：浅拷贝母文件；语法：dict(字典)生成新字典；逻辑：绝不修改原文件对象，这是受控文件管理的基本素养
            single_chunk["chunk_index"] = 1  # 功能：标记第1块；语法：新增键
            single_chunk["chunk_total"] = 1  # 功能：标记共1块；语法：新增键
            chunks.append(single_chunk)  # 功能：入列；语法：append()
            continue  # 功能：处理下一篇；语法：continue
        step = chunk_size - overlap  # 功能：每块起点步长；语法：减法；逻辑：步长小于块长，相邻块自然产生重叠区，保证跨块边界的句子在两块里都完整可读
        start_positions = range(0, len(content), step)  # 功能：各块起点序列；语法：range(起, 止, 步长)
        pieces = [content[start:start + chunk_size] for start in start_positions]  # 功能：按起点切片；语法：列表推导式+切片[起:止]，终点越界自动截断不报错；逻辑：最后一块通常较短，属于正常现象
        total = len(pieces)  # 功能：本篇总块数；语法：len()
        for index, piece in enumerate(pieces):  # 功能：逐块封装；语法：enumerate()产出(位置,元素)
            chunk = dict(document)  # 功能：浅拷贝母文件元数据；语法：同上；逻辑：块带着document_id、version、keywords、allowed_roles，权限过滤和引用校验对块和对整篇一视同仁，安全链不断
            chunk["content"] = piece  # 功能：替换正文为块文本；语法：字典键赋值
            chunk["chunk_index"] = index + 1  # 功能：块序号从1开始；语法：index从0开始所以+1；逻辑：展示和审计时人读的是1-based
            chunk["chunk_total"] = total  # 功能：本篇总块数；语法：赋值
            chunks.append(chunk)  # 功能：入列；语法：append()
    return chunks  # 功能：返回块列表；语法：return；逻辑：第i个元素仍是一个"长得像文件"的块字典，下游检索器无感知


def retrieve_best_document_vector(question, documents):  # 功能：用向量相似度找最相关的一篇文件；语法：与旧的关键词函数同参数同返回；逻辑：接口保持一致，调用方无需修改就能切换检索方式
    texts = [document["title"] + " " + document["content"] for document in documents]  # 功能：把每篇文件的标题和正文拼成一段文本；语法：列表推导式[表达式 for 变量 in 列表]；逻辑：标题语义权重大，所以拼进去参与向量化
    texts.append(question)  # 功能：把问题追加到最后；语法：append()；逻辑：问题和文件用同一套规则向量化，才能放进同一个坐标系比较
    vectors = build_tf_idf_vectors(texts)  # 功能：批量向量化；语法：函数调用；逻辑：最后一个向量是问题，前面的是各篇文件
    question_vector = vectors[-1]  # 功能：取问题向量；语法：[-1]是负索引，表示列表最后一个元素
    best_document = None  # 功能：最佳文件初始化；语法：None空值
    highest_score = 0.0  # 功能：最高分初始化；语法：浮点数0
    for index, document in enumerate(documents):  # 功能：同时拿到位置和文件；语法：enumerate(列表)产出(位置, 元素)对，解包接收；逻辑：需要位置是为了取对应的文件向量
        score = cosine_similarity(question_vector, vectors[index])  # 功能：算问题与该文件的相似度；语法：按位置取向量
        if score > highest_score:  # 功能：超过最高分才更新；语法：>比较；逻辑：与旧关键词函数同策略，平分保留先命中者
            best_document = document  # 功能：保存最佳文件；语法：变量引用
            highest_score = score  # 功能：更新最高分；语法：赋值
    if highest_score < MIN_SIMILARITY:  # 功能：低于阈值视为无匹配；语法：<比较，if条件成立进入分支；逻辑：宁可漏报也不把噪音当依据，这是“默认拒绝”原则在检索层的体现
        return None, highest_score  # 功能：返回空文件和原始得分；语法：元组返回；逻辑：调用方拿到None就走拒答分支，与关键词漏检的处理完全一致
    return best_document, highest_score  # 功能：返回最佳文件和相似度得分；语法：元组返回；逻辑：得分是0到1的小数，与旧函数的整数计数含义不同，展示时注意区分


def load_or_build_document_vectors(documents):  # 功能：获取全部文件的embedding向量，优先读缓存，缺的部分才调接口；语法：接收文件字典列表，返回{指纹: 向量}字典
    cache = {}  # 功能：缓存容器；语法：空字典
    if os.path.exists(EMBEDDING_CACHE_FILE):  # 功能：检查缓存文件是否存在；语法：os.path.exists()；逻辑：首次运行没有缓存文件是正常情况，不算错误
        with open(EMBEDDING_CACHE_FILE, "r", encoding="utf-8") as cache_file:  # 功能：只读打开缓存；语法：with...as自动关闭
            cache = json.load(cache_file)  # 功能：整个文件解析成字典；语法：json.load()读文件对象；逻辑：缓存结构是{文本指纹: 向量}
    texts = [document["title"] + " " + document["content"] for document in documents]  # 功能：拼接待向量化文本；语法：列表推导式；逻辑：与TF-IDF模式保持完全相同的文本构造，两种模式的差异只在向量化器，公平对比
    fingerprints = [hashlib.sha256(text.encode("utf-8")).hexdigest() for text in texts]  # 功能：给每段文本算SHA-256指纹；语法：hashlib.sha256(字节).hexdigest()；逻辑：指纹是内容的唯一身份证，文件内容一改指纹就变，缓存自动失效——这就是缓存的“数据完整性校验”
    missing_indexes = [index for index, fingerprint in enumerate(fingerprints) if fingerprint not in cache]  # 功能：找出缓存里没有的位置；语法：带条件的列表推导式；逻辑：只补缺口，已有向量一个都不重算
    if missing_indexes:  # 功能：有缺口才调接口；语法：非空列表为真；逻辑：批量一次性补齐，比逐篇调用省HTTP开销
        missing_vectors = call_embeddings([texts[index] for index in missing_indexes])  # 功能：批量获取缺口向量；语法：列表推导式取子集后调用客户端
        for index, vector in zip(missing_indexes, missing_vectors):  # 功能：把新向量按位置写回缓存；语法：zip()配对遍历
            cache[fingerprints[index]] = vector  # 功能：以指纹为键存向量；语法：字典[键]=值
        with open(EMBEDDING_CACHE_FILE, "w", encoding="utf-8") as cache_file:  # 功能：覆盖写缓存文件；语法："w"模式；逻辑：缓存是派生数据，重建代价低，允许覆盖（与审计日志的“只追加”原则不同，审计原始记录绝不覆盖）
            json.dump(cache, cache_file)  # 功能：缓存落盘；语法：json.dump(对象, 文件)
    return cache, fingerprints  # 功能：返回缓存和本次指纹序列；语法：元组返回；逻辑：调用方用指纹序列按位置取向量，保证和文件顺序对齐


def retrieve_best_document_embedding(question, documents):  # 功能：用真实语义向量找最相关的一篇文件；语法：与TF-IDF版同参数同返回；逻辑：三种检索器接口完全一致，调度方换模式不用改代码
    cache, fingerprints = load_or_build_document_vectors(documents)  # 功能：拿文件向量（含缓存机制）；语法：元组解包
    question_vectors = call_embeddings([question])  # 功能：用户问题每次现算向量；语法：单元素列表调用；逻辑：问题千变万化不可缓存，但这只是一次轻量调用
    question_vector = question_vectors[0]  # 功能：取出唯一向量；语法：列表按位置取值
    best_document = None  # 功能：最佳文件初始化；语法：None空值
    highest_score = 0.0  # 功能：最高分初始化；语法：浮点数0
    for index, document in enumerate(documents):  # 功能：遍历文件及位置；语法：enumerate()产出(位置,元素)
        score = embedding_cosine_similarity(question_vector, cache[fingerprints[index]])  # 功能：算问题与该文件的语义相似度；语法：按指纹取向量再调余弦函数；逻辑：同一个数学原理，向量来源从手算TF-IDF换成了语义模型
        if score > highest_score:  # 功能：超过最高分才更新；语法：>比较
            best_document = document  # 功能：保存最佳文件
            highest_score = score  # 功能：更新最高分
    if highest_score < EMBEDDING_MIN_SIMILARITY:  # 功能：低于embedding阈值视为无匹配；逻辑：拒答底线在任何检索模式下都不动摇，只是阈值按分数尺度分开标定
        return None, highest_score  # 功能：返回空文件和原始得分；语法：元组返回
    return best_document, highest_score  # 功能：返回最佳文件和相似度；语法：元组返回


def retrieve_best_document_hybrid(question, documents):  # 功能：关键词+语义向量加权融合的混合检索；语法：与前几个检索器同参数同返回；逻辑：一人看实质（语义）一人核字面（关键词），加权汇总裁决，单方误判被另一方稀释
    cache, fingerprints = load_or_build_document_vectors(documents)  # 功能：拿文件向量（含缓存）；语法：元组解包；逻辑：语义部分与纯embedding模式共用同一份缓存，不重复花钱
    question_vectors = call_embeddings([question])  # 功能：问题现算向量；语法：单元素列表调用
    question_vector = question_vectors[0]  # 功能：取向量；语法：按位置取值
    best_document = None  # 功能：最佳块初始化；语法：None
    highest_score = 0.0  # 功能：最高融合分初始化；语法：浮点数0
    for index, document in enumerate(documents):  # 功能：逐块打分；语法：enumerate()
        embedding_score = embedding_cosine_similarity(question_vector, cache[fingerprints[index]])  # 功能：语义分；语法：调余弦函数；逻辑：负责“换种说法也认得”
        keyword_hits = 0  # 功能：关键词命中计数；语法：整数；逻辑：负责“字面铁证”
        for keyword in document["keywords"]:  # 功能：逐个关键词核对；语法：for遍历列表；逻辑：块继承了母文件的keywords字段，打分口径与纯关键词模式一致
            if keyword in question:  # 功能：字面包含判断；语法：in子串判断
                keyword_hits += 1  # 功能：命中加一；语法：+=
        keyword_score = min(keyword_hits, 3) / 3  # 功能：关键词归一分；语法：min()封顶后除法；逻辑：封顶3防止关键词表长的文件刷分，归一到0~1才能和语义分加权
        fused_score = HYBRID_EMBEDDING_WEIGHT * embedding_score + (1 - HYBRID_EMBEDDING_WEIGHT) * keyword_score  # 功能：加权融合；语法：乘法加法；逻辑：0.6语义+0.4字面，语义主导但字面能抬分——“实质相关”与“字面铁证”相互印证
        if fused_score > highest_score:  # 功能：超最高分才更新；语法：>比较
            best_document = document  # 功能：保存最佳块
            highest_score = fused_score  # 功能：更新最高分
    if highest_score < HYBRID_MIN_SCORE:  # 功能：低于融合阈值拒答；逻辑：拒答底线在融合分尺度上重新标定，原则不变
        return None, highest_score  # 功能：返回空和原始分；语法：元组返回
    return best_document, highest_score  # 功能：返回最佳块和融合分；语法：元组返回
