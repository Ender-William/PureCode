"""
PureCode 插件元数据

定义插件的版本、开发者、对外 API 等元数据信息，供框架加载与展示。
"""

from typing import Any, Dict

from core.interfaces import IPluginInfo
from core.plugin.plugin_icon import PluginIcon
from core.plugin.plugin_version import PluginVersion

EXPORT_RESULT_DESCRIPTION = (
    "导出返回 output_path、file_count、skipped、unmatched。仅检查返回计数"
    "（含空源文件数 empty_files）、files（含 empty_kind）、estimate 和 revision"
)


class PureCodePluginInfo(IPluginInfo):
    """
    PureCode 插件元数据实现

    仅承载元数据，不包含任何运行时配置与业务逻辑。
    """

    @property
    def version(self) -> PluginVersion:
        """插件版本号"""
        return PluginVersion.from_string("release.1.0.1")

    @property
    def developer(self) -> str:
        """开发者名称"""
        return "William_Kuang"

    @property
    def developer_email(self) -> str:
        """开发者邮箱"""
        return "fuwa165@126.com"

    @property
    def developer_website(self) -> str:
        """开发者网站（暂无）"""
        return ""

    @property
    def is_free(self) -> bool:
        """是否免费"""
        return True

    @property
    def description(self) -> str:
        """插件详细描述"""
        return (
            "PureCode 帮助开发者整理软件著作权申请的源码材料。筛选项目、检查编码与风险、"
            "对照原文和去注释结果，按项目方案和版式导出完整 Word。可用本机 Word 预览实际分页并另存 PDF。"
        )

    @property
    def service_api(self) -> Dict[str, Any]:
        """Service API 文档（与 service.py 的 PureCodeService 保持同步）"""
        return {
            "export_code_document": {
                "description": "检查有序源码清单或生成 Word。preflight_only=true 不写文件，复核后可带 revision 导出",
                "parameters": self._export_parameters(),
                "returns": {
                    "type": "object",
                    "description": EXPORT_RESULT_DESCRIPTION,
                },
            },
            "list_supported_languages": {
                "description": "列出当前生效的语言注释规则（内置 ∪ 用户覆盖）",
                "parameters": {},
                "returns": {
                    "type": "array",
                    "description": "语言规则列表（含 name/extensions/注释符/builtin 标记）",
                },
            },
        }

    @staticmethod
    def _export_parameters() -> Dict[str, Any]:
        """说明自动化入口的参数、默认值和覆盖保护条件。"""
        return {
            "project_dir": {
                "type": "string", "required": True, "description": "项目根目录绝对路径",
            },
            "output_path": {
                "type": "string", "required": True,
                "description": "目标 .docx 路径，不能指向输入文件。仅检查时可传空字符串",
            },
            "extensions": {
                "type": "array", "required": False, "default": None,
                "description": "扩展名列表，py 与 .PY 等价，空字符串匹配无扩展名文件。缺省为全部类型",
            },
            "remove_blank_lines": {
                "type": "boolean", "required": False, "default": False,
                "description": "移除可安全删除的空白行，默认保留",
            },
            **PureCodePluginInfo._advanced_parameters(),
        }

    @staticmethod
    def _advanced_parameters() -> Dict[str, Any]:
        """保留宿主 MCP 桥可直接传递的顶层参数描述。"""
        return {
            "preflight_only": {
                "type": "boolean", "required": False, "default": False,
                "description": "只返回检查清单、行数、版式估计和内容校验值。不创建文件或返回正文",
            },
            "options": {
                "type": "object", "required": False, "default": None,
                "description": ("可选对象。exclude_patterns 排除模式数组，include_files 文件数组，file_order 优先顺序数组，"
                                "keep_unmatched 布尔值，file_actions 映射相对路径到 auto/include/original/exclude，"
                                "encodings 映射相对路径到编码，document 为软件名称、页眉、页码、字体等 Word 版式对象"),
            },
            "revision": {
                "type": "string", "required": False, "default": "",
                "description": "前次检查返回的内容校验值。指定后，清单、源码或生效规则变化会中止写入",
            },
        }

    @property
    def skill_icon(self) -> PluginIcon:
        """技能面板图标（SVG 矢量源；icons/icon.png 为 256px 渲染兜底）"""
        return PluginIcon.from_file("icons/icon.svg")

    @property
    def skill_description(self) -> str:
        """技能面板简短描述"""
        return "核对源码、编排版式并导出 Word"

    @property
    def plugin_type_id(self) -> str:
        """插件类型标识符（稳定不变，与目录名一致）"""
        return "pure-code"
