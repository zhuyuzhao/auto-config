#-- coding:utf-8 --
import requests

url="http://172.16.99.67:8500/rag"
headers={"Content-Type": "application/json" }
payload = {
   # "query": "此项目的CPU是什么架构的，是C51还是DSP还是SPARC,仅回答\"C51\",\"DSP\",\"SPARC\"，如果不能确定则回答\"其他\"",
   "query": "此项目的开发环境是什么？CPU型号是什么？指令集是什么？问题答案整理成格式化的JSON文本。其中应该有3个元素，key 分别是: Environment, CPU_type, Instruction。",
   "llm_config": {
        "temperature": "0.2", 
        "top_p": "0.95"
    },
    "retrieval_config": {
        "project_id": "769",
        "top_k": "7",
        "threshold": "0.6",
        "semantics": "0.6"
    }
}

try:
    response=requests.post(url, json=payload, headers=headers)
    response.raise_for_status() # 自动处理4xx/5xx错误
    print("响应状态码:", response.status_code)
    print("响应内容:", response.json())
    exit(100)
except requests.exceptions.RequestException as e:
    print(f"请求失败: {e}")
    exit(101)
