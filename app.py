import json
import re

import requests
from flask import Flask, request, jsonify
from flask_cors import CORS
import uuid
import threading
from pathlib import Path
from generate_header_paths import generate_header_search_config
from knowledge_retriever import KnowledgeRetriever

app = Flask(__name__)
CORS(app) # 允许跨域请求
TASKS = {} # 任务状态存储
OUTPUT_BASE = Path("task_outputs")
generate_path = Path("generated")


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


class ProcessingTask:
    def __init__(self, task_id, source_path, project_id, api_url, callback_url=None):
        self.task_id = task_id
        self._should_stop = threading.Event() # 新增停止标志
        self.source_path = Path(source_path)
        self.project_id = project_id
        self.api_url = api_url
        self.query = (
            "此项目的开发环境是什么？CPU型号是什么？指令集是什么？问题答案整理成JSON文本。"
            "其中应该有3个元素，key 分别是：Environment, CPU_type, Instruction。"
        )
        self.output_dir = Path(source_path) / generate_path
        self.status = "pending"
        self.results = {}
        self.callback_url = callback_url
        self.progress = 0

    def stop(self):
        """请求停止任务"""
        self._should_stop.set()

    def _extract_dsp_series(self, knowledge_data):
        """根据CPU型号判断DSP系列"""
        # 提取CPU型号中的数字部分
        cpu_type = knowledge_data.get("CPU_type", "")

        # 正则匹配C后面接4位数字的型号（例如C6701中的67）
        model_match = re.search(r'(?i)C(\d{2})\d{2}', cpu_type)
        if not model_match:
            # 尝试从环境信息中查找
            env_str = json.dumps(knowledge_data.get("Environment", {}), ensure_ascii=False)
            env_match = re.search(r'(?i)C(\d{2})\d{2}', env_str)
            if not env_match:
                return None
            first_two = env_match.group(1)
        else:
            first_two = model_match.group(1)

        # 型号到系列的映射
        series_mapping = {
            '20': 'DSP_C2000',
            '28': 'DSP_C2000',
            '30': 'DSP_C3x4x',
            '31': 'DSP_C3x4x',
            '40': 'DSP_C4000',
            '50': 'DSP_C5000',
            '54': 'DSP_C5000',
            '55': 'DSP_C5400',
            '60': 'DSP_C6000',
            '62': 'DSP_C6000',
            '64': 'DSP_C6000',
            '67': 'DSP_C6000'
        }

        return series_mapping.get(first_two, None)

    def run(self):
        try:
            self.status = "running"
            self.progress = 0
            self._report_progress()

            # 在第一阶段前检查停止请求
            if self._should_stop.is_set():
                self.status = "cancelled"
                self.progress = 0
                self._report_progress()
                return
            # 在生成头文件配置前创建输出目录
            self.output_dir.mkdir(parents=True, exist_ok=True)
            # 第一阶段： 生成头文件配置
            generate_header_search_config(
                self.source_path,
                self.output_dir
            )
            self.results['header_config'] = str(self.output_dir / "generated_analysis.conf")
            self.progress = 50 # 假设第一阶段占50%
            self._report_progress()

            # 在关键步骤间添加停止检查
            if self._should_stop.is_set():
                self.status = "cancelled"
                self.progress = 50
                self._report_progress()
                return

            # 第二阶段：获取知识库数据
            retriever = KnowledgeRetriever(self.api_url)
            knowledge_data = retriever.fetch_knowledge(self.project_id, self.query)
            dump_json_pretty(knowledge_data)
            # 编译器类型判断
            environment_data = knowledge_data.get("Environment")
            dump_json_pretty(environment_data)
            # 智能类型处理
            if isinstance(environment_data, dict):
                # 字典类型：正常序列化
                env_str = json.dumps(environment_data, ensure_assii=False).lower()
            elif isinstance(environment_data, str):
                # 字符串类型：直接使用
                env_str = environment_data.lower()
            else:
                # 其他类型：强制转换为字符串
                env_str = str(environment_data).lower()
            if any(p in env_str for p in ["keil", "c51", "uvision"]):
                compiler_type = "C51"
            elif series := self._extract_dsp_series(knowledge_data):
                compiler_type = series
            else:
                compiler_type = "GNUC"

            self.results['compiler_type'] = compiler_type

            # 保存知识库数据
            knowledge_file = self.output_dir / "knowledge_data.json"
            with open(knowledge_file, 'w', encoding='utf-8') as f:
                print("knowledge file open success!")
                json.dump(knowledge_data, f, indent=2, ensure_ascii=False)

            self.results['knowledge_file'] = str(knowledge_file)
            self.progress = 100
            self.status = "completed"
            self._report_progress()

            dump_json_pretty(self.results)
            # 保存编译配置
            configuration_file = self.output_dir / "configuration_data.json"
            with open(configuration_file, 'w', encoding='utf-8') as f:
                json.dump(self.results, f, indent=2, ensure_ascii=False)

            # 调用外部服务，解决编译错误
            service_url = 'http://172.16.99.67:59528/api/fix'
            service_data = {
                    "source_dir": str(self.source_path)
            }

            try:
                # 发送POST请求（设置5秒超时）
                service_response = requests.post(
                    service_url,
                    json=service_data,
                    headers={"Content-Type": "application/json"},
                    timeout=5
                )
                service_response.raise_for_status() # 检查HTTP错误
            except requests.exceptions.RequestException as e:
                raise RuntimeError(f"服务调用失败: {str(e)}") from e

            # 解析服务响应
            service_result = service_response.json()
            if service_result.get("status") != "success":
                raise RuntimeError(f"服务返回错误: {service_result.get('error', '未知错误')}")

            self.results['service_output'] = service_result['result']

        except Exception as e:
            self.status = "failed"
            self.results['error'] = str(e)
            self.progress = 100
            self._report_progress()

    def _report_progress(self):
        if self.callback_url:
            try:
                requests.post(
                    self.callback_url,
                    json={
                        "task_id": self.task_id,
                        "status": self.status,
                        "progress": self.progress,
                        "output_dir": str(self.output_dir)
                    },
                    timeout=3 # 设置超时时间，避免阻塞
                )
            except Exception as e:
                app.logger.error(f"进度回调失败")


