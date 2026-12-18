# DSH Linux Harmony

面向鸿蒙手机和平板的 DeepSeek Harness 客户端。应用在独立沙箱中运行 ARM64 Linux。ArkWeb 加载本机 DSH 自带的官方 Web UI，ArkTS 管理运行时、终端、文件和外部浏览器。模型推理使用你配置的服务商。

项目处于开发阶段。当前主线面向 Alpine Linux，使用 [HarmoSail](third_party/HarmoSail) 子模块。应用标识为 `cn.garychang.dshlinux`。从早期 Debian 版本升级时会创建单独的 Alpine 可写盘，原数据不会自动导入。升级前请导出重要文件。

## 使用

- **对话** 打开本地 DSH。DeepSeek 登录在系统浏览器完成，授权回调由同一设备的 DSH 服务接收。授权期间保持应用运行。
- **文件** 可搜索、排序并切换列表或网格。点文件查看路径、大小和文本预览，点下载图标导出。仅显示默认工作区的顶层非隐藏普通文件，最多 200 项，单文件传输上限 32 MiB。
- **终端** 轻点终端输入命令，底栏提供补全、方向键和 Ctrl 组合键。点左上角管理最多 8 个独立 PTY，支持重命名、切换和关闭。默认目录为 `~/Documents/deepseek-harness/default-workspace`。
- **设置** 点右上角齿轮调整外观、配置资源、查看分段启动耗时或管理服务。重启 DSH 会中断模型任务，独立终端可以继续运行。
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
