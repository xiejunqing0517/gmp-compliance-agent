total_count = 0  # 创建总计数器，初始值为 0，用于记录非空日志行数
success_count = 0  # 创建成功计数器，初始值为 0，用于记录校验成功的日志数量
failure_count = 0  # 创建失败计数器，初始值为 0，用于记录校验失败的日志数量
unknown_count = 0  # 创建未知计数器，初始值为 0，用于记录无法识别结果的日志数量

with open("audit_log.txt", "r", encoding="utf-8") as log_file:  # 以只读方式打开日志文件，并在使用完毕后自动关闭
    for line in log_file:  # 逐行读取日志文件，每次把当前行保存到变量 line 中
        line = line.strip()  # 去掉当前行首尾的换行符和空格，避免空行或换行影响判断
        if line == "":  # 检查清理后的当前行是否为空
            continue  # 如果是空行就跳过，不参与后面的任何统计
        total_count += 1  # 当前行不是空行，因此把非空日志总数加 1
        if "结果=成功" in line:  # 检查当前日志是否包含成功结果
            success_count += 1  # 如果包含成功结果，就把成功次数加 1
        elif "结果=失败" in line:  # 如果不是成功日志，继续检查是否包含失败结果
            failure_count += 1  # 如果包含失败结果，就把失败次数加 1
        else:  # 当前日志既不包含成功结果，也不包含失败结果
            unknown_count += 1  # 把无法识别结果的日志数量加 1

print(f"非空日志总数：{total_count}")  # 显示文件中所有非空日志的总行数
print(f"校验成功次数：{success_count}")  # 显示识别出的成功日志数量
print(f"校验失败次数：{failure_count}")  # 显示识别出的失败日志数量
print(f"无法识别次数：{unknown_count}")  # 显示格式不符合预期的日志数量
