# 架构与启动路径

1. `EntryAbility` 在首次使用时显示本地隐私说明。`DesktopStarter.ets` 检查只读系统摘要，首次展开到临时文件，校验后原子替换。Alpine 使用独立的 `harmosail-vm-dsh-alpine.erofs` 和同名的 `.state.ext4` 可写层。旧 Debian 可写层不参与挂载。
2. CMake 从鸿舟子模块编译宿主、N-API 和终端库，仅在构建副本中切换到 mixed 后端并请求 AOT。ARM64 UML 内核加载 EROFS 与持久化 overlay。AOT 页按最终镜像摘要绑定，未覆盖的代码交给普通执行路径。
3. `rootfs/init` 挂载必要的虚拟文件系统，初始化网络，交给 BusyBox init。`hvc0` 启动非特权用户 dsh 的 Python 控制进程。协议以 RS 和 HS1 为前缀，逐行传输 JSON。宿主直接等待 ready 帧，文件、终端和服务管理共用该通道。
4. 隐私同意后，内核启动期间在主线程预热 ArkWeb。控制通道就绪就启动官方 Web 命令，监听服务输出管道以立即接收就绪信号。首次切换到终端时再创建 PTY，打开运行页时才查询系统信息。服务绑定来宾地址 10.0.2.15 的 8080 端口，鸿舟将其映射至宿主回环地址。启动令牌仅交给本地 ArkWeb。切换页签不重建对话实例。
5. 官方 BrowserLogin 首先预开空白页，随后用授权 URL 替换。仅在本机主框架注入兼容脚本。延迟跳转只允许 DeepSeek 授权路径。普通外链由用户手势触发，系统处理 HTTP(S) 链接。回环地址、任意协议及带凭据的 URL 不转交浏览器。OAuth 的 state、PKCE 和凭据由官方 DSH 处理。

## 启动优化的范围

- Git、curl、GNU Wget、SSH、Node、Python、BusyBox 及常用工具按镜像内真实 ARM64 ELF 路径选择，硬链接去重。库与原生扩展见 `runtime/aot.py`。脚本入口由对应解释器执行。
- JavaScript 在构建机上用同一 Alpine 与 Node 版本预启动 Web 服务，刷新 V8 模块编译缓存。该缓存是字节码，能否复用取决于 V8 版本及运行环境。动态代码、运行期新插件和用户安装的软件不保证命中。Python 控制进程使用构建时字节码。
- CPU、内存设置在下次启动 Linux 时生效。鸿蒙可暂停后台进程，服务重启和系统回收都会影响任务。运行页的分段时间不等于模型首字响应时间。
