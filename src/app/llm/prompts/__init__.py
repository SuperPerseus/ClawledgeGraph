"""提示词加载器和管理器"""

import logging
from pathlib import Path
from typing import Optional, Dict, Any

from langchain_core.prompts import ChatPromptTemplate, SystemMessagePromptTemplate, HumanMessagePromptTemplate
from langchain_core.output_parsers import JsonOutputParser

logger = logging.getLogger(__name__)


class PromptLoader:
    """提示词加载器：从 YAML 文件加载提示词"""

    def __init__(self, prompts_dir: str = None):
        """
        :param prompts_dir: 提示词配置目录路径
        """
        if prompts_dir:
            self._prompts_dir = Path(prompts_dir)
        else:
            # 默认使用当前目录下的 prompts 子目录
            self._prompts_dir = Path(__file__).parent

        self._cache: Dict[str, Dict[str, Any]] = {}

    def _get_file_path(self, prompt_name: str) -> Path:
        """获取提示词文件路径"""
        file_path = self._prompts_dir / f"{prompt_name}.yaml"
        if not file_path.exists():
            # 尝试 .yml 扩展名
            file_path = self._prompts_dir / f"{prompt_name}.yml"
        return file_path

    def load(self, prompt_name: str, use_cache: bool = True) -> Dict[str, Any]:
        """
        加载提示词配置
        :param prompt_name: 提示词名称（文件名，不含扩展名）
        :param use_cache: 是否使用缓存
        :return: 提示词配置字典
        """
        if use_cache and prompt_name in self._cache:
            logger.debug("从缓存加载提示词: %s", prompt_name)
            return self._cache[prompt_name]

        file_path = self._get_file_path(prompt_name)

        if not file_path.exists():
            logger.error("提示词文件不存在: %s", file_path)
            raise FileNotFoundError(f"提示词文件不存在: {file_path}")

        try:
            import yaml
            with open(file_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)

            if use_cache:
                self._cache[prompt_name] = data

            logger.debug("成功加载提示词: %s", prompt_name)
            return data

        except ImportError:
            logger.error("未安装 pyyaml，请运行: pip install pyyaml")
            raise ImportError("未安装 pyyaml")
        except Exception as e:
            logger.error("加载提示词文件失败: %s, 错误: %s", file_path, str(e), exc_info=True)
            raise

    def clear_cache(self):
        """清空缓存"""
        self._cache.clear()
        logger.debug("提示词缓存已清空")

    def list_names(self) -> list:
        """列出所有可用的提示词名称（文件名不含扩展名）"""
        yaml_files = (
            list(self._prompts_dir.glob("*.yaml"))
            + list(self._prompts_dir.glob("*.yml"))
        )
        return sorted(f.stem for f in yaml_files)


class PromptManager:
    """提示词管理器：提供格式化和调用接口"""

    def __init__(self, prompts_dir: str = None):
        """
        :param prompts_dir: 提示词配置目录路径
        """
        self._loader = PromptLoader(prompts_dir)

    def get_template(self, prompt_name: str) -> str:
        """
        获取提示词模板文本
        :param prompt_name: 提示词名称
        :return: 提示词模板字符串
        """
        data = self._loader.load(prompt_name)
        return data.get("template", "")

    def format(self, prompt_name: str, **kwargs) -> str:
        """
        格式化提示词模板
        :param prompt_name: 提示词名称
        :param kwargs: 格式化参数
        :return: 格式化后的提示词
        """
        template = self.get_template(prompt_name)
        try:
            return template.format(**kwargs)
        except KeyError as e:
            logger.error("提示词模板缺少参数: %s, 错误: %s", prompt_name, str(e))
            raise ValueError(f"提示词模板缺少参数: {e}")

    def get_system_prompt(self, prompt_name: str) -> Optional[str]:
        """
        获取系统提示词（如果有）
        :param prompt_name: 提示词名称
        :return: 系统提示词或 None
        """
        data = self._loader.load(prompt_name)
        return data.get("system_prompt")

    def get_parameters(self, prompt_name: str) -> Dict[str, Any]:
        """
        获取提示词参数配置
        :param prompt_name: 提示词名称
        :return: 参数配置字典
        """
        data = self._loader.load(prompt_name)
        return data.get("parameters", {})

    def list_available(self) -> list:
        """列出所有可用的提示词名称"""
        return self._loader.list_names()

    def build_chat_prompt(self, prompt_name: str) -> ChatPromptTemplate:
        """
        从 YAML 配置构建 LangChain ChatPromptTemplate。
        YAML 中的 {{}} 双括号与 LangChain 模板转义规则兼容，无需修改。
        :param prompt_name: 提示词名称
        :return: ChatPromptTemplate 实例
        """
        data = self._loader.load(prompt_name)
        messages = []
        if sys_prompt := data.get("system_prompt"):
            messages.append(SystemMessagePromptTemplate.from_template(sys_prompt))
        if user_template := data.get("template", ""):
            messages.append(HumanMessagePromptTemplate.from_template(user_template))
        return ChatPromptTemplate.from_messages(messages)

    def build_json_chain(self, prompt_name: str, llm):
        """
        构建返回 JSON 数据的 LCEL 链：prompt | llm（绑定参数）| JsonOutputParser
        :param prompt_name: 提示词名称
        :param llm: LangChain ChatOpenAI 实例（来自 LLMController.llm）
        :return: 可调用的 LCEL Runnable 链
        """
        prompt = self.build_chat_prompt(prompt_name)
        params = self.get_parameters(prompt_name)
        configured_llm = llm.bind(
            temperature=params.get("temperature", 0.7),
            max_tokens=params.get("max_tokens", 1000)
        )
        return prompt | configured_llm | JsonOutputParser()


# 全局提示词管理器实例
_prompt_manager: Optional[PromptManager] = None


def get_prompt_manager(prompts_dir: str = None) -> PromptManager:
    """
    获取全局提示词管理器实例
    :param prompts_dir: 提示词配置目录路径
    :return: PromptManager 实例
    """
    global _prompt_manager
    if _prompt_manager is None:
        _prompt_manager = PromptManager(prompts_dir)
    return _prompt_manager
