# -*- coding: utf-8 -*-
"""
C/C++头文件路径搜索工具
功能：递归扫描指定目录，生成编译器可用的头文件搜索路径配置（或者生成SpecChecker可解析的头文件搜索路径配置）
编码：强制使用UTF-8保证跨平台兼容性
"""
import os
import sys
import  argparse
from pathlib import Path


def validate_directory(path:str, is_source: bool = False) -> Path:
    """
    目录验证与权限检查

    Args:
        path: 待验证的目录路径
        is_source: 是否为源代码目录（影响权限检查类型）

    Returns:
        Path: 解析后的绝对路径对象

    Raises:
        FileNotFoundError: 目录不存在时抛出
        PermissionError: 权限不足时抛出
    """
    try:
        target_path = Path(path)
        # 存在性检查
        if not target_path.exists():
            raise FileNotFoundError(f"{'源代码' if is_source else '输出'}目录不存在: {path}")

        # 权限检查（源代码目录需可读，输出目录需可写）
        required_mode = os.R_OK if is_source else os.W_OK
        if not os.access(path, required_mode):
            raise PermissionError(f"缺少{'读取' if is_source else '写入'}权限: {path}")

        return target_path.resolve() # 返回绝对路径
    except Exception as e:
        print(f"错误: {str(e)}")
        sys.exit(1)


def generate_header_search_config(source_root: Path, output_dir: Path) -> None:
    """
    主处理逻辑：生成头文件搜索路径配置

    Args:
        source_root: 源代码根目录路径
        output_dir: 配置文件输出目录

    Process Flow；
        1. 创建输出目录
        2. 递归扫描头文件
        3. 生成路径配置
        4. 排序写入文件
    """

    try:
        # 确保输出目录存在
        output_dir.mkdir(parents=True, exist_ok=True)

        header_search = set() #使用集合自动去重
        validated_source = validate_directory(source_root, is_source=True)
        validated_output = validate_directory(output_dir)

        # 统一路径格式为POSIX风格（兼容Windows和Linux）
        posix_source = str(validated_source).replace("\\", "/")
        print(f"扫描目录: {validated_source}")
        header_count = 0

        # 递归遍历源代码目录
        for root, _, files, in os.walk(validated_source):
            for filename in files:
                # 识别C/C++头文件扩展名（不区分大小写）
                if filename.lower().endswith(('.h', '.hh', '.hpp')):
                    header_count += 1
                    header_path = Path(root) / filename
                    current_dir = header_path.parent

                    # 向上遍历生成所有父目录路径
                    while current_dir != validated_source:
                        # 生成相对路径并转换为POSIX格式
                        relative_path = current_dir.relative_to(validated_source)
                        posix_relative = str(relative_path).replace("\\", "/")

                        # 构造完整搜索路径参数
                        search_path = f'-i "{posix_source}/{posix_relative}"'
                        header_search.add(search_path)

                        current_dir = current_dir.parent # 向上一级目录

        # 添加根目录路径
        header_search.add(f'-i "{posix_source}"')

        # 配置输出文件路径（强制UTF-8 编码）
        config_file = validated_output / "generated_analysis.conf"

        # 复合排序规则：
        # 1. 路径深度降序（深层目录优先）
        # 2. 字典序升序（同级目录按字母排序）
        sorted_paths = sorted(
            header_search,
            key=lambda x: (-x.count('/'), x.lower())
        )

        # 写入前验证数据完整性
        assert len(sorted_paths) == len(header_search), "存在重复路径或排序错误"

        # 写入配置文件（明确指定UTF-8 编码）
        with open(config_file, 'w', encoding='utf-8') as f:
            f.write("\n".join(sorted_paths))

        # 输出统计信息
        print(f"成功生成配置文件: {config_file}")
        print(f"扫描到头文件: {header_count} 个")
        print(f"生成搜索路径: {len(sorted_paths)} 条")

    except Exception as e:
        print(f"处理过程中发生错误: {str(e)}")
        sys.exit(1)


if __name__ == "__main__":
    # 配置命令行参数解析器
    parser = argparse.ArgumentParser(
        description="生成C/C++头文件搜索路径配置",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter # 显示默认值帮助
    )
    parser.add_argument(
        "source_dir",
        help="源代码根目录路径（必须存在）"
    )
    parser.add_argument(
        "-o", "--output-dir",
        default=os.getcwd(),
        help="配置文件输出目录（默认：当前工作目录）"
    )

    # 解析参数并执行
    args = parser.parse_args()

    # 设置默认输出目录逻辑
    if args.output_dir == os.getcwd():
        args.output_dir = os.path.join(args.source_dir, "generated")

    generate_header_search_config(
        source_root=Path(args.source_dir),
        output_dir=Path(args.output_dir)
    )
