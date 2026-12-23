import json  # 功能：解析审计日志行；语法：标准库模块，无需安装
import os  # 功能：检查审计日志文件是否存在、读取环境变量确认密钥状态；语法：标准库模块
import streamlit as st  # 功能：网页界面框架；语法：import...as给模块起别名st，后续用st.调用组件

from agent_pipeline import DEFAULT_QUESTION, run_pipeline  # 功能：导入共享业务层的默认问题和完整流水线；语法：from 模块 import 名称；逻辑：业务逻辑只维护一份，网页界面和API服务共用，改一处全生效
from sop_rag import load_users  # 功能：加载培训用户用于侧栏选择；语法：同上；逻辑：界面不自己维护用户表，和业务层读同一份配置

# SYSTEM_PROMPT、DEFAULT_QUESTION、build_tools()、run_pipeline() 已迁移到 agent_pipeline.py，本文件只保留界面代码


def clear_result():  # 功能：切换检索方式时清空页面上的旧结果；语法：def定义无参函数，供控件的on_change回调使用；逻辑：旧模式的结果留在页面会误导演示对比
    st.session_state["result"] = None  # 功能：清空结果；语法：session_state字典赋值


def load_audit_events(max_lines=20):  # 功能：读取最近若干条审计事件；语法：max_lines=20是默认参数值，调用时不传就用20
    events = []  # 功能：结果容器；语法：空列表
    if not os.path.exists("sop_rag_audit.jsonl"):  # 功能：检查文件是否存在；语法：os.path.exists()返回布尔值；逻辑：第一次运行前日志文件还不存在，直接返回空而不是报错
        return events  # 功能：返回空列表
    with open("sop_rag_audit.jsonl", "r", encoding="utf-8") as audit_file:  # 功能：只读打开日志；语法：with...as自动关闭，"r"只读；逻辑：展示绝不修改审计文件
        lines = audit_file.readlines()  # 功能：读出全部行；语法：readlines()返回字符串列表，一行一个元素
    for line in lines[-max_lines:]:  # 功能：只取最后N行；语法：列表切片[-N:]表示倒数N个元素；逻辑：JSONL追加写入，最新事件在末尾
        try:  # 功能：防御性解析；语法：try；逻辑：审计文件可能被手工编辑过，界面不能因一行损坏而崩溃
            events.append(json.loads(line))  # 功能：解析一行JSON；语法：loads()后append()
        except json.JSONDecodeError:  # 功能：跳过坏行；语法：except指定类型
            continue  # 功能：跳过本轮循环；语法：continue直接进入下一个元素；逻辑：展示层跳过坏数据，但不修改原文件
    return events  # 功能：返回事件列表


st.set_page_config(page_title="GMP 合规问答 Agent", page_icon="💊", layout="wide")  # 功能：设置网页标题和布局；语法：st.调用Streamlit组件，必须是脚本里第一个st命令；逻辑：wide布局方便并列展示
st.title("GMP 合规问答 Agent（培训演示）")  # 功能：页面大标题；语法：st.title()
st.caption("知识库全部为培训模拟文件，不得用于真实生产或质量决策。本界面复用与命令行版完全相同的权限、检索、引用校验和审计逻辑。")  # 功能：免责声明小字；语法：st.caption()；逻辑：合规边界声明置顶可见

