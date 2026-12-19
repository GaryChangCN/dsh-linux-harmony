# DSH Linux Harmony

面向鸿蒙手机和平板的 DeepSeek Harness 客户端。应用在独立沙箱中运行 ARM64 Linux。ArkWeb 加载本机 DSH 自带的官方 Web UI，ArkTS 管理运行时、终端、文件和外部浏览器。模型推理使用你配置的服务商。

项目处于开发阶段。当前主线面向 Alpine Linux，使用 [HarmoSail](third_party/HarmoSail) 子模块。应用标识为 `cn.garychang.dshlinux`。从早期 Debian 版本升级时会创建单独的 Alpine 可写盘，原数据不会自动导入。升级前请导出重要文件。

## 使用

底部页签在对话、文件、终端和设置之间切换。鸿蒙 7.0 使用系统悬浮页签和沉浸光感材质。键盘展开时收起页签，给输入和终端快捷键留出空间。

- **对话** 打开本地 DSH。DeepSeek 登录在系统浏览器完成，授权回调由同一设备的 DSH 服务接收。授权期间保持应用运行。若打不开浏览器，可在对话页重试。单独切换 DSH 的深浅色时，对话页上下边缘与底栏会跟随变化，其他页面仍使用应用外观。
- **文件** 点路径中的目录名回到该层。点「前往」或当前目录可输入 Linux 绝对路径或 `~/Documents` 这样的主目录路径，也可切换工作区、主目录、文档和根目录。宽屏可直接使用侧栏。眼睛按钮控制隐藏项。支持当前目录搜索、排序、列表和网格，最多显示 8192 项。
- **预览和传输** 点普通文件预览前 12 KiB 文本，点下载图标导出。导入写入当前目录，保留同名文件，单个文件上限 32 MiB。按 Linux 用户 `dsh` 的权限访问，文件页不进入 `/proc`、`/sys` 和 `/dev`，不跟随符号链接。
- **终端** 轻点终端输入命令，软键盘出现时自动显示补全、方向键和 Ctrl 组合键。发送多行命令前可以确认或返回编辑。点右上角键盘图标可手动展开或收起快捷键。点左上角管理最多 8 个独立 PTY，支持重命名、切换和关闭。默认目录为 `~/Documents/deepseek-harness/default-workspace`。
- **设置** 首页可直接调整终端字号、查看内存和磁盘使用率。点各项可调整外观、配置资源、查看分段启动耗时或管理服务。重启 DSH 会中断模型任务，独立终端可以继续运行。
- **休眠 Linux** 在「设置 → 后台与休眠」确认后，应用暂停 Linux 和所有来宾任务并返回桌面。重新打开时会唤醒原来的会话。休眠期间网络请求可能超时，建议等待登录和模型任务结束。系统回收进程、手动结束应用或重启手机后需要冷启动。

## 开发

```sh
git clone --recurse-submodules https://github.com/GaryChangCN/dsh-linux-harmony.git
cd dsh-linux-harmony
python3 -m unittest discover -s tests -v
node --experimental-strip-types tests/browser-links.mjs
node --experimental-strip-types tests/linux-sleep.mjs
node --experimental-strip-types tests/host-ui.mjs
python3 scripts/build.py --check
```

编译检查包不含 Linux。完整构建、依赖与真机操作见[构建指南](docs/build.md)和[验收步骤](docs/verification.md)。参与开发前阅读 [AGENTS.md](AGENTS.md) 和[架构说明](docs/architecture.md)。

## 授权

本项目采用 [GPL-2.0-only](LICENSE)。DeepSeek Harness [MIT 许可](entry/src/main/resources/rawfile/dsh-LICENSE.txt)。分发前请核对[第三方组件](docs/third-party.md)和对应源码交付义务。项目独立维护，与 DeepSeek 官方发行渠道无关。
