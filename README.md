# DSH Linux Harmony

面向鸿蒙手机和平板的 DeepSeek Harness 客户端。应用在独立沙箱中运行 ARM64 Linux。ArkWeb 加载本机 DSH 自带的官方 Web UI，ArkTS 管理运行时、终端、文件和网页打开方式。模型推理使用你配置的服务商。

项目处于开发阶段。当前主线面向 Alpine Linux，使用 [HarmoSail](third_party/HarmoSail) 子模块。应用标识为 `cn.garychang.dshlinux`。从早期 Debian 版本升级时会创建单独的 Alpine 可写盘，原数据不会自动导入。升级前请导出重要文件。

## 使用

对话页加载完成后，DSH Web 铺满可用屏幕。轻点带有 DSH Linux 标志的悬浮按钮展开导航，选择文件、终端或设置。点空白处、当前页或按返回键收起。拖动按钮可调整高度，松手后会吸附到最近的侧边。其他页面保留底部页签。生成中或执行工具时，对话入口显示实时状态。需要审批时，文件、终端和设置页顶部会出现「返回查看」。点击后在原对话中确认或拒绝。键盘弹出时隐藏导航。

- **启动草稿** Linux 启动期间可以先写需求，切换页签时草稿保留在当前页面内存中。对话就绪后点「复制并打开对话」，再在输入框粘贴。只有主动复制时才写入本机剪贴板，复制成功后清空对应草稿，不会自动发送。进程退出会丢失未复制的草稿。未编辑时自动进入全屏对话。
- **对话** 打开本地 DSH。DeepSeek 登录始终在内置浏览器中完成，DSH 在前台接收本机回调。授权完成后返回对话页查看结果。单独切换 DSH 的深浅色时，对话页上下边缘与悬浮导航会跟随变化，其他页面仍使用应用外观。
- **命令沙箱** 默认使用 DSH 的工作区权限和 Bubblewrap。普通项目命令在受限环境内执行，额外权限仍需按提示审批。工作区内修改模式限制文件写入范围，不保证无法读取工作区外文件。
- **文件** 点路径中的目录名回到该层。点「前往」或当前目录可输入 Linux 绝对路径或 `~/Documents` 这样的主目录路径，也可切换工作区、主目录、文档和根目录。宽屏可直接使用侧栏。点「隐藏项」切换点文件。搜索时显示匹配数与总数。「前往」面板可复制当前路径，文件预览右上角可复制文件完整路径。支持当前目录搜索、排序、列表和网格，最多显示 8192 项。
- **预览和传输** 点普通文件预览前 12 KiB 文本，点下载图标导出。导入写入当前目录，保留同名文件，单个文件上限 32 MiB。按 Linux 用户 `dsh` 的权限访问，文件页不进入 `/proc`、`/sys` 和 `/dev`，不跟随符号链接。
- **终端** 轻点终端输入命令，软键盘出现时自动显示补全、方向键和 Ctrl 组合键。发送多行命令前可以确认或返回编辑。点右上角键盘图标可手动展开或收起快捷键。点左上角管理最多 8 个独立 PTY，支持重命名、切换和关闭。默认目录为 `~/Documents/deepseek-harness/default-workspace`。
- **设置** 首页可直接调整终端字号、查看内存和磁盘使用率。点各项可调整外观、配置资源、查看分段启动耗时或管理服务。重启 DSH 会中断模型任务，独立终端可以继续运行。
- **端口映射** 「设置 → 端口映射」显示 DSH 对话与登录共用的 8080 端口。开发网页时，让服务监听 `0.0.0.0` 或 `10.0.2.15`，例如在项目目录运行 `python3 -m http.server 8000 --bind 0.0.0.0`，添加 Linux 端口 8000，点「打开」。手机端口默认同号，可另填空闲端口。也可以在对话中点带端口的本地链接，确认映射后预览。仅监听 Linux 内部 `127.0.0.1` 的服务也可预览。请先启动服务，再添加映射或点「打开」。
- **访问范围** 开发端口只绑定手机 `127.0.0.1`，其他本机应用也可连接。按需开启，用完关闭。重启 DSH 保留映射，重启 Linux 清除开发映射。
- **关于** 「设置 → 关于 DSH Linux」可以前往华为应用市场下载[鸿舟 HarmoSail](https://appgallery.huawei.com/app/detail?id=cn.garychang.harmonsail)，使用 Debian 桌面和多会话终端。
- **休眠 Linux** 在「设置 → 后台与休眠」确认后，应用暂停 Linux 和所有来宾任务并返回桌面。重新打开时会唤醒原来的会话。休眠期间网络请求可能超时，建议等待登录和模型任务结束。系统回收进程、手动结束应用或重启手机后需要冷启动。

### 浏览器与登录

「设置 → 浏览器」可选择普通网页和开发预览的默认打开方式。默认使用内置浏览器，支持返回、刷新和关闭，也可以点「系统打开」将当前网页交给设备浏览器。选择系统浏览器后，开发服务可能受后台调度影响。

DeepSeek 登录使用独立的临时网页，不提供「系统打开」。首次使用可能需要重新验证账号。保持应用在前台，等待授权完成。关闭网页后若对话页仍显示「等待登录」，点「取消」再重新登录。授权超时也应从对话页重新发起，无需另加 8080 映射。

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
