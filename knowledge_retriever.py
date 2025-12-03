# -*- coding: utf-8 -*-
"""
企业级知识库检索模块

功能：
1. 提供安全的 API访问重试机制
2. 支持项目知识库数据的获取与导出
3. 完善的错误处理与日志输出

使用示例：
>>> retriever = KnowledgeRetiever("http://api.example.com")
>>> data = retriever.fetch_knowledge("project_123")
"""

# 模块导出控制
__all__ = ['KnowledgeRetriever', 'APIError', 'NetworkError']

import argparse
import json
import re
import sys
import time
import  requests
from typing import Dict, Any

class APIError(Exception):
    """API业务逻辑异常基类
    触发场景：
    - 接口返回非零状态码
    - 响应数据解析失败
    - HTTP状态码异常
    """
    pass


class NetworkError(Exception):
    """网络通信异常基类
    触发场景：
    - 连接超时（Timeout）
    - 服务不可达（ConnectionError）
    - 超过最大重试次数
    """
    pass


def dump_json_pretty(data):
    # 添加带颜色的格式化输出
    formatted = json.dumps(
        data,
        indent=2,
        ensure_ascii=False, # 支持中文显示
        sort_keys=True      # 安键名排序
    )
    print("\033[36m" + "="*40 + " API响应数据 " + "="*40 + "\033[0m")
    print("\033[34m" + formatted + "\033[0m")
    print("\033[36m" + "="*90 + "\033[0m")


def _parse_response(response: requests.Response) -> Dict[str, Any]:
    """解析API响应数据并提取嵌套的JSON结构

    Args:
        response: requests响应对象

    Returns:
        dict: 解析后的JSON数据字典

    Raises:
        APIError: 当响应数据无效或包含错误码时抛出
    """
    print("enter _parse_response")
    try:
        print("enter try!")
        # 第一层解析：获取原始响应数据
        raw_data = response.json()
        dump_json_pretty(raw_data)
        # --- 新增解析逻辑 ---
        # 1. 定位到content字段中的JSON代码块
        if not isinstance(raw_data, list) or len(raw_data) == 0:
            raise APIError("响应结构异常：非列表格式或无数据")
        first_item = raw_data[0]
        content = first_item.get("content", "")
        print(content)
        # 2. 使用正则表达式提取JSON代码块
        json_block_match = re.search(
            r'```json\n(.*?)\n```',
            content,
            re.DOTALL
        )
        print("未成功match")        
        if not json_block_match:
            print("未找到有效的JSON代码块")            
            raise APIError("未找到有效的JSON代码块")

        json_str = json_block_match.group(1).replace('\\"', '"') # 处理转义字符

        # 3. 解析JSON字符串
        parsed_data = json.loads(json_str)
        dump_json_pretty(parsed_data)
        # 4. 验证关键字段
        required_keys = {"Environment", "CPU_type", "Instruction"}
        if not required_keys.issubset(parsed_data.keys()):
            missing = required_keys - parsed_data.keys()
            raise APIError(f"缺少必要字段: {missing}")

        # 5. 自动处理字符串形式的嵌套JSON
        def parse_nested(value):
            """尝试将字符串值解析为嵌套JSON"""
            if isinstance(value, str):
                try:
                    return json.loads(value)
                except json.JSONDecodeError:
                    return value
            return value

        return {
            key: parse_nested(parsed_data[key])
            for key in required_keys
        }
        # --- 结束新增逻辑 ---

    except json.JSONDecodeError as e:
        error_info = {
            "status_code": response.status_code,
            "response_sample": response.text[:200] + ("..." if len(response.text) > 200 else "")
        }
        raise APIError(f"JSON解析失败: {str(e)}, 原始响应: {json.dumps(error_info)}") from e