with st.sidebar:  # 功能：侧边栏区域；语法：with st.sidebar缩进块内的组件都放进侧栏
    st.header("演示身份")  # 功能：侧栏标题；语法：st.header()
    users = load_users()  # 功能：加载培训用户；语法：复用sop_rag函数；逻辑：界面不自己维护用户表，和命令行共用同一份配置
    user_options = {f"{u['display_name']}（{u['user_id']}）": u["user_id"] for u in users}  # 功能：生成“显示文字→用户ID”映射；语法：字典推导式{键: 值 for 变量 in 列表}；逻辑：界面上让人选名字，程序拿到ID
    selected_label = st.selectbox("选择培训用户", list(user_options.keys()))  # 功能：下拉选择框；语法：st.selectbox(标签, 选项列表)，返回被选中的文字
    selected_user_id = user_options[selected_label]  # 功能：把选中文字翻译成ID；语法：字典按键取值
    st.divider()  # 功能：分隔线；语法：st.divider()
    mode_options = {"关键词检索": "keyword", "向量检索（TF-IDF）": "vector", "语义检索（Embedding）": "embedding", "混合检索（关键词+Embedding）": "hybrid"}  # 功能：显示文字到内部模式的映射；语法：字典字面量；逻辑：四种检索器并存，面试现场可同题对比
    selected_mode_label = st.segmented_control("检索方式", list(mode_options.keys()), default="关键词检索", on_change=clear_result)  # 功能：分段选择控件；语法：st.segmented_control(标签, 选项列表)，返回被选中的文字，on_change在切换时先执行清空函数；逻辑：官方推荐2-5个选项用分段控件，比下拉框更直观
    selected_mode = mode_options[selected_mode_label]  # 功能：翻译成内部模式；语法：字典按键取值
    st.caption("关键词：要求字面命中，零成本最稳定；TF-IDF：手写的教学版向量，能容忍轻度改写；Embedding：调真实语义模型（BGE），换种说法也能命中，文件向量本地缓存复用。")  # 功能：模式说明小字；语法：st.caption()；逻辑：面试官问起时这段就是答案提要
    st.divider()  # 功能：分隔线；语法：st.divider()
    if os.getenv("DEEPSEEK_API_KEY"):  # 功能：检查密钥环境变量；语法：if条件中字符串非空为真；逻辑：界面只检查“有没有”，绝不显示密钥内容
        st.success("DeepSeek API Key 已配置")  # 功能：绿色提示；语法：st.success()
    else:  # 功能：密钥缺失分支；语法：else
        st.error("未检测到 DEEPSEEK_API_KEY，请先在终端 export 后再启动界面")  # 功能：红色提示；语法：st.error()
    if os.getenv("SILICONFLOW_API_KEY"):  # 功能：检查embedding密钥；语法：同上；逻辑：只有选Embedding模式时才真正调用，但状态提前可见，避免点了运行才发现缺配置
        st.success("SiliconFlow API Key 已配置（Embedding 模式可用）")  # 功能：绿色提示
    else:  # 功能：embedding密钥缺失分支；语法：else
        st.warning("未检测到 SILICONFLOW_API_KEY，Embedding 模式不可用（关键词和 TF-IDF 不受影响）")  # 功能：黄色警示；逻辑：降级提示而不是报错，其他模式照常演示

question = st.text_area("请输入问题", value=DEFAULT_QUESTION, height=80)  # 功能：多行输入框；语法：st.text_area(标签, value=默认值)，返回用户输入的字符串
run_clicked = st.button("运行 Agent", type="primary")  # 功能：主按钮；语法：st.button()被点击时返回True否则False；逻辑：Streamlit每次交互都整页重跑，靠按钮返回值判断是否执行

if run_clicked:  # 功能：点击后执行流水线；语法：if布尔值
    with st.spinner("Agent 运行中：模型申请工具 → 本地检索 → 生成回答……"):  # 功能：加载动画；语法：with st.spinner()包裹耗时操作
        st.session_state["result"] = run_pipeline(selected_user_id, question.strip() or DEFAULT_QUESTION, selected_mode)  # 功能：执行并保存结果；语法：st.session_state是跨重跑的字典，or提供默认值，第三个参数传入检索模式；逻辑：结果存session_state，页面重跑（比如展开日志）时结果不丢

result = st.session_state.get("result")  # 功能：读取上次结果；语法：st.session_state.get()不存在返回None；逻辑：没点过按钮时界面只显示空状态

