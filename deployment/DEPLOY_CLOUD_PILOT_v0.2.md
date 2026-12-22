# 独立部署说明

本目录提供参考模板。先在隔离的空目录中试运行。安装 requirements-cloud.txt 后，用 `python -m ourverse.cloud --help` 查看参数。配置独立的数据目录、用户、HTTPS 域名和证书，替换 templates 中的占位符。仅让反向代理对外提供 HTTPS，应用监听本地回环地址。不要将本地开发服务直接暴露到公网。

可在名为 pilot-data 的空目录上运行 `python -m deployment.seed_pilot --root ./pilot-data` 创建一条合成记忆。请单独验证登录、上传、备份和恢复。

维护工具需要自建 SSH 网关。示例身份为 owner 和 guest，默认 SSH 别名为 ourverse-example。运行设备配置工具前，在本机设置 OURVERSE_SSH_HOST 与 OURVERSE_SSH_HOST_KEY，后者是经独立核对的主机公钥（ssh-ed25519 加空格和 Base64 内容）。备份发送工具从本地状态文件的 destination 字段读取 user@host。不要把设备清单或本机状态文件提交到 Git。协作同步工具需要自行在服务器准备 AGENTS.md 和 docs/AGENT_STATE.md。
