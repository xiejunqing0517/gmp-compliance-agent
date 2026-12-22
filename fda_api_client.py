import json  # 导入 Python 自带的 json 模块，用于把响应文本转换成字典并保存结构化数据
from urllib.request import urlopen  # 导入 Python 自带的网络请求工具，不需要安装第三方依赖

api_url = "https://api.fda.gov/drug/drugsfda.json?limit=1"  # 保存 FDA 药品数据接口地址，limit=1 表示只取一条记录

with urlopen(api_url, timeout=15) as response:  # 发送网络请求并等待响应，最多等待 15 秒，用完后自动关闭连接
    status_code = response.status  # 从响应对象中读取 HTTP 状态码，例如 200 表示成功
    response_text = response.read().decode("utf-8")  # 读取响应的二进制内容，并按 UTF-8 解码成 JSON 文本

response_data = json.loads(response_text)  # 把 JSON 文本转换成 Python 字典，以便后续按字段名读取数据
first_drug = response_data["results"][0]  # 先取 results 列表，再用下标 0 取得其中第一条药品申请记录
first_product = first_drug["products"][0]  # 从该申请的产品列表中取出第一个产品，用于读取商品名和剂型

print(f"HTTP 状态码：{status_code}")  # 显示本次请求的状态码
print(f"申请编号：{first_drug['application_number']}")  # 从药品申请字典中读取 FDA 申请编号
print(f"申办方：{first_drug['sponsor_name']}")  # 从药品申请字典中读取申办方名称
print(f"商品名：{first_product['brand_name']}")  # 从产品字典中读取药品商品名
print(f"剂型：{first_product['dosage_form']}")  # 从产品字典中读取剂型，例如 TABLET 表示片剂
print(f"给药途径：{first_product['route']}")  # 从产品字典中读取给药途径，例如 ORAL 表示口服

with open("fda_response.json", "w", encoding="utf-8") as json_file:  # 以覆盖写入方式打开文件，准备保存本次完整响应快照
    json.dump(response_data, json_file, ensure_ascii=False, indent=2)  # 把完整响应保存为带缩进的 JSON 文件，并保留中文

print("完整响应已保存到 fda_response.json")  # 提示用户原始响应已经保存