class KnowledgeRetriever:
    """知识库检索核心类

    Attributes:
        base_url (str): API服务基础地址
        max_retries (int): 最大重试次数（默认3次）
        timeout (int): 请求超时时间（秒，默认15秒）
    """

    def __init__(self, base_url: str, max_retries: int = 3, timeout: int = 15):
        """初始化API客户端

        Args:
            base_url: 知识库服务地址（需包含协议头，如http://）
            max_retries: 指数退避重试次数
            timeout: 单次请求超时阈值
        """
        self.base_url = base_url.rstrip('/') # 清除末尾斜杠
        self.max_retries = max_retries
        self.timeout = timeout

        # 配置持久化会话
        self.session = requests.Session()
        self.session.headers.update({
            "Content-Type": "application/json",
            "User-Agent": "KnowledgeRetriever/2.0" # 自定义用户代理
        })

    def fetch_knowledge(self, project_id: str, query: str) -> Dict[str, Any]:
        """获取项目知识库数据

        Args:
            project_id: 项目唯一标识符
            query: 用户查询的自然语言文本

        Returns:
            dict: 结构化知识数据

        Raises:
            APIError: 业务逻辑错误（状态码非#200或返回码非0）
            NetworkError: 网络通信故障
        """
        endpoint = f"{self.base_url}/rag"
        payload = {
            "query": query, # 使用外部变量参数
            "llm_config": {
                "temperature": "0.2",
                "top_p": "0.95"
            },
            "retrieval_config": {
                "project_id": project_id, # 使用参数注入
                "top_k": "7",
                "threshold": "0.6",
                "semantics": "0.6"
            }
        }
        return self._execute_request(endpoint, payload)

    def _execute_request(self, url: str, payload: Dict) -> Dict[str, Any]:
        """执行带指数退避的请求重试

        重试策略：
        - 第1次重试等待 2^1=2 秒
        - 第2次重试等待 2^2=4 秒
        - 第3次重试等待 2^3=8 秒
        """
        print("enter _execute_request")
        for attempt in range(1, self.max_retries + 1):
            try:
                response = self.session.post(
                    url,
                    json=payload,
                    timeout=self.timeout
                )
                response.raise_for_status() # 检查4xx/5xx状态码
                print("response raise")
                return _parse_response(response)
            except (requests.ConnectionError, requests.Timeout) as e:
                if attempt == self.max_retries:
                    raise NetworkError(f"{self.max_retries}次重试后仍失败") from e
                time.sleep(2 ** attempt) # 指数退避等待
            except requests.HTTPError as e:
                raise APIError(f"HTTP错误{e.response.status_code}") from e


def main():
    """命令行接口主函数

    使用示例：
    python knowledge_retriever.py http://api.example.com project_123 -o output.json
    """
    parser = argparse.ArgumentParser(
        description="知识库数据获取工具",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    parser.add_argument("url", help="API服务地址（例如：http://172.17.0.7:8888）")
    parser.add_argument("project_id", help="项目唯一标识名称")
    parser.add_argument("-o", "--output", help="输出文件路径（可选）")

    args = parser.parse_args()

    try:
        # 初始化检索器
        retriever = KnowledgeRetiever(args.url)
        # 用户查询自然语言
        query = "此项目的开发环境是什么？CPU型号是什么？指令集是什么？问题答案整理成JSON文本。"\
                "其中应该有3个元素，key 分别是：Environment, CPU_type, Instruction。"
        # 获取数据（utf-8 编码保障中文处理）
        knowledge_data = retriever.fetch_knowledge(args.project_id, query)

        # 控制台输出（禁用ASCII转义以显示中文）
        print("知识库数据获取成功！")
        print(json.dumps(knowledge_data, indent=2, ensure_ascii=False))

        # 文件输出（强制UTF-8编码）
        if args.output:
            with open(args.output, 'w', encoding='utf-8') as f:
                json.dump(knowledge_data, f, ensure_ascii=False)
            print(f"数据已保存至 {args.output}")

        sys.exit(0)

    except APIError as e:
        print(f"接口错误: {str(e)}", file=sys.stderr)
        sys.exit(1)

    except NetworkError as e:
        print(f"网络错误: {str(e)}", file=sys.stderr)
        sys.exit(2)

    except Exception as e:
        print(f"未知错误: {str(e)}", file=sys.stderr)
        sys.exit(3)


if __name__ == "__main__":
    main()

