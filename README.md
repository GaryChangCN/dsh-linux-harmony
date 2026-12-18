# DSH Linux Harmony

面向鸿蒙手机和平板的 DeepSeek Harness 客户端。应用在独立沙箱中运行 ARM64 Linux。ArkWeb 加载本机 DSH 自带的官方 Web UI，ArkTS 管理运行时、终端、文件和外部浏览器。模型推理使用你配置的服务商。

项目处于开发阶段。当前主线面向 Alpine Linux，使用 [HarmoSail](third_party/HarmoSail) 子模块。应用标识为 `cn.garychang.dshlinux`。从早期 Debian 版本升级时会创建单独的 Alpine 可写盘，原数据不会自动导入。升级前请导出重要文件。

## 使用

- **对话** 打开本地 DSH。DeepSeek 登录在系统浏览器完成，授权回调由同一设备的 DSH 服务接收。授权期间保持应用运行。
- **文件** 在手机与默认工作区之间导入、导出顶层普通文件。单文件最多 32 MiB，列表最多 200 项。
- **终端** 提供最多 8 个独立 PTY。默认目录为 `~/Documents/deepseek-harness/default-workspace`。
- **运行** 查看系统信息、分段启动耗时并管理服务。重启 DSH 会中断模型任务，独立终端可以继续运行。
- **休眠 Linux** 在运行页确认后，应用暂停 Linux 和所有来宾任务并返回桌面。重新打开时会唤醒原来的会话。休眠期间网络请求可能超时，建议等待登录和模型任务结束。系统回收进程、手动结束应用或重启手机后需要冷启动。

## 开发

```sh
git clone --recurse-submodules https://github.com/GaryChangCN/dsh-linux-harmony.git
cd dsh-linux-harmony
python3 -m unittest discover -s tests -v
node --experimental-strip-types tests/browser-links.mjs
node --experimental-strip-types tests/linux-sleep.mjs
python3 scripts/build.py --check
```

编译检查包不含 Linux。完整构建、依赖与真机操作见[构建指南](docs/build.md)和[验收步骤](docs/verification.md)。参与开发前阅读 [AGENTS.md](AGENTS.md) 和[架构说明](docs/architecture.md)。

## 授权

本项目采用 [GPL-2.0-only](LICENSE)。DeepSeek Harness [MIT 许可](entry/src/main/resources/rawfile/dsh-LICENSE.txt)。分发前请核对[第三方组件](docs/third-party.md)和对应源码交付义务。项目独立维护，与 DeepSeek 官方发行渠道无关。
