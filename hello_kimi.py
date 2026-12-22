from datetime import datetime  # 从 Python 自带的 datetime 模块中导入 datetime 类，用于获取日志时间


def write_audit_log(batch_no, result, reason):  # 定义日志函数，分别接收批号、校验结果和结果原因
    current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")  # 获取当前时间，并整理成便于阅读和排序的文本格式
    with open("audit_log.txt", "a", encoding="utf-8") as log_file:  # 以追加模式打开日志文件，不存在时自动创建
        log_file.write(f"{current_time} | 批号={batch_no} | 结果={result} | 原因={reason}\n")  # 写入一条完整日志并换行


def input_valid_batch_no(prompt):  # 定义批号录入函数，通过 prompt 参数接收输入提示文字
    while True:  # 建立持续循环，校验失败时允许用户重新输入
        batch_no = input(prompt).strip()  # 接收用户输入，并去掉批号开头和结尾的空格
        if batch_no == "":  # 检查批号是否为空
            print("错误：批号不能为空，请重新输入。")  # 在屏幕上提示用户批号为空
            write_audit_log(batch_no, "失败", "批号为空")  # 把本次空值校验失败写入日志文件
        elif len(batch_no) != 10:  # 检查批号总长度是否不等于 10
            print(f"错误：批号必须是 10 位，你当前输入了 {len(batch_no)} 位。")  # 在屏幕上显示实际长度
            write_audit_log(batch_no, "失败", "批号长度不正确")  # 把本次长度校验失败写入日志文件
        elif not batch_no[0:8].isdigit():  # 检查批号前 8 位是否不全是数字
            print("错误：批号前 8 位必须是数字，例如 20261203。")  # 提示日期部分的格式错误
            write_audit_log(batch_no, "失败", "前8位不是数字")  # 把日期部分的格式错误写入日志文件
        elif batch_no[8] != "-":  # 检查批号第 9 位是否不是短横线
            print("错误：批号第 9 位必须是短横线 -。")  # 提示分隔符不符合要求
            write_audit_log(batch_no, "失败", "第9位不是短横线")  # 把分隔符错误写入日志文件
        elif not batch_no[9].isalpha():  # 检查批号第 10 位是否不是字母
            print("错误：批号第 10 位必须是字母，例如 B。")  # 提示最后一位的格式错误
            write_audit_log(batch_no, "失败", "第10位不是字母")  # 把最后一位的格式错误写入日志文件
        else:  # 所有校验都通过时进入成功分支
            print("批号校验通过。")  # 在屏幕上显示校验成功
            write_audit_log(batch_no, "成功", "批号校验通过")  # 把成功结果写入日志文件
            return batch_no  # 把合法批号返回给主程序，同时结束函数和内部循环


drug_name = "阿莫西林胶囊"  # 在主程序中设置本次处理的药品名称
valid_batch_no = input_valid_batch_no("请输入药品批号：")  # 调用函数取得合法批号，并保存到 valid_batch_no
print(f"最终结果：品名 {drug_name}，批号 {valid_batch_no}。")  # 显示药品名称和函数返回的合法批号