@app.route('/api/tasks/<task_id>/stop', methods=['POST'])
def stop_task(task_id):
    task = TASKS.get(task_id)
    if task:
        task.stop() # 设置停止标志
    # 无论任务是否存在都返回OK
    return jsonify({"status": "stop_request_received"}), 200


@app.route('/api/tasks', methods=['POST'])
def create_task():
    """创建新处理任务"""
    data = request.json
    required = ['project_id', 'api_url', 'source_path']

    # 参数验证
    if not all(k in data for k in required):
        return jsonify({"error": "Missing parameters"}), 400

    # 创建任务目录
    task_id = uuid.uuid4().hex
    task = ProcessingTask(
        task_id=task_id,
        source_path=data['source_path'],
        project_id=data['project_id'],
        api_url=data['api_url'],
        callback_url=data.get('callback_url')
    )

    # 启动后台任务
    TASKS[task_id] = task
#    thread = threading.Thread(target=task.run)
#    thread.start()

    return jsonify({
        "task_id": task_id,
        "status_url": f"/api/tasks/{task_id}"
    }), 202


@app.route('/api/tasks/<task_id>')
def get_task_status(task_id):
    """获取任务状态"""
    task = TASK.get(task_id)
    if not task:
        return jsonify({"error": "Task not found"}), 404

    response = {
        "task_id": task_id,
        "status": task.status,
        "progress": task.progress,
        "output_dir": str(task.output_dir)
    }

    if task.status == "completed":
        response["results"] = task.results
    elif task.status == "failed":
        response["error"] = task.results.get('error')

    return jsonify(response)


if __name__ == "__main__":
    OUTPUT_BASE.mkdir(exist_ok=True, parents=True)
    app.run(host='0.0.0.0', port=5000, threaded=True)

