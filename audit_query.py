"""审计追踪查询演示：用 SQL 检索审计索引库

为什么需要它：JSONL 原始凭证只能顺序翻页，查"某人的所有越权操作"要人工扫全文件。
这个脚本展示数据库索引的威力：几个典型查询场景，秒级出结果。
还演示了工程上的重要原则——索引是派生数据，随时可以凭原始凭证（JSONL）整体重建。
"""

import json  # 功能：解析JSONL行和payload列；语法：标准库
import os  # 功能：删除旧索引文件；语法：标准库
import sqlite3  # 功能：连接查询索引库；语法：标准库，无需安装

from sop_rag import AUDIT_DB_FILE, AUDIT_LOG_FILE, index_audit_record  # 功能：复用路径常量和索引写入函数；逻辑：重建索引走的索引侧写入，和日常运行完全同一条路径，保证一致性


def rebuild_index_from_journal():  # 功能：删除旧索引，从JSONL凭证全量重建；语法：无参函数；逻辑：演示“索引可丢、凭证不丢”——台账毁了凭原始批记录重抄一份
    if os.path.exists(AUDIT_DB_FILE):  # 功能：检查旧索引是否存在；语法：os.path.exists()
        os.remove(AUDIT_DB_FILE)  # 功能：删除旧索引；语法：os.remove()；逻辑：重建前先清空，防止重复插入
    if not os.path.exists(AUDIT_LOG_FILE):  # 功能：没有凭证就无事可做；语法：同上
        print("未找到审计凭证文件")
        return  # 语法：return提前结束
    rebuilt = 0  # 功能：重建计数器；语法：整数
    with open(AUDIT_LOG_FILE, "r", encoding="utf-8") as journal_file:  # 功能：只读打开凭证；语法：with...as
        for line in journal_file:  # 功能：逐行读取；语法：for遍历文件对象就是逐行
            try:  # 功能：防御性解析；语法：try
                record = json.loads(line)  # 功能：解析一行；语法：json.loads()
            except json.JSONDecodeError:  # 功能：跳过坏行；语法：except指定类型
                continue  # 语法：continue
            if "entry_hash" not in record:  # 功能：跳过哈希链上线前的遗留记录；语法：not in；逻辑：遗留记录没有指纹字段，索引只收录链上记录，与链校验口径一致
                continue  # 语法：continue
            index_audit_record(record)  # 功能：写入索引；语法：函数调用
            rebuilt += 1  # 功能：计数加一；语法：+=
    print(f"索引重建完成：收录 {rebuilt} 条链上记录")  # 功能：报告结果；语法：f字符串


def run_demo_queries():  # 功能：执行几个典型审计查询场景；语法：无参函数；逻辑：每个查询对应一个真实的审计追踪调查问题
    connection = sqlite3.connect(AUDIT_DB_FILE)  # 功能：连接索引库；语法：sqlite3.connect()
    try:  # 功能：确保关闭；语法：try...finally
        print("\n--- 场景1：各类型事件数量统计（系统使用概况） ---")
        rows = connection.execute("SELECT event_type, COUNT(*) FROM audit_events GROUP BY event_type ORDER BY COUNT(*) DESC").fetchall()  # 功能：分组计数；语法：GROUP BY按类型聚合，ORDER BY降序，fetchall()取全部结果；逻辑：回答“系统都在发生什么”
        for event_type, count in rows:  # 功能：逐行打印；语法：元组解包
            print(f"  {event_type}: {count} 次")

        print("\n--- 场景2：所有越权拦截事件（安全调查） ---")
        rows = connection.execute("SELECT timestamp, operator_id, payload FROM audit_events WHERE event_type = 'tool_execution' AND json_extract(payload, '$.access') = 'denied' ORDER BY timestamp DESC").fetchall()  # 功能：筛选denied事件；语法：WHERE条件+json_extract()从payload列里取JSON字段值；逻辑：回答“谁在什么时候试图访问无权文件”
        if not rows:  # 功能：空结果处理；语法：if空列表
            print("  （暂无越权事件）")
        for timestamp, operator_id, payload in rows:  # 功能：逐行打印；语法：解包
            print(f"  {timestamp} | {operator_id} | {json.loads(payload).get('query', '')[:30]}")

        print("\n--- 场景3：指定操作人的完整轨迹（可归因性核查） ---")
        target = "operator01"  # 功能：调查对象；语法：字符串；逻辑：实际审计时这个值来自调查任务
        rows = connection.execute("SELECT timestamp, event_type FROM audit_events WHERE operator_id = ? ORDER BY timestamp", (target,)).fetchall()  # 功能：按人查轨迹；语法：问号占位符防注入，参数是元组所以带逗号；逻辑：回答“这个人从头到尾做了什么”——ALCOA可归因性的直接体现
        for timestamp, event_type in rows:  # 功能：逐行打印
            print(f"  {timestamp} | {event_type}")
    finally:  # 功能：收尾；语法：finally
        connection.close()  # 功能：关闭连接；语法：close()


if __name__ == "__main__":  # 功能：仅直接运行时执行；语法：固定写法
    rebuild_index_from_journal()  # 功能：先重建索引；逻辑：把历史凭证全部纳入索引，新库立即可查
    run_demo_queries()  # 功能：再跑查询演示