if result is not None:  # 功能：有结果才渲染；语法：is not None
    if "user" in result:  # 功能：判断身份阶段成功；语法：in检查字典键是否存在
        st.info(f"当前身份：{result['user']['display_name']}，角色：{result['user']['role']}（角色来自本地配置，不经过模型）")  # 功能：蓝色信息条；语法：f字符串嵌套字典取值
    if "error" in result:  # 功能：判断流程被拦截；语法：in检查键
        st.error(result["error"])  # 功能：红色展示拦截原因；逻辑：拦截也是正常的演示结果，不是程序崩溃
    if "tool_request" in result:  # 功能：判断模型已申请工具；语法：in
        st.subheader("第一步：模型申请工具")  # 功能：小节标题；语法：st.subheader()
        st.json(result["tool_request"])  # 功能：格式化展示JSON；语法：st.json()自动美化字典
    if "tool_result" in result:  # 功能：判断本地工具已执行；语法：in
        mode_labels = {"vector": "向量检索（TF-IDF）", "embedding": "语义检索（Embedding）", "hybrid": "混合检索（关键词+Embedding）"}  # 功能：内部模式到显示文字的映射；语法：字典；逻辑：四种模式共用一个渲染分支，新增模式只改这张表
        mode_label = mode_labels.get(result.get("retrieval_mode"), "关键词检索")  # 功能：生成模式显示文字；语法：.get(键, 默认值)查表，查不到给默认值；逻辑：标题要反映本次实际使用的检索器
        st.subheader(f"第二步：本地执行（权限过滤 + {mode_label}）")  # 功能：小节标题含模式；语法：f字符串嵌入变量
        tool_result = result["tool_result"]  # 功能：取结果；语法：字典键取值，缩短后续代码
        if tool_result["access"] == "allowed":  # 功能：分支判断访问状态；语法：==比较字符串
            if result.get("retrieval_mode") == "vector":  # 功能：TF-IDF分支；语法：.get()读键，==比较
                score_text = f"相似度 {tool_result['score']:.3f}（0到1之间，越大越相关，低于阈值0.03会拒答）"  # 功能：格式化相似度；语法：f字符串里的:.3f表示保留三位小数；逻辑：TF-IDF分数是相对值，必须标注含义防止误读
            elif result.get("retrieval_mode") == "embedding":  # 功能：embedding分支；语法：elif；逻辑：两种向量分数尺度不同，阈值必须分开标注，混在一起展示就是误导
                score_text = f"语义相似度 {tool_result['score']:.3f}（真实BGE向量，低于阈值0.40会拒答）"  # 功能：格式化语义相似度；语法：同上
            elif result.get("retrieval_mode") == "hybrid":  # 功能：混合检索分支；语法：elif；逻辑：融合分=0.6语义+0.4关键词，阈值0.30，口径必须与计算端一致
                score_text = f"混合融合分 {tool_result['score']:.3f}（0.6×语义+0.4×关键词，低于阈值0.30会拒答）"  # 功能：格式化融合分；语法：同上
            else:  # 功能：关键词分支；语法：else
                score_text = f"关键词命中 {tool_result['score']} 个"  # 功能：格式化命中计数；语法：f字符串；逻辑：关键词分数是整数计数
            st.success(f"命中：{tool_result['document']['document_id']} v{tool_result['document']['version']}《{tool_result['document']['title']}》第{tool_result['document'].get('chunk_index', '?')}/{tool_result['document'].get('chunk_total', '?')}块，{score_text}")  # 功能：绿色展示命中文件及块位置；语法：f字符串嵌套取值，.get()兜底兼容旧缓存结果；逻辑：检索粒度细化到块后，展示同步细化，可追溯性更强
            with st.expander("查看发给模型的命中块正文"):  # 功能：折叠面板；语法：with st.expander()缩进块内容默认收起；逻辑：页面不臃肿，面试官想看再展开
                st.write(tool_result["document"]["content"])  # 功能：展示正文；语法：st.write()是通用展示
        elif tool_result["access"] == "denied":  # 功能：权限拦截分支；语法：elif在if不成立时再判断
            st.warning(f"权限拦截：{tool_result['message']}（文件编号 {tool_result.get('document_id', '未知')} 仅记录元数据，正文未提供给模型）")  # 功能：黄色警示；语法：.get()兜底；逻辑：denied是演示的核心卖点，要用醒目样式
        else:  # 功能：无资料分支；语法：else兜底
            st.warning(tool_result["message"])  # 功能：黄色提示
    if "stopped_reason" in result:  # 功能：判断流程因无依据停止；语法：in
        st.info("已停止：未进行第二次模型调用，未生成无依据回答（也节省了 Token）。")  # 功能：蓝色说明；逻辑：把“主动拒答”作为设计亮点展示出来
    if "citation_result" in result:  # 功能：判断已进入引用校验；语法：in
        st.subheader("第三步：本地复核引用")  # 功能：小节标题
        if result["citation_result"]["passed"]:  # 功能：通过分支；语法：字典键取布尔值
            st.success(f"引用校验通过：{result['citation_result']['reason']}")  # 功能：绿色展示
        else:  # 功能：未通过分支；语法：else
            st.error(f"引用校验未通过：{result['citation_result']['reason']}，该回答已标记为无效。")  # 功能：红色展示
            with st.expander("查看模型原始输出（仅供调试）"):  # 功能：折叠原始输出；语法：with
                st.code(result["raw_content"], language="json")  # 功能：代码块展示；语法：st.code(文本, language=语言)带语法高亮
    if result.get("answer"):  # 功能：有有效回答才展示；语法：.get()缺键给None，非空字符串为真
        st.subheader("最终回答")  # 功能：小节标题
        st.write(result["answer"])  # 功能：展示回答正文；语法：st.write()
    if "total_tokens" in result:  # 功能：展示成本；语法：in
        st.caption(f"两次模型请求总 Token：{result['total_tokens']}（对比：权限拦截场景只消耗第一次请求）")  # 功能：小字展示；逻辑：成本透明也是工程素养

st.divider()  # 功能：分隔线
with st.expander("审计日志（最近 20 条事件，追加写入，历史不覆盖）"):  # 功能：折叠审计区；语法：with st.expander()；逻辑：审计追踪是项目卖点，但默认收起不干扰主线
    events = load_audit_events()  # 功能：读取事件；语法：使用默认参数20
    if events:  # 功能：有事件才展示；语法：非空列表为真
        st.dataframe(list(reversed(events)), width="stretch")  # 功能：表格展示；语法：reversed()反转列表让最新在前，width="stretch"让表格撑满容器宽度（新版写法）
    else:  # 功能：空日志分支；语法：else
        st.caption("暂无审计事件，先运行一次 Agent。")  # 功能：空状态提示
