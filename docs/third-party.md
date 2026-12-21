# 第三方组件

- [HarmoSail](../third_party/HarmoSail) 以 gitlink 固定源码，参见其[第三方说明](../third_party/HarmoSail/docs/third-party.md)。本项目使用 ARM64 UML、网络、VirtIO、Kernarium blocks、arm64emu-user、终端和磁盘解包，不启动桌面合成器。内核和执行器的提交见工作流。
- Alpine 迷你根文件系统固定至 3.24.2 aarch64，归档校验值见 [rootfs/build.sh](../rootfs/build.sh)。系统软件包来自该分支签名仓库，具体版本随安全更新变化。安装清单见来宾 `/opt/dsh/packages.list`。
- [Bubblewrap](https://github.com/containers/bubblewrap) 使用 LGPL-2.1-or-later。常规镜像由 Alpine 安装 bubblewrap，旧版联网测试盘重链时从 Alpine 签名包提取固定版本的 ARM64 静态版本，详见[本机构建步骤](build.md)。
- DeepSeek Harness 和 npm 依赖沿用鸿舟 `third_party/dsh` 的版本与完整性锁。镜像保留包内许可和 `/opt/dsh/DEPENDENCIES.json`、`THIRD-PARTY-NOTICES.txt`。本项目适配 Web 登录跳转，并在构建副本中[合并相同版本的 Zod](../dsh/share-zod.py)、[生成安装依赖图及延迟加载补丁](../dsh/prepare.mjs)，启动时使用[内置模块解析索引](../dsh/web-cache.cjs)。上游仓库和用户安装的插件不作改写。
- HAP 附带的声明不取代源码交付。正式分发前核对本次构建的包清单、COPYING、NOTICE、源码与补丁，满足适用的 GPL、LGPL 等再分发条款，并核对 SDK 的使用条件。不要分发调试签名包或个人磁盘。
