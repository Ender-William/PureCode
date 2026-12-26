"""以独立解释器校验宿主 MCP 服务，避免与先前加载的 Qt 组件和单例共享资源。"""

import subprocess
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parents[1] / "integration" / "mcp_session.py"
SESSION_TIMEOUT = 90


def test_mcp_in_isolated_process(tmp_path):
    """内存客户端和服务端须正常退出，同时检查解释器退出阶段的资源诊断。"""
    command = [
        sys.executable, "-B", "-W", "error", "-m", "pytest", str(CASE), "-q", "--tb=short",
        "-W", "error", "-p", "no:cacheprovider", "--basetemp", str(tmp_path / "session"),
    ]
    result = subprocess.run(command, cwd=tmp_path, capture_output=True, timeout=SESSION_TIMEOUT)
    assert result.returncode == 0, result.stdout + result.stderr
    assert b"ResourceWarning" not in result.stderr, result.stderr
