import json  # 导入 Python 自带的 json 模块，用于把列表和字典保存成 JSON 文件

drug_records = [  # 创建药品记录列表，列表中的每个元素都是一个药品字典
    {"drug_name": "阿莫西林胶囊", "batch_no": "20261203-B", "specification": "0.25g×24粒", "status": "待审核"},  # 保存阿莫西林胶囊的结构化记录
    {"drug_name": "布洛芬片", "batch_no": "20261203-C", "specification": "0.2g×20片", "status": "校验通过"},  # 保存布洛芬片的结构化记录
]  # 完成初始药品记录列表的定义

drug_records.append({"drug_name": "维生素C片", "batch_no": "20261203-D", "specification": "100mg×100片", "status": "待审核"})  # 向列表末尾追加第三条药品字典

for record in drug_records:  # 按顺序遍历列表，每次把当前药品字典交给变量 record
    print(f"品名：{record['drug_name']}，批号：{record['batch_no']}，状态：{record['status']}")  # 按字段名读取当前字典并显示药品信息

with open("drug_records.json", "w", encoding="utf-8") as json_file:  # 以覆盖写入方式打开 JSON 文件，用于重新生成完整的数据快照
    json.dump(drug_records, json_file, ensure_ascii=False, indent=2)  # 把完整列表写入文件，保留中文并用两格缩进美化格式

print("结构化药品记录已保存到 drug_records.json")  # 提示用户数据文件已经生成
