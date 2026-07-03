#!/bin/bash
# =============================================================================
# Pi-ETF-Advisor 阿里云服务器一键部署脚本
# =============================================================================
# 前置条件：
#   项目文件已上传到 /opt/pi-etf-advisor/
#   服务器已安装 Python 3.10+
#
# 使用方法（在阿里云服务器上以 root 执行）：
#   sudo ./server_setup.sh
# =============================================================================

set -e

APP_DIR="/opt/pi-etf-advisor"
APP_USER="pi-etf"
VENV_DIR="${APP_DIR}/venv"

echo "=========================================="
echo " Pi-ETF-Advisor 服务器部署"
echo "=========================================="

# ---- 1. 检查 Python 版本 ----
echo ""
echo "[1/7] 检查 Python 版本..."
python3 --version
if ! python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"; then
    echo "错误：需要 Python 3.10+"
    exit 1
fi
echo "Python 版本符合要求。"

# ---- 2. 创建应用目录和专用用户 ----
echo ""
echo "[2/7] 创建应用用户和目录..."
# 创建系统用户（不可登录）
id -u "${APP_USER}" &>/dev/null || useradd -r -s /usr/sbin/nologin -d "${APP_DIR}" "${APP_USER}"
# 创建应用目录
mkdir -p "${APP_DIR}"
chown -R "${APP_USER}:${APP_USER}" "${APP_DIR}"
echo "用户: ${APP_USER}, 目录: ${APP_DIR}"

# ---- 3. 创建虚拟环境并安装依赖 ----
echo ""
echo "[3/7] 安装 Python 依赖..."
python3 -m venv "${VENV_DIR}"
"${VENV_DIR}/bin/pip" install --upgrade pip -q
"${VENV_DIR}/bin/pip" install -r "${APP_DIR}/requirements.txt"
echo "依赖安装完成。"

# ---- 4. 配置生产环境 .env ----
echo ""
echo "[4/7] 配置环境变量..."
if [ -f "${APP_DIR}/.env.production" ]; then
    cp "${APP_DIR}/.env.production" "${APP_DIR}/.env"
    echo ".env 已从模板创建。"
    echo ">>> 请编辑 ${APP_DIR}/.env，确认 DEEPSEEK_API_KEY 等配置项正确 <<<"
elif [ ! -f "${APP_DIR}/.env" ]; then
    echo "警告: 未找到 .env 或 .env.production，请手动创建 ${APP_DIR}/.env"
fi
chown "${APP_USER}:${APP_USER}" "${APP_DIR}/.env"
chmod 600 "${APP_DIR}/.env"

# ---- 5. 数据库 ----
echo ""
echo "[5/7] 处理数据库..."
if [ -f "${APP_DIR}/pi_etf_advisor.db" ]; then
    echo "发现已有数据库文件，保留不动。"
else
    echo "数据库将在服务首次启动时自动创建（初始资金 100,000 元）。"
fi

# ---- 6. 安装 systemd 服务 ----
echo ""
echo "[6/7] 安装 systemd 服务..."
if [ -f "${APP_DIR}/pi-etf-advisor.service" ]; then
    cp "${APP_DIR}/pi-etf-advisor.service" /etc/systemd/system/
    systemctl daemon-reload
    echo "systemd 服务文件已安装到 /etc/systemd/system/"
else
    echo "警告: 未找到 pi-etf-advisor.service"
fi

# ---- 7. 文件权限收尾 ----
echo ""
echo "[7/7] 设置文件权限..."
chown -R "${APP_USER}:${APP_USER}" "${APP_DIR}"
chmod 755 "${APP_DIR}"
echo "权限设置完成。"

# ---- 完成 ----
echo ""
echo "=========================================="
echo " 部署完成！"
echo "=========================================="
echo ""
echo "后续手动步骤："
echo ""
echo "  1. 编辑 .env（填入正确的 API Key 等）："
echo "       vi ${APP_DIR}/.env"
echo ""
echo "  2. 启用并启动服务："
echo "       sudo systemctl enable pi-etf-advisor"
echo "       sudo systemctl start pi-etf-advisor"
echo ""
echo "  3. 检查运行状态："
echo "       sudo systemctl status pi-etf-advisor"
echo "       sudo journalctl -u pi-etf-advisor -f"
echo ""
echo "  4. 验证本地接口："
echo "       curl http://127.0.0.1:8000/api/health"
echo ""
echo "  5. 配置 nginx 反向代理（用户自行完成，本脚本不处理）："
echo "       - 代理目标: http://127.0.0.1:8000"
echo "       - 需要 WebSocket 支持（如需 SSE 等实时功能）"
echo ""
echo "  6. 如需重置数据库："
echo "       sudo systemctl stop pi-etf-advisor"
echo "       sudo rm ${APP_DIR}/pi_etf_advisor.db"
echo "       sudo systemctl start pi-etf-advisor"
echo "=========================================="
