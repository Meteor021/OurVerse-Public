# OurVerse · 记忆相册

把一次旅行、几张照片或一段日常写进同一个相册。在地图上按地点找回记忆，沿时间光轨回看往事，或旋转三维心形星图，点开一颗星读它背后的故事。

## 产品宣传视频

[查看宣传视频发布页（60 秒）](https://github.com/Meteor021/OurVerse-Public/releases/tag/promo-2026-12-24) · [下载原画质 MP4（38 MB）](https://github.com/Meteor021/OurVerse-Public/releases/download/promo-2026-12-24/OurVerse-Promo.mp4)

## 本地启动

建议使用 Python 3.12 或 3.13。在仓库根目录创建并激活虚拟环境。

```bash
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows PowerShell 请改用 .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python check_runtime.py
python ourverse.py --root ./user-data serve --open
```

默认地址为 [本地相册](http://127.0.0.1:8765/)，在[工作室](http://127.0.0.1:8765/manage)编辑人物、地点和生活阶段。新库含可编辑的示例资料，记忆和照片为空。仓库中的两个 Windows 启动脚本面向另行打包的运行环境，源码版请使用上面的命令。

## 先试一试

运行 `python tools/generate_demo_fixture.py`，然后在工作室选择“查看演示库”。演示使用程序生成的 25 张几何图和 14 条合成记忆。脚本会拒绝覆盖已有素材。切回“我的记忆”后即可整理自己的照片。

## 代码与测试

- `ourverse/core.py` 和 `schema.sql` 负责 SQLite 存储、照片导入、记忆关联及备份。
- `ourverse/web/` 包含浏览界面、地图、时间光轨、3D 星图和工作室。
- `ourverse/httpd.py` 提供本地服务，`ourverse/cloud.py` 提供独立的云端入口。
- `deployment/` 和 `tools/` 包含部署模板、迁移和维护工具。参见[部署说明](deployment/DEPLOY_CLOUD_PILOT_v0.2.md)。

```bash
python -m pip install -r requirements-cloud.txt
python -m unittest discover -s tests
python -m unittest discover -s deployment
node tests/test_heart_3d.cjs
```

可选浏览器测试需要安装 Playwright 和 Chromium，再分别运行 `node tests/test_us_browser.cjs` 和 `node tests/test_home_cover_browser.cjs`。

## 数据与隐私

本地服务仅供本机使用。请将原图、数据库、演示目录、备份、连接配置和密钥保存在 Git 之外。提交前检查暂存文件，尤其留意照片的 EXIF 和定位信息。公开源码不包含现成的云端账号或相册数据。
