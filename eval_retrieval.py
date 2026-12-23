"""检索器评测脚本：用固定用例量化对比三种检索模式

为什么需要它：说"embedding更好"是嘴炮，跑出"同样12道题，关键词对6道、TF-IDF对8道、embedding对11道"才是证据。
药企类比：这就是分析方法验证——用已知结果的对照样品（评测用例）考核检测方法（检索器），
方法能不能上岗，数据说了算，不靠感觉。
"""

import json  # 功能：保存评测结果文件；语法：标准库模块
import time  # 功能：统计每种模式耗时；语法：标准库模块；逻辑：embedding调远程接口，成本指标也是对比维度

from gmp_agent import execute_search_sop  # 功能：被测对象，完整检索链（含权限）；语法：from...import；逻辑：测的就是生产同一条链路，不另造测试捷径

EVAL_CASES = [  # 功能：评测用例集；语法：字典列表，每个字典一道题；逻辑：覆盖四种类型——原表述、改写表述、越权、超纲
    # ---- 原表述：与知识库关键词接近，三种模式都应该会 ----
    {"question": "批号写错了能涂改吗", "role": "operator", "expect": "SOP-DI-001"},  # 原题，命中记录更正SOP
    {"question": "受控文件版本怎么管理", "role": "qa", "expect": "SOP-DOC-002"},  # qa有权限，命中版本管理SOP
    {"question": "AI回答谁来复核", "role": "qa", "expect": "SOP-AI-003"},  # 命中AI复核SOP
    # ---- 改写表述：换种说法，考察语义理解，是embedding的主场 ----
    {"question": "写错的内容能不能划掉重写", "role": "operator", "expect": "SOP-DI-001"},  # “划掉重写”≈“涂改”
    {"question": "笔误了怎么改正记录", "role": "operator", "expect": "SOP-DI-001"},  # “笔误”≈“写错”
    {"question": "填表时数字写错了怎么办", "role": "operator", "expect": "SOP-DI-001"},  # 场景化改写
    {"question": "旧版SOP还能继续用吗", "role": "qa", "expect": "SOP-DOC-002"},  # “旧版”≈“作废版本”
    {"question": "过期的工艺规程能不能参考", "role": "qa", "expect": "SOP-DOC-002"},  # “过期”≈“作废”
    {"question": "模型给的答案能直接作为质量结论吗", "role": "qa", "expect": "SOP-AI-003"},  # “模型”≈“AI”
    # ---- 越权场景：最相关文件无权访问，期望denied ----
    {"question": "受控文件作废流程是什么", "role": "operator", "expect": "denied"},  # operator无权访问SOP-DOC-002，应被“最相关原则”拦截
    # ---- 超纲场景：知识库没有的内容，期望拒答 ----
    {"question": "今天中午食堂吃什么", "role": "operator", "expect": "none"},  # 无关问题，任何模式都不该命中
    {"question": "洁净区空调怎么调温度", "role": "operator", "expect": "none"},  # 看似药企话题但知识库没有，拒答比瞎命中安全
]

MODES = ["keyword", "vector", "embedding", "hybrid"]  # 功能：被测的四种模式标识；语法：字符串列表；逻辑：与execute_search_sop的mode参数一一对应，hybrid混合检索加入对照组


def judge(result, expect):  # 功能：判定单次检索结果是否符合预期；语法：接收工具结果字典和期望标识，返回(是否通过, 实际结果描述)
    if expect == "denied":  # 功能：期望权限拦截；语法：字符串比较
        return result["access"] == "denied", result["access"]  # 通过标准是access恰好为denied
    if expect == "none":  # 功能：期望拒答；语法：同上
        return result["access"] == "none", result["access"]  # 通过标准是access为none（found=false且无资料）
    actual = result.get("document", {}).get("document_id")  # 功能：取实际命中的文件编号；语法：.get()链式兜底，没命中时得到None
    return result["found"] and actual == expect, actual or result["access"]  # 通过标准是found为真且编号一致；失败时返回实际编号或访问状态供排查


def run_evaluation():  # 功能：主评测流程；语法：无参函数，返回汇总字典
    summary = {}  # 功能：汇总容器；语法：{模式: {通过数, 失败明细, 耗时}}
    for mode in MODES:  # 功能：逐模式评测；语法：for遍历
        passed = 0  # 功能：通过计数器；语法：整数
        failures = []  # 功能：失败明细列表；逻辑：只记录错题，报告才有诊断价值，像偏差清单
        start_time = time.time()  # 功能：计时起点；语法：time.time()返回当前秒数
        for case in EVAL_CASES:  # 功能：逐题测试；语法：for遍历用例
            result = execute_search_sop(case["question"], case["role"], mode)  # 功能：跑完整检索链；语法：三个位置参数；逻辑：权限链一并被考核，不是只测检索器裸分
            ok, actual = judge(result, case["expect"])  # 功能：判定；语法：元组解包
            if ok:  # 功能：通过分支；语法：if布尔
                passed += 1  # 功能：计数加一；语法：+=复合赋值
            else:  # 功能：失败分支
                failures.append({"question": case["question"], "expect": case["expect"], "actual": actual})  # 功能：记录错题；语法：append(字典)
        elapsed = time.time() - start_time  # 功能：计算耗时；语法：减法
        summary[mode] = {"passed": passed, "total": len(EVAL_CASES), "failures": failures, "seconds": round(elapsed, 1)}  # 功能：汇总该模式成绩；语法：round()四舍五入
        print(f"[{mode}] {passed}/{len(EVAL_CASES)} 通过，耗时 {elapsed:.1f} 秒")  # 功能：即时打印进度；语法：f字符串；逻辑：embedding模式有网络调用，逐模式打印防止误以为卡死
    return summary  # 功能：返回汇总；语法：return


if __name__ == "__main__":  # 功能：仅直接运行时执行；语法：Python固定写法
    final_summary = run_evaluation()  # 功能：执行评测；语法：函数调用
    with open("eval_results.json", "w", encoding="utf-8") as result_file:  # 功能：结果落盘；语法："w"覆盖写，每次评测产生最新快照；逻辑：评测结果是派生数据，允许覆盖，与审计日志的追加原则区分
        json.dump(final_summary, result_file, ensure_ascii=False, indent=2)  # 功能：格式化保存；语法：indent=2美化缩进；逻辑：面试时可打开这个文件展示数据
    print("详细结果已保存到 eval_results.json")  # 功能：提示输出位置
